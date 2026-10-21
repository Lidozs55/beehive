#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双盲测评编排：匿名化两稿 + 记录映射 key.json。评委提示由主代理另发。"""
import json
import random
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

EVAL = Path(__file__).resolve().parent.parent / "pipeline" / "eval"


def main() -> int:
    wa = (EVAL / "W-A-P146.md").read_text(encoding="utf-8")
    wb = (EVAL / "W-B-P146.md").read_text(encoding="utf-8")
    # 剥可能的章节标记残壳
    import re
    def clean(t):
        t = re.sub(r"<<<CHAPTER_(START|END)>>>\s*", "", t)
        return t.strip()
    wa, wb = clean(wa), clean(wb)
    order = ["W-A", "W-B"]
    random.seed()  # 真随机
    random.shuffle(order)
    mapping = {}
    for i, who in enumerate(order, 1):
        text = wa if who == "W-A" else wb
        (EVAL / f"blind/稿{i}.md").parent.mkdir(exist_ok=True)
        (EVAL / f"blind/稿{i}.md").write_text(text, encoding="utf-8")
        mapping[f"稿{i}"] = {"who": who, "chars": len(text)}
    (EVAL / "key.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(mapping, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
