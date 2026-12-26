"""Engine-level project defaults and compiler display templates (separated from pure worldview constants)."""

from __future__ import annotations

from typing import Any

PROJECT_CONFIG: dict[str, Any] = {'protagonist_id': 'CHR-LU-CHEN', 'default_locations_by_volume': {1: 'LOC-SIM-TAIHU'}}

COMPILED_NOTES: dict[str, Any] = {'baseline_physics': ['**蜂巢双周均值耗能 / 供能**：`{total_consumption_gw} GW` 均值耗能 vs `{crystal_supply_gw} GW`（晶体可调峰）+ `{aux_supply_gw} GW`（辅机）= `{total_supply_gw} GW`（地下相变蓄热缓冲池削平运行/冻结周热羽流脉冲，地表维持恒定 `{total_consumption_gw} GW` 红外隐蔽排热）', '**时间流速**：模拟世界 `1` 公民年 = 真实世界 `2` 真实年（`1:2`）；Phase 2 为 `4` 公民周模拟 ↔ `4` 公民周真实（每 `8` 公民周 1 次真实外勤，组队合勤实行**周期向前对齐**）', '**真实界重力**：遗落之星地表重力 `{lost_star_gravity_g} g`', '**并发试炼实例**：单周并发 `{concurrent_instances_range}` 个独立实例，共用有限模糊压力词库并附带 A/B 规则微变体'], 'ledger_isolation': ['**信用点**（模拟公民账户） ⊥ **蜂巢币**（模拟端试炼账户） ⊥ **能量点**（真实端晶体入库账户，`1 kg = {ep_per_kg_standard_crystal}` 点）。', '**彻底取消能量点→蜂巢币单向兑换**：零汇率、零跨界输血，模拟端与真实端完全独立闭环。'], 'sim_tier_descriptions': {'R0': '基础工具与入门动作模板', 'R1': '常规主力战术件与过渡模板', 'R2': 'Build 核心引擎与配套拼图', 'R3': '破局底牌（仅 P2 高危 S 级极低概率刷新，防泛滥；严禁混入剧情核心件）'}, 'rune_lifecycle_notes': ['**全新制式板（100%）**：蜂后深层洁净工坊常规量产初/中等板；高等（3 进 0 出）受独立 `M3` 三心母晶良率与能耗硬约束维持稀缺战略定位。', '**官方翻新板（{refurb_pct}）**：蜂后深层洁净工坊对战损裂板、超频残板与回收旧板执行放电泄荷与晶格退火修复，带基础质保（符文无认主设定，无需洗痕）。', '**黑市裸板（{black_pct}）+ 私人修复改刻（{repair_pct}）= 落地 `{landed_lo}%–{landed_hi}%`**：处理无登记战损/遗物黑板与非标改机。', '**双界连招边界**：Phase 2 接入符文盘后，**模拟世界内可使用 `IT-* + RN-*` 跨模连招**；进入**真实世界后模拟道具 `IT-*` 失效**，仅能使用 `TG-*` 实体装具与 `RN-*` 实体符文协同。']}
