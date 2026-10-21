#!/usr/bin/env python3
"""Validate the v2 writing-phase workspace and its document boundaries."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
checks = []


def check(name, condition, details=""):
    checks.append({"name": name, "passed": bool(condition), "details": details})


def main():
    plan = json.loads((ROOT / "state/plan.json").read_text(encoding="utf-8"))
    publishing = json.loads((ROOT / "state/publishing-plan.json").read_text(encoding="utf-8"))
    check("three_volume_plan", len(plan.get("units", [])) == 117)
    check("publish_plan", len(publishing) == 351)

    cards = sorted((ROOT / "chapters/写作卡").glob("P*.md"))
    check("cards_full_set", len(cards) == 351,
          f"v2 写作卡应为 351 张，实际 {len(cards)}")
    if cards:
        nums = [re.match(r"P(\d{3})\.md", c.name) for c in cards]
        check("cards_numbered_contiguous",
              all(nums) and [int(n.group(1)) for n in nums] == list(range(1, 352)),
              "写作卡应从 P001 连续编号到 P351")

    bodies = sorted((ROOT / "正文").glob("P*.md"))
    check("prose_exists", bool(bodies), "v2 正文应已有交付")

    for path in [
        "00-项目总览与文档职能.md",
        "chapters/00-总大纲.md",
        "chapters/写作卡/00-卡片规范.md",
        "meta/派发模板.md",
        "state/handoff.md",
        "state/established-facts.md",
        "state/character-state.md",
        "state/timeline-log.md",
        "state/foreshadows.md",
        "state/summaries-上卷.md",
        "state/summaries-中卷.md",
        "state/summaries-下卷.md",
    ]:
        check(f"required_{path}", (ROOT / path).exists())

    handoff = (ROOT / "state/handoff.md").read_text(encoding="utf-8")
    check("dispatch_open", "v2_dispatch: open" in handoff,
          "写作阶段 handoff 应为 v2_dispatch: open")
    check("dispatch_flag_unique",
          len(re.findall(r"v2_dispatch:\s*\w+", handoff)) == 1,
          "v2_dispatch 标记只应出现一次")
    for name in ("established-facts.md", "character-state.md", "timeline-log.md", "foreshadows.md"):
        text = (ROOT / "state" / name).read_text(encoding="utf-8")
        check(f"nonempty_{name}", "当前没有 v2" not in text and len(text.strip()) > 100)

    # 拆分表与 JSON 单源一致（A2：05 是生成物）
    split = (ROOT / "chapters/05-发布章节拆分.md").read_text(encoding="utf-8")
    check("split_is_generated", "由 state/publishing-plan.json 生成" in split,
          "05 表头应注明由 publishing-plan.json 生成")
    mismatch = sum(
        1
        for e in publishing
        if f"| {e['id']} | {e['unit']}-{e['part']} | {e['event'].replace('|', chr(92) + '|')} | {e['target_chars']} |" not in split
    )
    check("split_in_sync", mismatch == 0, f"05 表与 publishing-plan.json 有 {mismatch} 行不同步，运行 tools/export_split.py")

    # 派发指针与正文文件一致性
    m = re.search(r"下一可派发章节：(P\d{3})", handoff)
    if m:
        nxt = m.group(1)
        nxt_num = int(nxt[1:])
        written = {int(re.match(r"P(\d{3})", b.name).group(1)) for b in bodies if re.match(r"P(\d{3})", b.name)}
        check("next_dispatch_consistent",
              nxt_num - 1 in written and nxt_num not in written,
              f"{nxt} 的前一章应已交付、本章不应已有正文（写完未回收的断点在回收后自愈）")
        if nxt_num - 1 in written:
            prev = f"P{nxt_num - 1:03d}"
            summaries = (ROOT / "state/summaries-中卷.md").read_text(encoding="utf-8")
            check("handoff_recovered_prev",
                  prev in summaries,
                  f"handoff 指向 {nxt} 时，{prev} 应已回收进 summaries-中卷")

    # 重复小节标题检查（历史出现过 "## 开放中" 重复）
    for name in ("foreshadows.md", "handoff.md"):
        text = (ROOT / "state" / name).read_text(encoding="utf-8")
        headers = re.findall(r"^## .+$", text, flags=re.M)
        dup = {h for h in headers if headers.count(h) > 1}
        check(f"no_duplicate_headers_{name}", not dup, f"重复小节标题: {sorted(dup)}")

    report = {"scope": "v2 writing phase", "checks": checks,
              "passed": sum(x["passed"] for x in checks), "total": len(checks)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
