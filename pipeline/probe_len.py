#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测 kedaya 端点实际能吞下多大的用户内容。

构造 N 字符的中文填充文本(从仓库文件循环拼接),让模型复述开头若干字,
据此判断内容是否真的到达上游。用法:
  python pipeline/probe_len.py --chars 50000
  python pipeline/probe_len.py --ladder 50000,100000,150000,200000
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
from kedaya import load_cfg, request_once  # noqa: E402

FILLER_SOURCES = ["bible/装备体系/01-道具仓库.md", "state/summaries-中卷.md", "style-guide.md"]


def make_filler(chars: int) -> str:
    parts, total = [], 0
    for rel in FILLER_SOURCES:
        t = (ROOT / rel).read_text(encoding="utf-8")
        parts.append(t)
        total += len(t)
        if total >= chars:
            break
    text = "\n".join(parts)
    while len(text) < chars:
        text += "\n" + text
    return text[:chars]


def probe(chars: int, cfg, head_echo: int = 24, channel: str = "user"):
    filler = make_filler(chars)
    real_head = filler[:head_echo].replace("\n", " ")
    task = (f"问题:请原样输出《参考资料》正文的头{head_echo}个字(从'<<<资料开始>>>'之后算起)。"
            f"只输出这{head_echo}个字,不要任何其他文字。")
    if channel == "user":
        content = f"以下是一份《参考资料》,共约{chars}字符:\n\n<<<资料开始>>>\n{filler}\n<<<资料结束>>>\n\n{task}"
        system = "你是测试被试。严格按用户指令做复述题,不要发挥。"
    elif channel == "system":
        system = "你是测试被试。严格按用户指令做复述题,不要发挥。\n\n以下是一份《参考资料》:\n\n<<<资料开始>>>\n" + filler + "\n<<<资料结束>>>\n"
        content = task + "\n(参考资料在system里。)"
    else:  # both: 一半在system,一半在user
        half = filler[: chars // 2]
        system = ("你是测试被试。严格按用户指令做复述题,不要发挥。\n\n《资料A》:\n<<<资料开始>>>\n"
                  + half + "\n<<<资料结束>>>\n")
        content = (f"《资料B》,共约{chars//2}字符:\n\n<<<资料开始>>>\n{filler[chars//2:]}\n<<<资料结束>>>\n\n"
                   + task.replace("《参考资料》", "《资料B》"))
    if channel == "multi":
        # 拆成多条5K字符的user轮次(assistant短应答隔开),最后一轮放任务
        system = "你是测试被试。严格按最后一条用户指令做复述题,不要发挥。"
        msgs = []
        chunk = 5000
        pieces = [filler[i:i + chunk] for i in range(0, len(filler), chunk)]
        for i, pc in enumerate(pieces):
            msgs.append({"role": "user", "content": f"《资料》第{i+1}段:\n<<<资料开始>>>\n{pc}\n<<<资料结束>>>"})
            msgs.append({"role": "assistant", "content": "收到。"})
        msgs.append({"role": "user", "content": task.replace("《参考资料》正文的头", "全部《资料》首尾拼接后正文的头")})
        messages_body = msgs
    else:
        messages_body = [{"role": "user", "content": content}]
    body = {"model": cfg["model"], "max_tokens": 128, "system": system,
            "messages": messages_body}
    t0 = time.time()
    ok, text, usage, stop, err = request_once(cfg["base"] + "/v1/messages", body, cfg["key"], 300, False)
    if not ok:
        print(f"[{chars:>7} 字符 {channel:>6}] 失败: {err[:300]}")
        return
    got = (text or "").strip().replace("\n", " ")
    core = "".join(got.split())
    hit = "".join(real_head.split())[:10] in core
    print(f"[{chars:>7} 字符 {channel:>6}] input_tokens={usage.get('input_tokens')} 耗时{time.time()-t0:.0f}s "
          f"复述{'命中' if hit else '未命中'}")
    print(f"    期望头: {real_head[:40]}")
    print(f"    实际回: {got[:80]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", type=int, default=None)
    ap.add_argument("--ladder", type=str, default=None, help="逗号分隔的字符数序列")
    ap.add_argument("--channel", default="user", choices=["user", "system", "both", "multi"])
    args = ap.parse_args()
    cfg = load_cfg()
    sizes = [int(x) for x in args.ladder.split(",")] if args.ladder else ([args.chars] if args.chars else [50000])
    for s in sizes:
        probe(s, cfg, channel=args.channel)


if __name__ == "__main__":
    main()
