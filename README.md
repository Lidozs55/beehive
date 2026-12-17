# Beehive（《蜂巢》）

《蜂巢》1,024 章长篇硬核规则流 / 科幻奇幻小说的单一事实源（SSOT）仓库与校验引擎。

## 资产域架构

| 顶层目录 | 资产性质 | 维护规则 |
| :--- | :--- | :--- |
| `data/` | **机器可校验 SSOT 数据源**（常量、ADR、合并实体、事件、伏笔、扁平化角色卡 `profiles/`、试炼卡） | 所有数值、ID、因果与状态机的唯一事实源；`gear.yaml` 军械通过 `mirror_of` 引用 `items.yaml` 零双写 |
| `story/` | **人工创作文本**（`lore/` 虚构世界观散文、`outlines/` 全书与分卷大纲、`chapters/` 正文） | 人写给人读；大纲使用无编号语义标题，由引擎动态生成章节编号目录 |
| `docs/` | **写作元规范与工作流手册**（`writing-guide.md`） | 作者与审校流程文档，与虚构世界观解耦，不参与正文词库 Lint |
| `compiled/` | **全自动编译只读视图**（L0 导航与基线卡、L1 领域总览与动态大纲目录、L2 实体目录） | 由 `beehive compile` 生成，严禁手工编辑 |
| `engine/` & `tests/` | **世界观校验、时间线重放、符文盘求解、Lint、证据聚合与编译工具链** | 保持极简模块化；路径统一由 `engine/paths.py` 管理 |

## 快速开始

```bash
pip install -e ".[dev]"

# 1. 全量校验（schema、外键、宏观稳态、时间线因果、章节 frontmatter）
beehive validate

# 2. 重新编译 compiled/ 只读视图并同步大纲试炼块
beehive compile

# 3. 严格 ID 与文风/双界隔离 Lint
beehive lint --strict-ids data/ story/

# 4. 跨源一致性审计（compiled/ 新鲜度、内联引用、试炼块同步、章节因果）
beehive audit-sync

# 5. 运行全套不变量与符文盘单测
pytest -v
```

## 常用写作与审计命令

- 全仓证据一键聚合（防误诊）：`beehive query dossier --topic <ID或关键词>`
- 生成新章骨架：`beehive chapter new --ch <N> [--pov CHR-LU-CHEN]`
- 获取防剧透上下文简报：`beehive query context-pack --ch <N> --pov CHR-LU-CHEN`
- 查询指定章节角色快照：`beehive query snapshot --ch <N> --char CHR-LU-CHEN`
- 伏笔进度雷达：`beehive query foreshadow --at-ch <N>`
- 符文盘拓扑求解：`beehive simulate-board --group A --side-len 3`
