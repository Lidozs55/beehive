#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建发往 kedaya(claude-opus-5-5, Anthropic协议, 无工具调用)的一次性上下文包。

用法:
  python pipeline/build_pack.py --chapter 146 --profile lean
  python pipeline/build_pack.py --chapter 146 --profile full
  python pipeline/build_pack.py --chapter 146 --profile lean --task-file my-task.md

产物(pipeline/runs/<时间戳>-P<NNN>-<profile>/):
  system.md        system 消息(角色+文风+卡片规范, 完全静态, 缓存命中区)
  user-stable.md   user 消息前段(世界观+规划, 跨章稳定, 缓存命中区)
  user-dynamic.md  user 消息后段(状态窗口+写作卡+最近正文+输出协议, 每章变化)
  manifest.json    来源清单与体量统计
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

CONFIG_PATH = ROOT / "pipeline" / "config.json"
PROTOCOL_PATH = ROOT / "pipeline" / "output-protocol.md"

SYSTEM_PREAMBLE = """\
你是长篇小说《蜂巢》的正文写作者。你没有工具、不能联网、不能提问；写作所需的一切都在本次上下文包里。

职责与优先级：
1. 严格按"本章写作卡"写作：卡的"必须成立"是硬约束，"边界"不得越界，"不得提前兑现"绝对不许写。
2. 世界观、人物、口径以上下文包中的正典设定为准；正典没写到的，不得自行发明设定，留白或放进"连续性存疑"。
3. 文风严格遵守 system 中的文风规范；正文是小说，不是大纲、不是摘要。
"""


def est_tokens(text: str) -> int:
    """粗估:CJK(含全角标点)约1.08 token/字,其余约3.5字符/token。真实值以 count_tokens/回执为准。"""
    cjk = 0
    for ch in text:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF or 0x2010 <= o <= 0x2027:
            cjk += 1
    return int(cjk * 1.08 + (len(text) - cjk) / 3.5)


def window_text(text: str, window: dict) -> str:
    mode = (window or {}).get("mode", "all")
    value = (window or {}).get("value")
    if mode == "all" or not value:
        return text
    if mode == "head_chars":
        return text[:value] + "\n\n……[卡片规范后续省略]……\n"
    if mode == "tail_chars":
        return "\n\n……[仅保留尾部窗口,前文已截断]……\n\n" + text[-value:]
    if mode == "tail_sections":
        secs = re.split(r"(?m)^## ", text)
        head, body = secs[0], ["## " + s for s in secs[1:]]
        return head + "\n……[早期章节分节已截断]……\n\n" + "\n".join(body[-value:])
    raise ValueError(f"未知窗口模式: {mode}")


def collect_block(entry: dict) -> tuple[str, list[str]]:
    """返回(拼合文本, 实际用到的文件列表)。"""
    path = ROOT / entry["path"]
    window = entry.get("window") or {"mode": "all"}
    if path.is_dir():
        files = sorted(p for p in path.glob(entry.get("glob", "*.md")) if p.is_file())
    elif entry.get("glob"):
        files = sorted(p for p in ROOT.glob(f"{entry['path']}/{entry['glob']}") if p.is_file())
    else:
        if not path.is_file():
            raise FileNotFoundError(f"清单里的文件不存在: {entry['path']}")
        files = [path]
    parts, used = [], []
    for f in files:
        t = f.read_text(encoding="utf-8")
        wt = window_text(t, window)
        rel = f.relative_to(ROOT).as_posix()
        parts.append(f"#### 来源: {rel}\n\n{wt}")
        used.append(rel)
    return "\n\n".join(parts), used


def find_chapter_files(num: int, back: int) -> list[Path]:
    out = []
    for k in range(back, 0, -1):
        hits = sorted((ROOT / "正文").glob(f"P{num - k:03d}-*.md"))
        if not hits:
            raise FileNotFoundError(f"正文里找不到 P{num - k:03d} 的已发布章节(接续文本缺失)")
        out.append(hits[0])
    return out


def build_profile(profile: dict, num: int, facts_tail_chars: int | None, task_file: Path | None,
                  relevant_file: Path | None = None):
    blocks = {"system": [], "stable": [], "state": []}
    manifest_files = []
    for block_name in ("system", "stable", "state"):
        for entry in profile.get(block_name, []):
            text, used = collect_block(entry)
            blocks[block_name].append((entry["path"], text))
            manifest_files.append({"block": block_name, "path": entry["path"],
                                   "files": used, "chars": len(text), "est_tokens": est_tokens(text)})
    if facts_tail_chars:
        entry = {"path": "state/established-facts.md",
                 "window": {"mode": "tail_sections", "value": 6}}
        # tail_sections 用节数;这里换算:直接取尾部字符再按 ## 切齐
        raw = (ROOT / "state/established-facts.md").read_text(encoding="utf-8")
        tail = raw[-facts_tail_chars:]
        tail = tail[tail.index("## ") :] if "## " in tail else tail
        blocks["state"].append(("state/established-facts.md(尾部窗口)", tail))
        manifest_files.append({"block": "state", "path": "state/established-facts.md",
                               "files": ["state/established-facts.md"],
                               "chars": len(tail), "est_tokens": est_tokens(tail),
                               "note": f"尾部{facts_tail_chars}字符窗口(该文件止于P120,已过时,仅供参考)"})

    if relevant_file:
        rel_text = relevant_file.read_text(encoding="utf-8")
        rel_path = relevant_file.relative_to(ROOT).as_posix() if relevant_file.is_relative_to(ROOT) else str(relevant_file)
        blocks["state"].append((rel_path + "(督察摘录)", rel_text))
        manifest_files.append({"block": "state", "path": rel_path, "files": [rel_path],
                               "chars": len(rel_text), "est_tokens": est_tokens(rel_text),
                               "note": "督察摘录器产出(pipeline/extract.py)"})

    prev_files = find_chapter_files(num, int(profile.get("prev_chapters", 1)))
    card_path = ROOT / "chapters" / "写作卡" / f"P{num:03d}.md"
    if not card_path.is_file():
        raise FileNotFoundError(f"写作卡不存在: {card_path}")
    card = card_path.read_text(encoding="utf-8")
    protocol = PROTOCOL_PATH.read_text(encoding="utf-8")
    protocol = protocol.replace('"chapter": "P146"', f'"chapter": "P{num:03d}"')

    task_parts = []
    for pf in prev_files:
        t = pf.read_text(encoding="utf-8")
        task_parts.append(f"### 已发布正文(接续用): {pf.stem}\n\n{t}")
        manifest_files.append({"block": "task", "path": pf.relative_to(ROOT).as_posix(),
                               "files": [], "chars": len(t), "est_tokens": est_tokens(t)})
    task_parts.append(f"### 本章写作卡: P{num:03d}\n\n{card}")
    manifest_files.append({"block": "task", "path": f"chapters/写作卡/P{num:03d}.md",
                           "files": [], "chars": len(card), "est_tokens": est_tokens(card)})
    if task_file:
        tf = task_file.read_text(encoding="utf-8")
        task_parts.append(f"### 本次附加任务(作者指令)\n\n{tf}")
        manifest_files.append({"block": "task", "path": str(task_file),
                               "files": [], "chars": len(tf), "est_tokens": est_tokens(tf)})
    task_parts.append("### 输出协议(必须严格执行)\n\n" + protocol)
    manifest_files.append({"block": "task", "path": "pipeline/output-protocol.md",
                           "files": [], "chars": len(protocol), "est_tokens": est_tokens(protocol)})

    def render(block_name, title):
        body = "\n\n".join(f"### {name}\n\n{text}" for name, text in blocks[block_name])
        return f"# {title}\n\n{body}\n" if body else ""

    system_md = SYSTEM_PREAMBLE + "\n\n" + render("system", "写作规范(必须遵守)")
    stable_md = render("stable", "正典设定与规划(事实层,以此为准)")
    dynamic_md = (
        render("state", "当前状态窗口(截至上一章回收)")
        + f"\n\n# 本章任务(P{num:03d})\n\n" + "\n\n".join(task_parts) + "\n"
    )
    return system_md, stable_md, dynamic_md, manifest_files


def main():
    ap = argparse.ArgumentParser(description="构建一次性上下文包")
    ap.add_argument("--chapter", type=int, required=True, help="要写的章节号,如 146")
    ap.add_argument("--profile", default="lean", choices=["micro", "lean", "full"])
    ap.add_argument("--task-file", type=Path, default=None, help="附加任务文本(如大纲重写指令),追加在写作卡之后")
    ap.add_argument("--facts-tail-chars", type=int, default=None,
                    help="可选:把 established-facts.md 尾部N字符作为窗口带入(默认排除该文件)")
    ap.add_argument("--relevant-file", type=Path, default=None,
                    help="督察摘录器(pipeline/extract.py)产出的 relevant.md,注入 state 块")
    ap.add_argument("--out", type=Path, default=None, help="指定输出目录(默认按时间戳新建)")
    args = ap.parse_args()

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    profile = config["profiles"][args.profile]

    system_md, stable_md, dynamic_md, manifest_files = build_profile(
        profile, args.chapter, args.facts_tail_chars, args.task_file, args.relevant_file)

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = args.out or (ROOT / "pipeline" / "runs" / f"{stamp}-P{args.chapter:03d}-{args.profile}")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "system.md").write_text(system_md, encoding="utf-8")
    (out_dir / "user-stable.md").write_text(stable_md, encoding="utf-8")
    (out_dir / "user-dynamic.md").write_text(dynamic_md, encoding="utf-8")

    totals = {k: sum(f["chars"] for f in manifest_files if f["block"] == k)
              for k in ("system", "stable", "state", "task")}
    manifest = {
        "created": stamp,
        "chapter": f"P{args.chapter:03d}",
        "profile": args.profile,
        "files": manifest_files,
        "totals_chars": totals,
        "totals_est_tokens": {k: sum(f["est_tokens"] for f in manifest_files if f["block"] == k)
                              for k in totals},
        "grand_est_tokens": sum(f["est_tokens"] for f in manifest_files),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"包目录: {out_dir.relative_to(ROOT).as_posix()}")
    print(f"{'块':<8}{'字符':>12}{'估tokens':>12}")
    for k in ("system", "stable", "state", "task"):
        print(f"{k:<8}{totals[k]:>12,}{manifest['totals_est_tokens'][k]:>12,}")
    print(f"{'合计':<8}{sum(totals.values()):>12,}{manifest['grand_est_tokens']:>12,}  (估,真实值以 count/send 回执为准)")
    print(f"章节: P{args.chapter:03d} | profile: {args.profile} | 接续正文: "
          + ", ".join(pf.stem for pf in find_chapter_files(args.chapter, int(profile.get('prev_chapters', 1)))))


if __name__ == "__main__":
    main()
