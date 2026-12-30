# 《蜂巢》写作工作流与引擎操作手册

> 本手册与纯写作技法（`docs/WRITING_CRAFT.md`）分离，仅记录命令行检查、编译视图与正文元数据流程。

## 一、Stage 4 正文写作防剧透与引擎自检工作流（SSOT 工程架构强制执行）

进入阶段四正文写作后，为彻底杜绝口径漂移、跨章剧透、账本算错与对话直呼编号，所有章节创作（无论人工撰写或 AI 辅助）必须严格遵守以下两步闭环工作流：

1. **动笔前（强制防剧透上下文注入）**：
   - 写第 `N` 章（或对应章节批次）之前，**必须先在仓库根目录调用引擎生成防剧透上下文包**：
     ```bash
     python3 -m tools.engine.cli query context-pack --ch 1
     ```
   - 引擎会自动按时间线过滤掉所有在 `chapter > N` 才解锁的实体、隐藏设定、未触发伏笔与未来关系，同时注入截至第 `N` 章的精确角色状态、当前持有道具/符文、实时账本余额与适用俗名提示。写作时**严禁越权引用上下文包之外的未来设定**。
2. **完稿后（强制 L1/L2 门禁自检）**：
   - 章节草稿落盘后，必须运行引擎校验命令：
     ```bash
     python3 -m tools.engine.cli check --strict-ids
     ```
   - 确保 **0 errors**（自动拦截废弃口径 `L1-DEPRECATED`、角色对话直呼编号 `L1-DIEGETIC-CODE-IN-DIALOGUE`、非法实体引用 `L2-UNKNOWN-ENTITY-ID`）并审阅 `L1-SKILL-NAME-IN-DIALOGUE` 警告，全部清零后方可定稿合入。

## 二、Stage 4 正文章节 Frontmatter 与日更校验流

正文章节统一存放在 `chapters/`（命名 `ch_0001.md`、`ch_0002.md` ...），头部须带标准 YAML Frontmatter（`chapter, title, volume, week, realm, pov, location, characters_present, foreshadowing_touched, items_used, summary, cliffhanger, status`）：
- 生成新章骨架：`uv run beehive chapter new --ch 2 --pov CHR-LU-CHEN`
- 获取防剧透硬状态上下文包：`uv run beehive query context-pack --ch 1 --pov CHR-LU-CHEN`（文风语态与跨章长记忆由写作主控 Agent 管理）
- 完稿校验：`uv run beehive check --strict-ids`

## 三、仓库工程架构决策（原工程规范归档）

- **架构范式**：采用 `canon/` 唯一事实源（强结构用 YAML、长文角色/试炼与大纲放 `bible/`、事件与账本合并溯源）+ `tools/engine/` 校验/图谱/防剧透上下文包 + `dist/` 按需编译三层只读视图（不入库）。
- **设计取舍**：弃用手工维护分散文档、单文件硬塞或巨型编译文档方案，确保设定、账本与正文均处于引擎门禁与 CI 校验之下。

## 四、试炼排程器与历史回放使用边界

- **历史事件回放**：按 `card_teams` 记录逐张结算，未列入同一张卡的同场人员不随该卡重置。历史事件跨度混有休整期，不能直接据其结束章推断实际完成周。
- **新排程调用**：调用 `tools.engine.schedule.settle` 时，每张组队卡单独调用，传入已通过 `T-28h` 锁单审核的成员名单、实际起止周及随机源；单人调用代表自然任务。
- **状态与期限约束**：Phase 2 首次排程传 `last=None`，跨阶段时清空上一阶段的任务类型；每次出勤前须按实际恢复情况更新 `ready`，下一窗口超过 104 周服役期限时不得继续常规排班。
- **模块职责边界**：排程器只负责窗口与间隔结算，不处理组队卡费扣除、医学恢复判定或自动补造历史任务。
