# Beehive（《蜂巢》）

《蜂巢》1,024 章长篇硬核规则流 / 科幻奇幻小说的单一事实源（SSOT）仓库与校验引擎。

## 资产域架构

| 顶层目录 | 资产性质 | 维护规则 |
| :--- | :--- | :--- |
| `data/world/` | **世界客观设定 SSOT**（物理/能源/经济常量 `constants.yaml`、地点、角色表、NPC 池 `npcs/`、全局实体 `entities/`） | 纯世界事实；`gear.yaml` 通过 `mirror_of` 引用 `items.yaml` |
| `data/narrative/` | **叙事与时间线账本**（分卷事件 `events/`、试炼元数据 `trials.yaml`、场内临时道具 `trial_temp_items.yaml`、伏笔链 `foreshadowing.yaml`） | `trials.yaml` 仅绑定 `event_id`，章号、周次与参与人物均由事件账本单向派生，实现真零双写 |
| `data/config/` | **元治理与工程配置**（项目配置 `project.yaml`、架构决策 `decisions.yaml`、禁用词表 `glossary.yaml`） | 与世界观事实物理分离，避免污染设定文件 |
| `story/` | **纯人工创作文本**（`lore/` 世界观散文、`characters/` 角色小传、`trials/` 试炼剧本、`outlines/` 全书与分卷大纲、`chapters/` 正文） | 人写给人读，不含机器注入宏；大纲与试炼解耦，由引擎在 `dist/reader/` 合成阅读版 |
| `docs/` | **元写作手册与待办清单**（`WRITING_GUIDE.md`、`BACKLOG.md`） | 与作品本体域分离 |
| `dist/` *(gitignored)* | **全自动编译只读视图**（L0 导航与基线卡、L1 领域总览与动态大纲目录、L2 实体目录、`reader/` 合成阅读大纲） | 由 `beehive build` 本地按需生成，不入 Git 版本控制 |
| `engine/` & `tests/` | **模块化校验、时间线重放、防漂移 Lint、证据聚合与编译引擎**（含 `engine/templates/` 编译文案模板） | 路径统一由 `engine/paths.py` 管理；内置卷章数漂移门禁 |
| `tools/rune_board_sim/` | **独立六边形符文盘物理拓扑仿真器与单测** | 与核心写作引擎完全解耦，按需运行 `pytest -m sim -v` |

## 快速开始

```bash
pip install -e ".[dev]"

# 1. 一键全量校验（schema、外键、宏观稳态、卷章数一致性、时间线因果、章节、防漂移与严格 ID Lint）
beehive check --strict-ids

# 2. 按需构建 dist/ 只读视图与 dist/reader/ 合成大纲（零源码回写）
beehive build

# 3. 运行核心不变量单测（日常毫秒级）
pytest -v

# 4. 按需运行符文盘物理拓扑模拟单测
pytest -m sim -v
```

## 常用写作与审计命令

- 查看全书节奏覆盖与章节分布：`beehive query pacing`
- 全仓证据一键聚合（防误诊）：`beehive query dossier --topic RN-011`
- 生成新章骨架：`beehive chapter new --ch 2 --pov CHR-LU-CHEN`
- 获取防剧透上下文简报：`beehive query context-pack --ch 1 --pov CHR-LU-CHEN`
- 查询指定章节角色快照：`beehive query snapshot --ch 1 --char CHR-LU-CHEN`
- 伏笔进度雷达：`beehive query foreshadow --at-ch 100`
- 符文盘拓扑求解：`beehive sim board --group A --side-len 3`
