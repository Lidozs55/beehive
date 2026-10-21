#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""督察摘录器：从写作卡的"来源"锚点出发，自动抽取本章相关设定/状态节选。

用法:
  python pipeline/extract.py --chapter 146            # 产出到 stdout 与 runs/<ts>-P146-extract/relevant.md
  python pipeline/extract.py --chapter 146 --quiet    # 只写文件

产物是一段 Markdown（"本章相关摘录"块），供 build_pack.py --relevant-file 注入 micro 包。
抽取规则（确定性，不调模型）:
  1. 来源路径 + 括号锚点（如 `bible/xxx.md（双轨伤害节）`）→ 目标文件内匹配锚点的节及其子节
  2. 卡内出现的 F 编号 → state/foreshadows.md 中含该编号的表格行/钩子条目
  3. 卡内出现的人物名（characters/*.md 文件名）→ 人物档案头部
  4. 恒定：上一章 summaries 条目、character-state 末节、timeline 末 3 行
预算守门: 产出超软上限（默认 12000 字符）时按优先级截断并注明。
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

SOFT_LIMIT = 12000


def est_tokens(text: str) -> int:
    cjk = sum(1 for ch in text if 0x4E00 <= ord(ch) <= 0x9FFF or 0x3000 <= ord(ch) <= 0x303F
              or 0xFF00 <= ord(ch) <= 0xFFEF)
    return int(cjk * 1.08 + (len(text) - cjk) / 3.5)


def read(p: str) -> str:
    return (ROOT / p).read_text(encoding="utf-8")


def section_by_anchor(text: str, anchor: str) -> str | None:
    """在 text 中找标题含 anchor 的节（#..####），返回该节到下一同级或更高级标题前。"""
    anchor = re.sub(r"(节|行|段|条)$", "", anchor)  # 卡片锚点常带"节/行"后缀
    lines = text.split("\n")
    start = None
    level = 0
    for i, l in enumerate(lines):
        m = re.match(r"^(#{1,4})\s*(.*)$", l)
        if m and anchor in m.group(2):
            start, level = i, len(m.group(1))
            break
    if start is None:
        # 标题不含则找正文首个包含处，取其所在节头
        for i, l in enumerate(lines):
            if anchor in l:
                j = i
                while j > 0 and not lines[j].startswith("#"):
                    j -= 1
                start, level = (j, 5) if lines[j].startswith("#") else (i, 5)
                break
    if start is None:
        return None
    end = len(lines)
    for i in range(start + 1, len(lines)):
        m = re.match(r"^(#{1,4})\s", lines[i])
        if m and len(m.group(1)) <= level:
            end = i
            break
    return "\n".join(lines[start:end]).strip()


def cap(body: str, limit: int) -> str:
    if len(body) <= limit:
        return body
    cut = body[:limit]
    # 尽量切在行尾
    nl = cut.rfind("\n")
    return cut[:nl if nl > limit * 0.6 else limit] + "\n……[单块超限截断，全文见来源文件]……"


def extract_sources(card: str) -> list[tuple[str, str | None]]:
    """解析卡片'## 来源'节 → [(路径, 锚点|None)]。"""
    m = re.search(r"^## 来源\s*$(.*?)(?=^## |\Z)", card, re.M | re.S)
    if not m:
        return []
    out = []
    for line in m.group(1).split("\n"):
        line = line.strip().lstrip("-").strip()
        for pm in re.finditer(r"([\w/\.\-]+/[\w/\.\-]+\.(?:md|json))(?:（([^）]*)）)?", line):
            out.append((pm.group(1), pm.group(2) or None))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="督察摘录器")
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--soft-limit", type=int, default=SOFT_LIMIT)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    num = args.chapter
    card_path = ROOT / "chapters" / "写作卡" / f"P{num:03d}.md"
    card = card_path.read_text(encoding="utf-8")

    blocks: list[tuple[str, str, int]] = []  # (优先级, 来源标签, 正文) 优先级小者先保留

    # 1) 来源锚点
    for path, anchor in extract_sources(card):
        try:
            text = read(path)
        except OSError:
            continue
        if "publishing-plan" in path or path.endswith("05-发布章节拆分.md"):
            # 拆分表只取本章行（唯一源是 publishing-plan.json）
            row = next((l for l in read("state/publishing-plan.json").split("\n")
                        if f'"P{num:03d}"' in l), "")
            continue  # 本章行已由写作卡定位节覆盖，不重复带入
        if path.endswith("foreshadows.md") and anchor and re.search(r"F-?\d", anchor):
            continue  # F 编号行已由下方 F 检测块覆盖，避免重复带头部
        sec = section_by_anchor(text, anchor) if anchor else None
        if sec is None:
            head = text[:1800]
            sec = head + ("\n……[文件头部截取，锚点未命中]……" if len(text) > 1800 else "")
            label = f"{path}" + (f"（锚点'{anchor}'未命中，取头部）" if anchor else "（无锚点，取头部）")
        else:
            sec = cap(sec, 3500)
            label = f"{path}（{anchor}）" if anchor else f"{path}（头部）"
        blocks.append((1, label, sec))

    # 2) F 编号 → foreshadows 行
    fids = sorted(set(re.findall(r"(?<![A-Za-z0-9-])F-?\d{1,2}(?![0-9])", card)))
    if fids:
        fore = read("state/foreshadows.md")
        picked = []
        for line in fore.split("\n"):
            if any(re.search(rf"\| {f} \||\*\*{f}\b|（{f} | {f}、|、{f}[，）]", line) for f in fids):
                picked.append(line)
        if picked:
            blocks.append((0, f"state/foreshadows.md（本章卡提及 {','.join(fids)}）", cap("\n".join(picked), 3500)))

    # 3) 人物档案（卡中出现的人物名）
    names = [p.stem for p in (ROOT / "characters").glob("*.md")]
    hits = [n for n in names if n in card]
    for n in hits:
        t = read(f"characters/{n}.md")
        blocks.append((2, f"characters/{n}.md（头部）", t[:1200]))

    # 4) 恒定窗口
    summ = read("state/summaries-中卷.md")
    entries = [l for l in summ.split("\n") if l.strip().startswith("- P")]
    prev_entry = next((l for l in reversed(entries) if l.startswith(f"- P{num-1:03d}")), "")
    if prev_entry:
        blocks.append((0, f"state/summaries-中卷.md（P{num-1:03d} 条目）", prev_entry[2:].strip()))
    cst = read("state/character-state.md")
    secs = re.split(r"(?m)^(?=## 截至 )", cst)
    blocks.append((0, "state/character-state.md（末节）", secs[-1].strip() if len(secs) > 1 else cst[:1500]))
    tl = [l for l in read("state/timeline-log.md").split("\n") if l.startswith("| P")]
    blocks.append((0, "state/timeline-log.md（末3行）", "\n".join(tl[-3:])))

    # 预算守门
    kept, total = [], 0
    for pri, label, body in sorted(blocks, key=lambda b: b[0]):
        if total + len(body) > args.soft_limit and kept:
            kept.append((label, "……[预算截断：本块因超软上限被省略，需要时手动放大 --soft-limit]……"))
            continue
        kept.append((label, body))
        total += len(body)

    parts = ["# 本章相关摘录（督察摘录器自动抽取）\n"]
    for label, body in kept:
        parts.append(f"### {label}\n\n{body}\n")
    out_text = "\n".join(parts)

    out_dir = args.out or (ROOT / "pipeline" / "runs" / f"{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}-P{num:03d}-extract")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "relevant.md"
    out_file.write_text(out_text, encoding="utf-8")
    (out_dir / "manifest.json").write_text(json.dumps({
        "chapter": f"P{num:03d}", "chars": len(out_text),
        "est_tokens": est_tokens(out_text), "blocks": len(kept),
        "sources": [k[1] for k in kept]}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.quiet:
        print(f"摘录: {out_file.as_posix()}  {len(out_text)}字符 ≈{est_tokens(out_text)}tokens, {len(kept)}块")
        for pri, label, body in sorted(blocks, key=lambda b: b[0]):
            print(f"  [{pri}] {label}  {len(body)}字符")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
