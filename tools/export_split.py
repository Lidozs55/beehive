#!/usr/bin/env python3
"""从 state/publishing-plan.json 生成 chapters/05-发布章节拆分.md。

章节级拆分的唯一事实源是 publishing-plan.json（2026-10-22 文档治理 A2 裁决）。
本表是生成物：调整拆分时改 JSON 后运行 `python tools/export_split.py`。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PREAMBLE = """# 发布章节拆分 · 351章事件骨架

> **本表由 state/publishing-plan.json 生成（tools/export_split.py），不要手改。**
> 调整拆分：改 JSON → 运行生成器 → 提交两者。
> P=发布章，U/M/D=叙事单元。前18章另有场景卡；此表其余行是事件骨架，不冒充351份完整场景细纲。
> 同一单元第一/二章在本行目标受阻或下一行选择形成时截断，不用任意删句制造悬念。第三章接单元详纲的钩子。
> 字数是预算，不是必须注水的配额。
"""


def main() -> int:
    entries = json.loads((ROOT / "state/publishing-plan.json").read_text(encoding="utf-8"))
    lines = [PREAMBLE, "| 发布章 | 单元段落 | 事件与变化 | 预算字数 |", "|---|---|---|---|"]
    for e in entries:
        unit = f"{e['unit']}-{e['part']}"
        event = e["event"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {e['id']} | {unit} | {event} | {e['target_chars']} |")
    out = ROOT / "chapters/05-发布章节拆分.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"generated {out} with {len(entries)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
