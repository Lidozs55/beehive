#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kedaya 通用一次性会话客户端：发任意上下文+问题，收一份回复。

用途：大纲批判（分批）、双盲测评评审、世界观问答。与 build_pack/kedaya.py send 共用
端点与重试逻辑，但不走上下文包目录，直接拼 prompt。

用法:
  python pipeline/ask.py --tag outline-b1 --context digest.md --prompt-file q1.md --max-tokens 4000 --stream
  python pipeline/ask.py --tag judge-1 --context j1.md --context j2.md --prompt "..." --max-tokens 2000
  python pipeline/ask.py --tag t --system-file sys.md --context c.md --prompt-file q.md

产物: pipeline/runs/ask-<tag>-<时间戳>/{response.md, meta.json, prompt.md}
注意: 该端点整请求约 20K tokens 硬上限（多轮合计同样受限）——本客户端只做单发单收。
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kedaya import load_cfg, request_with_retry, hint_on_error  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="kedaya 通用一次性会话")
    ap.add_argument("--tag", required=True, help="运行标签，用于目录名")
    ap.add_argument("--prompt", default=None, help="问题文本（与 --prompt-file 二选一）")
    ap.add_argument("--prompt-file", type=Path, default=None)
    ap.add_argument("--context", action="append", default=[], type=Path, help="上下文文件，可多次")
    ap.add_argument("--system-file", type=Path, default=None, help="可选 system 文本")
    ap.add_argument("--max-tokens", type=int, default=4000)
    ap.add_argument("--temperature", type=float, default=None)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--stream", action="store_true")
    args = ap.parse_args()

    if not args.prompt and not args.prompt_file:
        print("需要 --prompt 或 --prompt-file"); return 1
    prompt = args.prompt or args.prompt_file.read_text(encoding="utf-8")
    ctx_parts = []
    for i, c in enumerate(args.context, 1):
        t = c.read_text(encoding="utf-8")
        rel = c.relative_to(ROOT).as_posix() if c.is_relative_to(ROOT) else c.name
        ctx_parts.append(f"【材料{i}: {rel}】\n\n{t}")
    user = ("\n\n".join(ctx_parts) + "\n\n" if ctx_parts else "") + prompt

    out_dir = ROOT / "pipeline" / "runs" / f"ask-{args.tag}-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "prompt.md").write_text(user, encoding="utf-8")

    cfg = load_cfg()
    body = {"model": cfg["model"], "max_tokens": args.max_tokens,
            "messages": [{"role": "user", "content": user}]}
    if args.system_file:
        body["system"] = args.system_file.read_text(encoding="utf-8")
    if args.temperature is not None:
        body["temperature"] = args.temperature

    print(f"发送 ask[{args.tag}] user={len(user)}字符 -> {out_dir.name}")
    ok, text, usage, stop, err = request_with_retry(cfg["base"] + "/v1/messages", body, cfg["key"],
                                                    args.timeout, args.stream)
    if not ok:
        print(f"失败: {err}"); hint_on_error(err or "")
        (out_dir / "error.txt").write_text(err or "", encoding="utf-8")
        return 2
    (out_dir / "response.md").write_text(text or "", encoding="utf-8")
    (out_dir / "meta.json").write_text(json.dumps(
        {"tag": args.tag, "usage": usage, "stop_reason": stop, "prompt_chars": len(user)},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n完成 usage={json.dumps(usage, ensure_ascii=False)} stop={stop}")
    print(f"回复: { (out_dir / 'response.md').as_posix() } ({len(text or '')}字符)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
