#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分段写章编排器（kedaya claude-opus-5-5 · 20K上下文/约1.5K输出token 端点专用）。

一章拆 2-3 段：每段一个独立请求，材料（写作卡+摘录+护栏）每段全量随行，
已写出段落原文注入后续段；状态回收另起独立请求。协议见 pipeline/output-protocol.md。

用法:
  python pipeline/write_chapter.py plan    --chapter 146 [--parts 2] [--extra-file gather.md]
  python pipeline/write_chapter.py write   --chapter 146 [--parts 2] [--run-dir <目录>] [--start-part 2]
  python pipeline/write_chapter.py gather  --chapter 146 [--rounds 2]        # 自选材料JSON轮（可选）
  python pipeline/write_chapter.py recycle --chapter 146 --draft <拼接稿.md> # 状态回收建议（可选）
  python pipeline/write_chapter.py rewrite --chapter 145 [--parts 2]        # 重铸既有章（提案稿，不覆盖正文）

通用: --soft-limit 9000（摘录预算字） --max-tokens 1800 --check 关键词=期望文本（可多次）
产物: pipeline/runs/<cmd>-PXXX-<时间戳>/
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kedaya import load_cfg, request_with_retry, hint_on_error  # noqa: E402
from extract import est_tokens, section_by_anchor, cap  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BRIEF = ROOT / "pipeline" / "writer_brief.md"
CATALOG = ROOT / "pipeline" / "catalog.json"
NUM_LEAK = re.compile(r"(?<![A-Za-z0-9])(?:P\d{2,3}|F\d{1,2}|K\d{1,2}|M\d{1,2}|U\d{1,2}|G\d{1,2}|[DE]-\d{1,2}|R-TN-[A-Z0-9-]+)(?![0-9])")
META_LEAK = re.compile(r"写作卡|正典|伏笔|卷纲|台账编号|摘录块")
# 口径红线：正文里出现即人工裁决，交付前必须处理


def read(p) -> str:
    return Path(p).read_text(encoding="utf-8")


def slice_section(text: str, heading_key: str) -> str:
    sec = section_by_anchor(text, heading_key)
    return sec.strip() if sec else ""


def prev_chapter_path(num: int) -> Path:
    cands = sorted((ROOT / "正文").glob(f"P{num-1:03d}-*.md"))
    return cands[-1] if cands else None


def card_path(num: int) -> Path:
    return ROOT / "chapters" / "写作卡" / f"P{num:03d}.md"


def chapter_title(card: str, num: int) -> str:
    m = re.match(r"#\s*P?\d*\s*[·:：]?\s*(.+)$", card.splitlines()[0])
    return (m.group(1).strip() if m else f"P{num:03d}")


def run_extractor(num: int, soft_limit: int, out_dir: Path) -> str:
    cmd = [sys.executable, str(ROOT / "pipeline" / "extract.py"), "--chapter", str(num),
           "--soft-limit", str(soft_limit), "--out", str(out_dir / "extract"), "--quiet"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    f = out_dir / "extract" / "relevant.md"
    if r.returncode != 0 or not f.is_file():
        print(f"  [warn] 摘录器失败: {r.stdout}{r.stderr}")
        return ""
    return read(f)


def build_materials(num: int, out_dir: Path, soft_limit: int, extra_file: Path | None,
                    no_baseline: bool = False) -> dict:
    snap = slice_section(read(ROOT / "bible" / "00-世界观基线卡.md"), "最小世界快照")
    baseline = "" if no_baseline else read(ROOT / "正文" / "P001-雨夜没有证人.md")[:1400]
    prev = prev_chapter_path(num)
    prev_tail = read(prev)[-1100:] if prev else ""
    card = read(card_path(num))
    extracts = run_extractor(num, soft_limit, out_dir)
    if extra_file:
        extracts += "\n\n### 自选补充材料（写作者自选轮）\n\n" + read(extra_file)
    return {"snapshot": snap, "baseline": baseline, "prev_tail": prev_tail,
            "card": card, "extracts": extracts}


def part_prompt(num: int, title: str, part: int, parts: int, target_lo: int, target_hi: int) -> str:
    head = f"【本轮任务】\n写 P{num:03d}《{title}》的第 {part} 段（共 {parts} 段），约{target_lo}-{target_hi}字。"
    if part == 1:
        body = ("- 整章的\"必须成立\"由全部段共同完成；本轮按材料的场景顺序自然推进，把自然落在本轮的约束先兑现。\n"
                "- 从接续上一章结尾处开场。\n"
                "- 停在一个场景内的自然节拍上，不收束全章。")
    elif part < parts:
        body = ("- 续写中段：推进到下一个大节拍，仍不收束全章；把仍未兑现且属于中段的约束落掉。\n"
                "- 不重复已写内容，从停笔处无缝续写。")
    else:
        body = ("- 完成写作卡中全部尚未兑现的硬约束；\n"
                "- 收束全章，有余味，末句是全章最重的一句；\n"
                "- 不重复已写内容，从停笔处无缝续写。")
    tail = ("- 只输出本轮正文，用 <<<CHAPTER_START>>> 与 <<<CHAPTER_END>>> 包住（标记独占一行）；"
            "无标题、无说明、无JSON；正文与界面文字不得出现任何编号（隔离令见写作纪律）。")
    return head + "\n" + "\n".join(f"- {l}" for l in body.splitlines()) + "\n" + tail


def assemble_user(mats: dict, part: int, parts: int, written: str, task: str) -> str:
    blocks = [("世界快照", mats["snapshot"])]
    if part == 1:
        blocks.append(("语言基准（全书第一章开头，对齐整体声音用）", mats["baseline"]))
    blocks.append(("上一章结尾（衔接用）", mats["prev_tail"]))
    blocks.append(("本章写作卡（硬约束）", mats["card"]))
    if mats["extracts"]:
        blocks.append(("本章相关摘录（设定/状态/正典口径）", mats["extracts"]))
    if written:
        blocks.append(("已写出的本章正文（你写的，从此处续写）", written))
    if task:
        blocks.append(("任务", task))
    return "\n\n".join(f"【{name}】\n\n{body}" for name, body in blocks if body)


def check_text(text: str, checks: list[tuple[str, str]]) -> dict:
    leaks = sorted(set(NUM_LEAK.findall(text)))
    metas = sorted(set(META_LEAK.findall(text)))
    hits = {kw: (kw in text) for kw, _ in checks}
    missed = [kw for kw, want in checks if (kw in text) != (want.lower() in ("1", "true", "yes", "出现", "命中"))]
    return {"编号泄漏": leaks, "元词泄漏": metas, "口径关键词命中": hits,
            "口径未命中": missed, "红线": bool(leaks) or bool(missed)}


def send(cfg, system: str, user: str, max_tokens: int, stream: bool, timeout: int):
    """发送并在过载期空200（空内容/零输出）时补重试——kedaya 重试只覆盖HTTP错。"""
    body = {"model": cfg["model"], "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": user}]}
    last = (False, None, {}, None, "未发送")
    for attempt in range(1, 5):
        last = request_with_retry(cfg["base"] + "/v1/messages", body, cfg["key"], timeout, stream)
        ok, text, usage, stop, err = last
        if not ok:
            return last
        if (text or "").strip() and (usage or {}).get("output_tokens"):
            return last
        print(f"  [warn] 第{attempt}次返回空内容（过载期空200表现），60s后重发…")
        time.sleep(60)
    print("  [判定] 连续空响应，端点处于降级期；稍后用 --run-dir 续跑。")
    return last


def parse_envelope(text: str) -> str | None:
    m = re.search(r"<<<CHAPTER_START>>>\s*(.*?)\s*<<<CHAPTER_END>>>", text, re.S)
    if not m:  # 备用信封：模型偶发自创 【正文】…【正文完】
        m = re.search(r"【正文】\s*(.*?)\s*【正文完】", text, re.S)
    return m.group(1).strip() if m else None


def guard_size(system: str, user: str) -> int:
    est = est_tokens(system) + est_tokens(user)
    if est > 19500:
        raise SystemExit(f"[阻断] 估算 {est} tokens 超安全线（19500）。砍 --soft-limit 或材料。")
    if est > 16000:
        print(f"  [warn] 估算 {est} tokens 偏大，过载时段有 504 风险")
    return est


def new_run_dir(cmd: str, num: int, tag: str | None) -> Path:
    name = tag or f"{cmd}-P{num:03d}-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    d = ROOT / "pipeline" / "runs" / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_plan(a, cfg):
    d = new_run_dir("plan", a.chapter, a.tag)
    mats = build_materials(a.chapter, d, a.soft_limit, a.extra_file, a.no_baseline)
    task = part_prompt(a.chapter, chapter_title(mats["card"], a.chapter), 1, a.parts, 1600, 1800)
    user = assemble_user(mats, 1, a.parts, "", task)
    system = read(BRIEF)
    est = guard_size(system, user)
    (d / "prompt-part1.md").write_text(user, encoding="utf-8")
    print(f"目录 {d.name}  估算 {est} tokens")
    for k, v in mats.items():
        print(f"  {k:10s} {len(v):6d} 字符")
    return 0


def write_part(cfg, d: Path, num: int, part: int, parts: int, mats: dict, a) -> str | None:
    written = ""
    for i in range(1, part):
        written += read(d / f"part{i}.md").strip() + "\n\n"
    lo, hi = (1600, 1800) if part == 1 else (1400, 1700)
    task = part_prompt(num, chapter_title(mats["card"], num), part, parts, lo, hi)
    user = assemble_user(mats, part, parts, written, task)
    system = read(BRIEF)
    est = guard_size(system, user)
    (d / f"prompt-part{part}.md").write_text(user, encoding="utf-8")
    print(f"发送 part{part}/{parts}（估算 {est} tokens，max_tokens {a.max_tokens}）…")
    ok, text, usage, stop, err = send(cfg, system, user, a.max_tokens, a.stream, a.timeout)
    if not ok:
        (d / f"error-part{part}.txt").write_text(err or "", encoding="utf-8")
        print(f"  失败: {err}"); hint_on_error(err or "")
        return None
    (d / f"response-part{part}.md").write_text(text or "", encoding="utf-8")
    (d / f"meta-part{part}.json").write_text(
        json.dumps({"part": part, "usage": usage, "stop_reason": stop, "est_input": est},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    prose = parse_envelope(text or "")
    if not prose:
        print(f"  [warn] part{part} 未找到标记（stop={stop}），全文已存 response-part{part}.md")
        return None
    (d / f"part{part}.md").write_text(prose, encoding="utf-8")
    print(f"  part{part} 完成: {len(prose)} 字  stop={stop}  usage={json.dumps(usage, ensure_ascii=False)[:120]}")
    return prose


def cmd_write(a, cfg):
    d = Path(a.run_dir) if a.run_dir else new_run_dir("write", a.chapter, a.tag)
    mats = build_materials(a.chapter, d, a.soft_limit, a.extra_file, a.no_baseline)
    checks = [(kv.split("=", 1)[0], kv.split("=", 1)[1]) for kv in (a.check or [])]
    parts_done = []
    for part in range(a.start_part, a.parts + 1):
        prose = write_part(cfg, d, a.chapter, part, a.parts, mats, a)
        if prose is None:
            print(f"part{part} 未成；重跑: write --chapter {a.chapter} --run-dir {d.as_posix()} --start-part {part} --parts {a.parts}")
            return 2
        parts_done.append(prose)
    assembled = "\n\n".join(p.strip() for p in parts_done)
    (d / "assembled.md").write_text(assembled, encoding="utf-8")
    report = check_text(assembled, checks)
    (d / "checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"全章拼接: {len(assembled)} 字 -> {d / 'assembled.md'}")
    print(f"自动核对: 编号泄漏={report['编号泄漏'] or '无'} 元词={report['元词泄漏'] or '无'} "
          f"口径未命中={report['口径未命中'] or '无'} 红线={report['红线']}")
    if report["红线"]:
        print("红线项触发：交付前须人工裁决。")
    return 0


def cmd_gather(a, cfg):
    d = new_run_dir("gather", a.chapter, a.tag)
    if not CATALOG.is_file():
        print("缺 pipeline/catalog.json（自选目录）"); return 1
    docs = json.loads(read(CATALOG)).get("docs", [])
    catalog = "\n".join(f"- {d['file']} — {d['what']}（{d['size']}字）" for d in docs)
    card = read(card_path(a.chapter))
    picked_total, extra = 0, []
    for rnd in range(1, a.rounds + 1):
        got_note = ("【上一轮已为你取用】\n" + "\n".join(
            f"- {e.splitlines()[0]}" for e in extra) + "\n不要再重复取用。\n\n") if extra else ""
        user = (f"【本章写作卡】\n\n{card}\n\n{got_note}【可取用文档目录】\n\n{catalog}\n\n"
                "你是长篇小说《蜂巢》的写作者，即将写本章。目录之外、写作卡与摘录未覆盖的材料里，"
                "你还缺什么才敢动笔？返回纯 JSON（无其他文字）：\n"
                '{"need":[{"file":"bible/…","anchor":"节名或关键词","why":"一句话"}],"ready":false}\n'
                "need 合计预算 8000 字以内；材料已够则只返回 {\"ready\":true}。")
        print(f"gather 第 {rnd}/{a.rounds} 轮…")
        ok, text, usage, stop, err = send(cfg, "你是小说写作者，只输出JSON。", user, 400, False, a.timeout)
        if not ok:
            print(f"  失败: {err}"); return 2
        (d / f"round{rnd}.md").write_text(text or "", encoding="utf-8")
        jm = re.search(r"\{.*\}", text or "", re.S)
        try:
            data = json.loads(jm.group(0)) if jm else {}
        except json.JSONDecodeError:
            print(f"  第{rnd}轮非合法JSON，原文已存 round{rnd}.md"); return 2
        if data.get("ready") or not data.get("need"):
            print(f"  第{rnd}轮: 模型报告就绪"); break
        for item in data["need"]:
            fp = ROOT / item.get("file", "")
            if not fp.is_file():
                print(f"  [skip] {item.get('file')} 不存在"); continue
            body = read(fp)
            sec = section_by_anchor(body, item["anchor"]) if item.get("anchor") else None
            sec = cap(sec, 3000) if sec else cap(body, 2000)
            extra.append(f"#### {item['file']}（{item.get('anchor') or '头部'}·自选：{item.get('why','')}）\n\n{sec}")
            picked_total += len(sec)
            print(f"  +{item['file']}（{item.get('anchor') or '头部'}）{len(sec)}字")
        if picked_total > 8000:
            print("  自选材料超 8000 字预算，截停"); break
    out = d / "gather.md"
    out.write_text("\n\n".join(extra), encoding="utf-8")
    print(f"自选材料 {picked_total} 字 -> {out.as_posix()}")
    print(f"接着: write --chapter {a.chapter} --extra-file {out.as_posix()}")
    return 0


def cmd_recycle(a, cfg):
    draft = read(a.draft)
    d = new_run_dir("recycle", a.chapter, a.tag)
    card = read(card_path(a.chapter))
    summ = read(ROOT / "state" / "summaries-中卷.md")
    entries = [l for l in summ.splitlines() if l.strip().startswith("- P")][-3:]
    cst = read(ROOT / "state" / "character-state.md")
    cst_last = re.split(r"(?m)^(?=## 截至 )", cst)[-1]
    fore = read(ROOT / "state" / "foreshadows.md")
    fids = sorted(set(re.findall(r"(?<![A-Za-z0-9])F-?\d{1,2}(?![0-9])", card)))
    fore_lines = [l for l in fore.splitlines() if any(re.search(rf"\b{f}\b", l) for f in fids)][:8]
    inv = read(ROOT / "state" / "inventory.md")[-1200:]
    tl = [l for l in read(ROOT / "state" / "timeline-log.md").splitlines() if l.startswith("| P")][-3:]
    state_win = ("\n\n".join(["【近三章摘要】"] + entries + ["【人物状态窗口（末节）】", cst_last,
                   "【本章相关伏笔行】", "\n".join(fore_lines) or "（无）",
                   "【道具台账（末段）】", inv, "【时间线（末3行）】", "\n".join(tl)]))
    proto = read(ROOT / "pipeline" / "output-protocol.md")
    proto_b = proto.split("## B.")[1].split("## C.")[0] if "## B." in proto else ""
    user = f"【本章正文（拼接稿）】\n\n{draft}\n\n【状态窗口】\n\n{state_win}\n\n【输出协议】{proto_b}"
    guard_size("回收审查员", user)
    print("发送回收轮…")
    ok, text, usage, stop, err = send(cfg, "你是《蜂巢》项目的状态回收审查员，只输出一个JSON，无其他文字。",
                                      user, 2000, a.stream, a.timeout)
    if not ok:
        print(f"失败: {err}"); return 2
    (d / "response.md").write_text(text or "", encoding="utf-8")
    jm = re.search(r"```json\s*(\{.*?\})\s*```", text or "", re.S) or re.search(r"(\{.*\})", text or "", re.S)
    if jm:
        (d / "state-suggestions.json").write_text(
            json.dumps(json.loads(jm.group(1)), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"建议已存 {d / 'state-suggestions.json'}（落账仍由主代理审核）")
    else:
        print(f"未解析到JSON，原文 {d / 'response.md'}")
    return 0


def cmd_rewrite(a, cfg):
    d = new_run_dir("rewrite", a.chapter, a.tag)
    src = sorted((ROOT / "正文").glob(f"P{a.chapter:03d}-*.md"))[-1]
    original = read(src)
    mats = build_materials(a.chapter, d, a.soft_limit, a.extra_file)
    charter = (
        "【重铸章程】\n"
        "你在重铸《蜂巢》的这一章，把它当成你自己写的初稿来改。允许并鼓励大幅度重构：句子、段落组织、"
        "场景切分与顺序、切入点、细节密度都可以推倒重来。\n"
        "必须原样保留（事实层）：一切事件、数字（金额/克数/日期）、写作卡与必要原文的逐字口径、"
        "人物知情边界、伏笔拍点、道具及其归宿、章末落点。\n"
        "禁止：新增事实、新道具、新人物；提前兑现后续章节；编号与元词（同写作纪律隔离令）；"
        "把情节改到与状态台账冲突。")
    checks = [(kv.split("=", 1)[0], kv.split("=", 1)[1]) for kv in (a.check or [])]
    parts_done = []
    for part in range(1, a.parts + 1):
        lo, hi = (1600, 1800) if part == 1 else (1400, 1800)
        if part == 1:
            task = (f"【本轮任务】\n重铸稿的第 1 段（共 {a.parts} 段），约{lo}-{hi}字，从重铸稿的开头写起，"
                    "停在一个场景内的自然节拍上。\n只输出本轮正文，用 <<<CHAPTER_START>>> 与 <<<CHAPTER_END>>> 包住。")
        else:
            task = (f"【本轮任务】\n续写重铸稿的第 {part} 段（最后一段），约{lo}-{hi}字，完成重铸并收束全章，"
                    "末句是全章最重的一句；不重复已写内容。\n只输出本轮正文，用标记包住。")
        written = "\n\n".join(parts_done)
        base = assemble_user({**mats, "baseline": mats["baseline"] if part == 1 else ""},
                             part, a.parts, written, "")
        user = base + charter + "\n\n【待重铸的原章全文】\n\n" + original + "\n\n" + task
        system = read(BRIEF)
        est = guard_size(system, user)
        (d / f"prompt-part{part}.md").write_text(user, encoding="utf-8")
        print(f"发送 rewrite part{part}/{a.parts}（估算 {est} tokens）…")
        ok, text, usage, stop, err = send(cfg, system, user, a.max_tokens, a.stream, a.timeout)
        if not ok:
            (d / f"error-part{part}.txt").write_text(err or "", encoding="utf-8")
            print(f"  失败: {err}"); return 2
        (d / f"response-part{part}.md").write_text(text or "", encoding="utf-8")
        (d / f"meta-part{part}.json").write_text(json.dumps({"part": part, "usage": usage, "stop_reason": stop}, ensure_ascii=False), encoding="utf-8")
        prose = parse_envelope(text or "")
        if not prose:
            print(f"  [warn] part{part} 无标记，见 response-part{part}.md"); return 2
        (d / f"part{part}.md").write_text(prose, encoding="utf-8")
        parts_done.append(prose)
        print(f"  part{part} 完成: {len(prose)} 字 stop={stop}")
    assembled = "\n\n".join(parts_done)
    (d / "assembled.md").write_text(assembled, encoding="utf-8")
    report = check_text(assembled, checks)
    (d / "checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"重铸稿: {len(assembled)} 字 -> {d / 'assembled.md'}（提案稿，覆盖与否由作者裁决）")
    print(f"自动核对: 编号泄漏={report['编号泄漏'] or '无'} 口径未命中={report['口径未命中'] or '无'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="分段写章编排器")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "write", "gather", "recycle", "rewrite"):
        s = sub.add_parser(name)
        s.add_argument("--chapter", type=int, required=True)
        s.add_argument("--tag", default=None)
        s.add_argument("--soft-limit", type=int, default=9000)
        s.add_argument("--max-tokens", type=int, default=1800)
        s.add_argument("--timeout", type=int, default=300)
        s.add_argument("--stream", action="store_true", help="SSE流式接收；该端点流式通道不稳，默认非流式")
        s.add_argument("--no-baseline", action="store_true",
                       help="不注入P001基准节选（过载期504高发时的减负项）")
        s.add_argument("--extra-file", type=Path, default=None)
        s.add_argument("--check", action="append", default=[], help="关键词=期望(命中/未命中)")
    w = sub.choices["write"]
    w.add_argument("--parts", type=int, default=2)
    w.add_argument("--run-dir", type=Path, default=None)
    w.add_argument("--start-part", type=int, default=1)
    r = sub.choices["rewrite"]
    r.add_argument("--parts", type=int, default=2)
    g = sub.choices["gather"]
    g.add_argument("--rounds", type=int, default=2)
    rc = sub.choices["recycle"]
    rc.add_argument("--draft", type=Path, required=True)
    p = sub.choices["plan"]
    p.add_argument("--parts", type=int, default=2)
    a = ap.parse_args()
    cfg = load_cfg()
    if not cfg["key"]:
        print("缺 ANTHROPIC_API_KEY(.env)"); return 1
    return {"plan": cmd_plan, "write": cmd_write, "gather": cmd_gather,
            "recycle": cmd_recycle, "rewrite": cmd_rewrite}[a.cmd](a, cfg)


if __name__ == "__main__":
    raise SystemExit(main())
