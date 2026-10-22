# pipeline — 外部模型写作链路（kedaya / claude-opus-5-5）

把 [kedaya.ai](https://kedaya.ai)（Anthropic 协议，`claude-opus-5-5`，**无工具调用**）当作**主写作者**用：手动做上下文管理，一章拆 2-3 段独立请求，护栏材料每段全量随行，状态回收与写作分轮。端点/模型/密钥读仓库根 `.env`（`ANTHROPIC_API_KEY` / `KEDAYA_BASE_URL` / `KEDAYA_MODEL`）。

## 生产写作（write_chapter.py）

```bash
# 0. 连通性
python pipeline/kedaya.py ping

# 1. 干跑看包体量（不调模型）
python pipeline/write_chapter.py plan --chapter 146

# 2. 分段写全章（默认2段；大章 --parts 3）
python pipeline/write_chapter.py write --chapter 146 --parts 2 \
  --check 扁木盒=命中 --check 按时睡觉=命中 --check 铁皮=未命中

# 3. （可选）状态回收建议——主代理审核后落账，写章模型无权改状态
python pipeline/write_chapter.py recycle --chapter 146 --draft <拼接稿>

# 断点续跑（过载期 504/空响应后）
python pipeline/write_chapter.py write --chapter 146 --parts 2 \
  --run-dir pipeline/runs/write-P146-…  --start-part 2
```

产物在 `pipeline/runs/write-PXXX-<时间戳>/`：`partN.md`、`assembled.md`（拼接稿）、`checks.json`（自动核对：编号泄漏/元词/逐字口径命中）、逐段 `meta-partN.json`（真实 token 用量）。**草稿不自动写入 `正文/`**：主代理按卡片核对+审读后落位并回收状态。

### 每段注入什么（顺序即发送顺序）

| 块 | 内容 | 说明 |
| --- | --- | --- |
| system | `pipeline/writer_brief.md` | style-guide 的蒸馏版，两者同源维护；含编号/元词隔离令 |
| 世界快照 | 基线卡§最小世界快照 | 恒定 |
| 语言基准 | P001 开头 1400 字 | **仅第 1 段**：声音由已写段落延续，不重复占预算 |
| 上一章结尾 | 尾部 1100 字 | 衔接 |
| 本章写作卡 | 全卡 | 硬约束+必要原文（护栏必须上卡） |
| 本章相关摘录 | `extract.py` 产出（`--soft-limit` 默认 9000 字） | **每段全量随行，不得为后续段瘦身**（P146 双盲教训） |
| 已写出的本章正文 | 前序段落原文 | 续段无缝衔接 |
| 任务 | 分段指令 | 首段开场/中段推进/末段收束+末句最重 |

### 可选：自选材料轮（gather）

```bash
python pipeline/write_chapter.py gather --chapter 146 --rounds 2
python pipeline/write_chapter.py write --chapter 146 --extra-file <gather目录>/gather.md
```

模型先看目录（`pipeline/catalog.json`）返回纯 JSON 点菜，取用后并入摘录再写作。定位是**补充**：模型点不出它不知道的正典（盲区仍靠卡片+摘录兜底），适合新场景/大群像章。

### 重铸模式（rewrite）——语言风格调优机

```bash
python pipeline/write_chapter.py rewrite --chapter 145 --parts 2
```

注入全章原文+卡片+摘录+重铸章程：允许大幅重构句子/段落/场景组织，事实层（数字、逐字口径、知情边界、伏笔拍点、道具归宿）原样保留。产物是**提案稿**（`runs/rewrite-PXXX-…/assembled.md`），是否覆盖 `正文/` 由作者裁决；覆盖时状态层须复核。

## 端点特性（实测备忘）

- **整请求约 20K tokens 硬上限**（system+user 合计；多轮同样受限）。超限上游收到空内容、答非所问，且**照常计费**。`write_chapter.py` 发送前估算（保守系数 1.08 字/token）超 19500 阻断。
- **单次输出约 1.5K tokens**（1500-1800 汉字后自然收束）→ 一章 3300 字拆 2-3 段。
- **Cloudflare ~100s 网关窗**：**"大输入+长输出"组合（~8K+ tokens 输入配 ~1.5K 输出）在上游慢的时段会 504**——即使小输入小输出各自都通（2026-10-23 复核：8K输入+35输出 9s OK；67输入+990输出 42s OK；同尺寸组合反复 504）。应对：等窗口（重试循环/`--run-dir` 续跑）或 `--no-baseline --soft-limit 6000` 减负。
- **SSE 流式通道不稳**（2026-10-23 实测返回空内容且无 error 事件）→ `write_chapter.py` 默认**非流式**，`--stream` 仅在验证可用时开。
- **空 200**（HTTP 200 但内容为空）亦为过载期表现——`send()` 已内置空响应自动重发。
- 真实 token 比中文约 0.31-0.79 token/字（重复度影响大）；`count_tokens` 接口不可用；`cache_control` 被接受但计数为 0。
- 共享限流 429（每分钟 120 次）+ 峰期 529 整体过载（晚间加剧），内置指数退避。

## 其他工具

- `kedaya.py`：ping / count / send（单发旧链路，配合 `build_pack.py` 的整包）。
- `ask.py`：通用一次性问答（大纲批判、评审、世界观问答）：`--tag X --context a.md --prompt-file q.md`。
- `probe_len.py`：端点容量探针（上游行为变化时复核用）。
- `blind_setup.py`：双盲匿名化（写稿臂→稿1/稿2 + key 映射）。
- `build_pack.py`：旧版整包构建（micro/lean/full 三档定义仍在 `config.json`，lean/full 在此端点发不进去，留作对接其他端点的标准包定义）。

## 评测记录

- 双盲对照 P146（subagent 臂 3:1 胜 kedaya 臂）+ 复盘定责（败因=half2 摘录被剃光，护栏补齐后五病灶全消）：`pipeline/eval/EVAL-REPORT-P146.md`、`audits/2026-10-22-双盲排查-模型真实性独立复核.md`。
- 外部模型大纲批判五批：`audits/2026-10-22-外部模型大纲批判-汇编与裁决.md`。
