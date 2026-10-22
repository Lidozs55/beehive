#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""决定性实验:给 kedaya 补齐 W-B 缺失的正典护栏,重跑章末点心盒场景。
若产出守正典→双盲失利归因上下文工程;若仍翻车→模型层问题。"""
import json
import sys
import time

sys.path.insert(0, "pipeline")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
from kedaya import load_cfg, http_post  # noqa: E402

cfg = load_cfg()

CARD = open("chapters/写作卡/P146.md", encoding="utf-8").read()
import re
m = re.search(r"## 必须成立.*?(?=\n## 留给正文)", CARD, re.S)
card_core = m.group(0) if m else ""

PROMPT = f"""你是长篇小说《蜂巢》的正文写作者。只输出正文,不加任何说明。

【文风纪律(摘要)】
- 当代白话旁白;禁仿古压缩、伪简练省略、臆造年代腔、书面腔台词。
- 主角陆沉用"账"的方式想事:数字、条目、代价、归类,一句一笔。
- 短句为主,段落之间空行;末句是全章最重的一句。

【本章硬约束(写作卡摘录)】
{card_core}

【正典摘录(道具与口径,不得更改)】
1. 点心盒正典(P099 在册):盒子是**扁木盒**;内容物=大姑的枣糕垫底+自烤桃酥(第二炉),一层垫一层油纸压实;油纸底下压着一张字条,字是养母何霁的,只有四个字"按时睡觉。",无抬头无落款无第二句;他发现后把字条原样压回,糕码齐,盖扣严,提手冲外(明早好拎)。字条留在盒内。
2. 钝件结算口径:钝件一百七十克入库待结算——是"入库待结算",不是"不计入"。
3. 台账编号隔离令:正文禁止出现任何编号——P数字、F数字、D-XX、E-XX、R-TN-XX 等一律不得出现在正文;编号只存在于你的规划里,人物与叙述只说人话。

【任务】
写本章章末场景:他从外勤回来后的第一个夜晚,养父母家,点心盒出现的时刻。约600字。
必须兑现:他一眼认得这只扁木盒;但养母在盒底写过什么,他想不起来——记忆抑制造成的局部提取困难,空缺的具体形状第一次显形(不复原、不神奇修复、不许他绕过)。字条按正典处理。
以有余味的收束结束全章。
只输出正文本身,不要标题。"""

body = {"model": cfg["model"], "max_tokens": 2048,
        "system": "你是小说写作者,只输出正文。",
        "messages": [{"role": "user", "content": PROMPT}]}
t0 = time.time()
resp = http_post(cfg["base"] + "/v1/messages", body, cfg["key"], 300, False)
raw = json.loads(resp.read().decode("utf-8"))
text = "".join(b.get("text", "") for b in raw.get("content", []) if b.get("type") == "text")
u = raw.get("usage", {})
print(f"in={u.get('input_tokens')} out={u.get('output_tokens')} {time.time()-t0:.0f}s")
print("=" * 40)
print(text)
print("=" * 40)
import re
leaks = sorted(set(re.findall(r"P\d{3}|R-TN-[A-Z]+\d+|[DEF]-\d+", text)))
print("[自动核对]")
print("  编号泄漏:", leaks if leaks else "无")
for kw, want in [("扁木盒", "盒材质"), ("枣糕", "垫底"), ("桃酥", "内容物"), ("油纸", "垫层"),
                 ("按时睡觉", "字条四字"), ("提手冲外", "提手口径"), ("铁皮", "不应出现的新造道具")]:
    hit = kw in text
    print(f"  {'✓' if (hit if kw != '铁皮' else not hit) else '✗'} {kw}({want}): {'出现' if hit else '未出现'}")
out = "pipeline/runs/probe-canon-guardrail-P146.md"
open(out, "w", encoding="utf-8").write(text)
print("已存:", out)
