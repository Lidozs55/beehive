# 《蜂巢》写作工作流与引擎操作手册

> 本手册与纯写作技法（`docs/WRITING_CRAFT.md`）分离，仅记录命令行检查、编译视图与正文元数据流程。

## 七、Stage 4 正文写作防剧透与引擎自检工作流（`ADR-010` 强制执行）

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

## 九、Stage 4 正文章节 Frontmatter 与日更校验流（原 `chapters/README.md` 并入）

正文章节统一存放在 `manuscript/chapters/`（命名 `ch_0001.md`、`ch_0002.md` ...），头部须带标准 YAML Frontmatter（`chapter, title, volume, week, realm, pov, location, characters_present, foreshadowing_touched, items_used, summary, cliffhanger, status`）：
- 生成新章骨架：`beehive chapter new --ch 2 --pov CHR-LU-CHEN`
- 获取防剧透硬状态上下文包：`beehive query context-pack --ch 1 --pov CHR-LU-CHEN`（文风语态与跨章长记忆由写作主控 Agent 管理）
- 完稿校验：`beehive check --strict-ids`
