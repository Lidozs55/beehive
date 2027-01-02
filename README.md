# 《蜂巢》（Beehive）

硬科幻 × 无限流长篇小说（规划 **1,024 章**，三卷 **240 / 514 / 270 章** 与三阶段一一对齐）的创作仓库与轻量单源正典引擎。

总纲首轮决议和未决项见 [总纲审查记录](docs/OUTLINE_REVIEW.md)。世界观调整见 [决议与跨文档待办](docs/WORLD_REVIEW.md)。[人口与生产](bible/worldbuilding/population.md) 可用 `python -m tools.engine.population` 复算。

## 五域目录结构

- **`chapters/`**：纯正文手稿区（`ch_0001.md` ...）
- **`bible/`**：大纲、世界观、人物卡与试炼详设（`outlines/`、`worldbuilding/`、`characters/`、`trials/`）
  - `outlines/`：全书总纲（`master.md`）与按卷分组的大纲及细纲（`vol1/`、`vol2/`、`vol3/`）
  - `worldbuilding/`：按正交维度拆分的世界观文档（`history_and_clocks.md`、`real_world_and_hive.md`、`sim-world-society.md`、`ape_civilization.md`、`panel_and_forum.md`、`power_and_rune_rules.md`、`population.md`）
  - `characters/`：人物小传
  - `trials/`：按卷分组的试炼详设（`vol1/`、`vol2/`）
- **`canon/`**：唯一结构化正典层（纯 YAML，严禁在其他文档手抄重复总表）
  - `constants.yaml`：硬物理常数、能源与经济模型、三阶段匹配与符文运行规则
  - `project.yaml`：项目默认值与编译器输出模板
  - `decisions.yaml`：已锁定世界观与架构决策（ADR）
  - `glossary.yaml`：术语与已废除旧设定机械拦截红线表
  - `characters.yaml`、`locations.yaml`、`npcs/`、`entities/`（含 `artifacts.yaml`、`runes.yaml`、`gear.yaml`、`items/` 等）、`narrative/`
- **`docs/`**：流程、写作技法、作者设计笔记与待办清单（`WRITING_CRAFT.md`、`WORKFLOW.md`、`DESIGN_NOTES.md`、`BACKLOG.md`）
- **`tools/`**：全部 Python 工程代码统一收口
  - `tools/engine/`：校验器、时间线推演、反漂移扫描、机械编译器与单元测试
  - `tools/rune_board_sim/`：六边形蜂巢符文板物理与拓扑模拟器
- **`dist/`**（已 `.gitignore`）：由 `beehive build` 从 `canon/` 机械编译生成的只读总览与通读大纲

## 常用命令

```bash
uv sync --extra dev  # 或 pip install -e ".[dev]"

# 全量校验（数据结构、因果时间线、章节审计、旧设定与反漂移拦截）
beehive check --strict-ids --strict-drift --show-warnings

# 从 canon/ 机械编译 dist/ 全部只读视图与通读大纲
beehive build

# 写作辅助查询
beehive query snapshot --ch 30 --char CHR-LU-CHEN
beehive query context-pack --ch 1 --pov CHR-LU-CHEN
beehive query pacing
beehive query trace --id RN-001
beehive query char --id CHR-LU-CHEN
beehive query foreshadow --at-ch 30
beehive query dossier --topic 蜂后

# 生成新章极简模板
beehive chapter new --ch 2

# 运行核心引擎测试
pytest -v

# 独立运行符文板物理模拟器测试
pytest tools/rune_board_sim/test_rune_board.py -v
```
