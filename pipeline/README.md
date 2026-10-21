# pipeline — kedaya 无工具写作链路

把 [kedaya.ai](https://kedaya.ai)(Anthropic 协议,`claude-opus-5-5`,**无工具调用**)当作一次性"写章机器"用的基础设施:手动做上下文管理,一次发送、一次返回,输出协议模拟 tool call。

## 快速上手

```bash
# 0. 连通性
python pipeline/kedaya.py ping

# 1. 构建上下文包(profile: micro / lean / full)
python pipeline/build_pack.py --chapter 146 --profile micro
#    产物: pipeline/runs/<时间戳>-P146-micro/{system.md, user-stable.md, user-dynamic.md, manifest.json}

# 2. 发送并生成(自动对429/529退避重试;产物在包目录的 send-*/ 下)
python pipeline/kedaya.py send --pack-dir pipeline/runs/xxx --max-tokens 4096 --stream

# 3. 产物
#    response.md              模型全文
#    P146-draft.md            拆出的正文草稿(不自动写入 正文/,人工审核后落位)
#    state-suggestions-P146.json  状态回收建议(JSON,供主代理审核落账)
```

参数读仓库根 `.env`:`ANTHROPIC_API_KEY` / `KEDAYA_BASE_URL` / `KEDAYA_MODEL`。

## 2026-10-21 实测出的端点特性(重要)

| 特性 | 实测结论 |
| --- | --- |
| 内容上限 | **整个请求约 20K tokens(约2.5万汉字)硬上限**,system+user+多轮合计。超过后**上游收到的是空内容**,模型会答非所问(英文模板句"your question … came through empty") |
| 超限计费 | **超限部分照常计费**(60K字符探测被报 42K input_tokens)——发大包纯烧钱,必须先用 `manifest.json` 的估算法控制在限内 |
| count_tokens | `/v1/messages/count_tokens` 返回 200 但内容为空,不可用;真实 tokens 看 send 回执的 `usage.input_tokens` |
| cache_control | 请求不报错(accepted);回执有 `claude_cache_*` 字段但目前全 0,实际命中情况待观察 |
| 工具调用 | 无(站点声明);用输出协议模拟 |
| 多轮消息 | 帮助绕开上限的假设**不成立**,多轮合计同样受 ~20K tokens 总限 |
| 稳定性 | 共享限流(429"每分钟最多120次")+上游整体过载(529,连ping都会挂,晚高峰加剧),已内置指数退避重试;2026-10-21 17:55后站点持续529约半小时+ |
| token 密度 | 中文约 **0.4 token/字**(78K tokens ≈ 19.7万字),`build_pack.py` 的估算按此校准过保守系数 |

## 三档 profile(`pipeline/config.json`)

| profile | 内容 | 实测/预期 tokens | 用途 |
| --- | --- | --- | --- |
| `micro` | 文风+世界观基线卡+总纲+上一章正文+写作卡+输出协议 | ~9-13K | **当前唯一能真正跑通的档**,受 20K 硬限 |
| `lean` | +宇宙法则/工蜂体系/人物/卷纲/裁决+summaries/伏笔/钩子/交接/人物状态窗口 | 实测 78.4K | 在此站点**发不进去**(会被静默清空),保留作标准包定义,可对接其他端点 |
| `full` | bible 全部+全部规划面+大状态窗口 | 折算约 220K | 全量压入试验包,**确认此路不通**,留作档案 |

> 方案2(全量压入一次性写)被 20K 硬上限否决。方案1(督察 agent 裁剪上下文)成为唯一路径,但裁剪目标不是"挑重点",而是**砍到 2.5 万字以内**——见下文"督察 agent 职责"。

## 输出协议(tool call 模拟)

`pipeline/output-protocol.md` 定义了两段式返回:

1. `<<<CHAPTER_START>>>…<<<CHAPTER_END>>>` 包住正文(避免 JSON 转义毁掉散文);
2. 后随 ```json 围栏的状态回收建议:必须成立自检、事实新增、人物变化、伏笔钩子、装备消耗、时间线、连续性存疑。

`kedaya.py send` 自动拆出 `PXXX-draft.md` 与 `state-suggestions-PXXX.json`。**状态建议只是建议**——按项目规约,落账(`state/`)仍由主代理审核后执行,写章模型无权改状态。

## 缓存策略(设计保留,端点侧待观察)

- 发送顺序:`system`(角色+文风,完全静态)→ `user-stable`(正典设定+规划,跨章稳定)→ `user-dynamic`(状态窗口+写作卡+协议,每章变化)。公共前缀最大化。
- `send --cache-system` 会在 system 与 stable 末尾打 `cache_control: ephemeral` 断点。端点接受该字段,但回执缓存计数目前为 0;若确认无效果,保持默认关闭即可,顺序本身无成本。

## 督察 agent 职责(方案1,后续实现)

20K tokens 上限下,每章可用的"预算"约 2.5 万汉字,督察 agent 的工作:

1. **预算分配**(参考 `manifest.json` 的逐块 token 统计):文风(~3K字) + 基线卡/总纲(~3.5K字) + 上一章正文(~4.5K字) + 写作卡(~2.5K字) + 协议(~1.7K字) ≈ 15K字,**剩余约1万字**给"本章相关设定/状态摘录"——从写作卡的`来源`清单和`必要事实`出发,只摘本章触点相关的条目,而不是整文件搬运。
2. **守门**:发送前检查估算 tokens(×0.45 安全系数)不超 20K,超了就砍选读块;严禁把 `established-facts.md`(782KB,止于P120,已过时且与写作卡/summaries职能重叠)整文件带入。
3. **回收**:审 `state-suggestions-*.json` → 裁决 → 落账 `state/`;把"连续性存疑"升级给作者。
4. **复用**:同一章重试时包不变(公共前缀),改包才改。

## 待办 / 后话

- [ ] 端到端写出合格 P146 草稿:链路已验证到"内容送达+模型服从指令"(25K字符探测复述命中),卡在站点持续529。站点恢复后一条命令重试:
  `python pipeline/kedaya.py send --pack-dir pipeline/runs/20261021-175441-P146-micro --max-tokens 4096 --stream`
- [ ] 长生成时长实测(站点恢复后):4096 tokens 生成是否撞站点内部超时(当日两次529恰在61s,后证实是全局过载,但生成耗时上限仍需观察)
- [ ] 观察 cache 计数,决定 `--cache-system` 默认值(字段被接受,计数当前为0)
- [ ] established-facts.md 的职能清理(与写作卡/summaries 去重、或降级为归档;2026-10-21 发现其止于P120,落后正文25章)
- [ ] 督察 agent 的"本章相关设定摘录"生成器(写作卡`来源`→自动抽节)
- [ ] 世界观漏洞审查、大纲重写:用 `--task-file` + full 档对接其他大上下文端点(kedaya 的 20K 硬限装不下这些任务)

## 探测工具

`pipeline/probe_len.py`:测端点能吞多大内容(复述开头N字判 arrival)。支持 `--ladder 20000,60000` 与 `--channel user|system|both|multi`。上游行为变化时重跑一遍即可复核上限。


## 2026-10-22 新增基建（治理轮后）

### 督察摘录器 `pipeline/extract.py`

从写作卡"来源"锚点自动抽取本章相关设定/状态节选（确定性规则，不调模型）：
来源路径+括号锚点→目标文件内命中的节（单块≤3500字截断）；卡内 F 编号→foreshadows 对应行；卡内人物名→人物档案头部；恒定带上一章 summaries 条目+character-state 末节+timeline 末3行。软上限 12000 字符，超限按优先级截断。

```bash
python pipeline/extract.py --chapter 146          # 产出 runs/<ts>-P146-extract/relevant.md
python pipeline/build_pack.py --chapter 146 --profile micro --relevant-file <上述目录>/relevant.md
```

micro+摘录 实测 ~20K 字符（估 ≤18K tokens，真实 ≤14K）——**kedaya 20K 硬限下的标准写作包**。

### 通用会话客户端 `pipeline/ask.py`

不走上下文包的一次性问答（大纲批判分批、双盲评审、世界观问答）：
```bash
python pipeline/ask.py --tag <标签> --context a.md --context b.md --prompt-file q.md --max-tokens 5000
```
产物 `pipeline/runs/ask-<tag>-<ts>/`。

### 端点时效特性（2026-10-22 实测补充）

- **Cloudflare ~100s 网关窗**：上游整体处理（含生成）超窗即 504。探针结论：15K字符输入+微输出 OK；1.6K输入+1862 tokens 输出 OK；**大输入+长输出组合（17-20K字符输入+3500+ tokens 输出）在过载时段会 504**。
- kedaya.py 重试已覆盖 5xx 网关错；过载时段大包写作建议：拆输出（正文与状态建议分两次发）或避开高峰重试。
- 真实 token 比：中文约 0.31-0.79 token/字（文本重复度影响大），build_pack 估算按 1.08/字保守系数仍然安全。

### 双盲评测协议（pipeline/eval/）

- 两侧写作者按同一写作卡各产一稿（本地 subagent 一臂 / kedaya 一臂）→ 匿名重排为 稿1/稿2（映射只记在 eval/key.json）。
- 评委：本地 subagent ×2 + claude 会话（ask.py）×2，各自独立双盲，材料包=文风节选+基线样章+P145 尾+写作卡+评分规则（rubric-P146.md，四维100分：卡片兑现30/文风契合30/连续性20/文学20）。
- 文风基线契合是独立维度（B 维 30 分），评分必须引原句证据、不许打平手。
