#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kedaya.ai (Anthropic协议, 无工具调用) 客户端: ping / count / send。

用法:
  python pipeline/kedaya.py ping
  python pipeline/kedaya.py count --pack-dir pipeline/runs/<包目录>
  python pipeline/kedaya.py send  --pack-dir pipeline/runs/<包目录> --max-tokens 8192 [--stream]
  python pipeline/kedaya.py send  --pack-dir ... --max-tokens 32   # 探测输入是否超限(输出截断无妨)

端点/模型/密钥读仓库根 .env: ANTHROPIC_API_KEY, KEDAYA_BASE_URL, KEDAYA_MODEL。
send 产物写在包目录的 send-<时间戳>/ 下:
  response.md 全文 | raw.json 原始回执 | meta.json 用量与耗时
  chapter-PXXX-draft.md 正文 | state-suggestions-PXXX.json 状态回收建议(JSON)
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def load_cfg() -> dict:
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    def get(k, d=None):
        return os.environ.get(k) or env.get(k) or d
    return {
        "key": get("ANTHROPIC_API_KEY"),
        "base": get("KEDAYA_BASE_URL", "https://kedaya.ai").rstrip("/"),
        "model": get("KEDAYA_MODEL", "claude-opus-5-5"),
    }


def build_messages(pack_dir: Path, cache_system: bool):
    """返回 (system字段, messages字段)。默认 stable+dynamic 合并为一条 user 消息;
    --cache-system 时 system 变为带 cache_control 的块数组, user 拆 stable/dynamic 两块,
    在 stable 末尾打缓存断点以复用公共前缀。"""
    system_text = (pack_dir / "system.md").read_text(encoding="utf-8")
    stable = (pack_dir / "user-stable.md").read_text(encoding="utf-8")
    dynamic = (pack_dir / "user-dynamic.md").read_text(encoding="utf-8")
    if cache_system:
        system = [{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}]
        content = [
            {"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": dynamic},
        ]
    else:
        system = system_text
        content = stable + "\n\n" + dynamic
    return system, [{"role": "user", "content": content}]


def http_post(url: str, body: dict, key: str, timeout: int, stream: bool = False):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("content-type", "application/json")
    req.add_header("accept", "text/event-stream" if stream else "application/json")
    req.add_header("x-api-key", key)
    req.add_header("authorization", "Bearer " + key)
    req.add_header("anthropic-version", "2023-06-01")
    return urllib.request.urlopen(req, timeout=timeout)


def request_once(url: str, body: dict, key: str, timeout: int, stream: bool):
    """返回 (ok, text_or_json, usage, err_str)。"""
    try:
        with http_post(url, body, key, timeout, stream) as resp:
            if not stream:
                raw = json.loads(resp.read().decode("utf-8"))
                text = "".join(b.get("text", "") for b in raw.get("content", []) if b.get("type") == "text")
                return True, text, raw.get("usage", {}), raw.get("stop_reason"), None
            texts, usage, stop = [], {}, None
            for raw_line in resp:
                line = raw_line.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    ev = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                t = ev.get("type")
                if t == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                    texts.append(ev["delta"]["text"])
                    print(ev["delta"]["text"], end="", flush=True)
                elif t == "message_start":
                    usage["input_tokens"] = ev.get("message", {}).get("usage", {}).get("input_tokens")
                elif t == "message_delta":
                    usage.update({k: v for k, v in ev.get("usage", {}).items() if v is not None})
                    stop = ev.get("delta", {}).get("stop_reason", stop)
                elif t == "error":
                    return False, None, usage, stop, json.dumps(ev, ensure_ascii=False)
            print()
            return True, "".join(texts), usage, stop, None
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8", "replace")
        return False, None, {}, None, f"HTTP {e.code}: {body_text}"
    except Exception as e:  # noqa: BLE001
        return False, None, {}, None, f"{type(e).__name__}: {e}"


def hint_on_error(err: str):
    m = re.search(r"(\d[\d,]*)\s*tokens?\s*>", err) or re.search(r"maximum[^0-9]{0,20}(\d[\d,]*)", err, re.I)
    if re.search(r"prompt is too long|context length|maximum.*tokens|too many tokens", err, re.I):
        print("\n[判定] 输入超出该端点上下文上限。" + (f"回执提示: {m.group(1)}" if m else ""))
    elif "invalid" in err.lower() and "model" in err.lower():
        print("\n[判定] 模型名可能不被该端点接受,检查 KEDAYA_MODEL。")
    elif "401" in err or "Unauthorized" in err:
        print("\n[判定] 鉴权失败,检查 .env 的 ANTHROPIC_API_KEY。")


def parse_envelope(text: str, chapter_id: str):
    """从回复中拆出正文与状态建议JSON。"""
    m = re.search(r"<<<CHAPTER_START>>>\s*(.*?)\s*<<<CHAPTER_END>>>", text, re.S)
    chapter = m.group(1).strip() if m else None
    data = None
    jm = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not jm:
        jm = re.search(r"(\{.*\})", text, re.S)
    if jm:
        try:
            data = json.loads(jm.group(1))
        except json.JSONDecodeError:
            data = None
    return chapter, data


def request_with_retry(url, body, key, timeout, stream, retries=4, base_delay=30.0, log=print):
    """429/529/5xx 自动指数退避重试(站点有共享限流,上游偶发过载)。"""
    attempt = 0
    while True:
        attempt += 1
        ok, text, usage, stop, err = request_once(url, body, key, timeout, stream)
        if ok:
            return ok, text, usage, stop, err
        retryable = err and (
            "429" in err[:9]
            or (err.startswith("HTTP 5") and "500" not in err[:9])  # 502/503/504/529 等网关/过载
            or "RATE_LIMITED" in err
            or "overloaded" in err.lower()
        )
        if retryable and attempt <= retries:
            delay = base_delay * (2 ** (attempt - 1))
            log(f"  端点限流/过载({str(err)[:80]}),{delay:.0f}s后第{attempt}/{retries}次重试…")
            time.sleep(delay)
            continue
        return ok, text, usage, stop, err


def cmd_count(args, cfg):
    system, messages = build_messages(Path(args.pack_dir), False)
    body = {"model": cfg["model"], "messages": messages}
    if isinstance(system, str):
        body["system"] = system
    url = cfg["base"] + "/v1/messages/count_tokens"
    t0 = time.time()
    ok, _, usage, _, err = request_once(url, body, cfg["key"], args.timeout, False)
    if ok:
        print(f"count_tokens 成功: input_tokens={json.dumps(usage, ensure_ascii=False)} 耗时{time.time()-t0:.1f}s")
    else:
        print(f"count_tokens 不可用: {err}")
        print("(端点可能不提供该接口,直接用 send --max-tokens 32 探测。)")


def cmd_send(args, cfg):
    pack_dir = Path(args.pack_dir)
    system, messages = build_messages(pack_dir, args.cache_system)
    manifest = {}
    mp = pack_dir / "manifest.json"
    if mp.is_file():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
    chapter_id = manifest.get("chapter", "P???")
    body = {"model": cfg["model"], "max_tokens": args.max_tokens, "messages": messages}
    body["system"] = system  # str 或带cache_control的块数组,两种协议都接受
    if args.temperature is not None:
        body["temperature"] = args.temperature

    out_dir = pack_dir / f"send-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"发送: model={cfg['model']} max_tokens={args.max_tokens} stream={args.stream} -> {out_dir.name}")
    t0 = time.time()
    ok, text, usage, stop, err = request_with_retry(cfg["base"] + "/v1/messages", body, cfg["key"],
                                                    args.timeout, args.stream)
    elapsed = time.time() - t0
    if not ok:
        print(f"\n请求失败({elapsed:.0f}s): {err}")
        hint_on_error(err or "")
        (out_dir / "error.txt").write_text(err or "", encoding="utf-8")
        sys.exit(2)

    (out_dir / "response.md").write_text(text or "", encoding="utf-8")
    meta = {"model": cfg["model"], "max_tokens": args.max_tokens, "elapsed_s": round(elapsed, 1),
            "usage": usage, "stop_reason": stop, "pack_dir": pack_dir.name,
            "pack_est_tokens": manifest.get("grand_est_tokens")}
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n完成({elapsed:.0f}s) stop_reason={stop} usage={json.dumps(usage, ensure_ascii=False)}")
    if args.max_tokens <= 64:
        print("(探测模式:输出截断属预期,只验证输入是否被接受。)")

    chapter, data = parse_envelope(text or "", chapter_id)
    if chapter:
        cp = out_dir / f"{chapter_id}-draft.md"
        cp.write_text(chapter if chapter.startswith("# ") else f"# {chapter_id}\n\n" + chapter, encoding="utf-8")
        print(f"正文已拆出: {cp.name} ({len(chapter)}字符)")
    else:
        print("未找到 <<<CHAPTER_START/END>>> 标记(可能输出被截断或模型未守协议),全文见 response.md")
    if data is not None:
        sp = out_dir / f"state-suggestions-{chapter_id}.json"
        sp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"状态建议已拆出: {sp.name}")
    else:
        print("未解析到状态建议JSON(若输出完整,检查模型是否守协议)。")


def cmd_ping(args, cfg):
    body = {"model": cfg["model"], "max_tokens": 32,
            "messages": [{"role": "user", "content": "连通性测试。请只输出两个字:正常"}]}
    ok, text, usage, stop, err = request_with_retry(cfg["base"] + "/v1/messages", body, cfg["key"],
                                                    args.timeout, False, retries=2, base_delay=20.0)
    if ok:
        print(f"ping 成功: 回复={text!r} usage={json.dumps(usage, ensure_ascii=False)} stop={stop}")
    else:
        print(f"ping 失败: {err}")
        hint_on_error(err)
        sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description="kedaya.ai Anthropic协议客户端")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("ping",):
        p = sub.add_parser(name)
        p.add_argument("--timeout", type=int, default=120)
    p = sub.add_parser("count")
    p.add_argument("--pack-dir", required=True)
    p.add_argument("--timeout", type=int, default=120)
    p = sub.add_parser("send")
    p.add_argument("--pack-dir", required=True)
    p.add_argument("--max-tokens", type=int, default=8192)
    p.add_argument("--stream", action="store_true", help="用SSE流式接收(该端点流式通道不稳,2026-10-23实测返回空内容;默认关)")
    p.add_argument("--cache-system", action="store_true", help="system与stable块加cache_control断点(端点若不支持会400)")
    p.add_argument("--temperature", type=float, default=None)
    p.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()
    cfg = load_cfg()
    if not cfg["key"]:
        print("缺 ANTHROPIC_API_KEY(.env)"); sys.exit(1)
    {"ping": cmd_ping, "count": cmd_count, "send": cmd_send}[args.cmd](args, cfg)


if __name__ == "__main__":
    main()
