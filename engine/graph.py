"""Pure in-memory multi-source aggregation, entity tracing, and Spoiler-Free Context Pack generator."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from engine.schema import WorldData, load_frontmatter_md
from engine.timeline import TimelineSnapshot, replay_until


def trace_entity(world: WorldData, entity_id: str) -> dict[str, Any]:
    """Trace every event, holder, build, and foreshadowing reference for an entity ID."""
    meta: Any = (
        world.items.get(entity_id)
        or world.story_artifacts.get(entity_id)
        or world.skills.get(entity_id)
        or world.runes.get(entity_id)
        or world.trial_temp_items.get(entity_id)
        or world.gear.get(entity_id)
        or world.species.get(entity_id)
        or world.builds.get(entity_id)
    )
    if meta is None:
        raise KeyError(f"Unknown entity ID: {entity_id}")

    appearances: list[dict[str, Any]] = []
    for ev in world.events:
        matched_actions: list[str] = []
        for eff in ev.entry_effects + ev.effects:
            if entity_id in eff.add_items or entity_id in eff.add_gear:
                matched_actions.append(f"{eff.character_id}:acquire")
            if entity_id in eff.remove_items or entity_id in eff.remove_gear:
                matched_actions.append(f"{eff.character_id}:consume/remove")
            if entity_id in eff.add_skills:
                matched_actions.append(f"{eff.character_id}:learn")
            for rc in eff.rune_changes:
                if rc.rune_id == entity_id:
                    matched_actions.append(f"{eff.character_id}:rune:{rc.action}")
        if matched_actions:
            appearances.append(
                {
                    "event_id": ev.id,
                    "title": ev.title,
                    "chapters": f"{ev.chapter_start}-{ev.chapter_end}",
                    "week": ev.week,
                    "actions": matched_actions,
                }
            )

    used_in_builds = [
        b.id
        for b in world.builds.values()
        if entity_id in b.core_entities or entity_id in b.sim_loadout or entity_id in b.real_loadout
    ]
    return {
        "entity_id": entity_id,
        "name": getattr(meta, "name", entity_id),
        "diegetic_alias": getattr(meta, "diegetic_alias", getattr(meta, "diegetic_hint", "")),
        "used_in_builds": used_in_builds,
        "appearances": appearances,
    }


def character_dossier(
    world: WorldData,
    char_id: str,
    *,
    latest_snap: TimelineSnapshot | None = None,
) -> dict[str, Any]:
    """Aggregate all trials, events, co-participants, and latest projected state for a character."""
    if char_id not in world.all_character_ids():
        raise KeyError(f"Unknown character ID: {char_id}")

    events_joined = []
    co_participants: dict[str, int] = {}
    for ev in world.events:
        if char_id in ev.participants:
            events_joined.append(
                {
                    "event_id": ev.id,
                    "title": ev.title,
                    "week": ev.week,
                    "chapters": f"{ev.chapter_start}-{ev.chapter_end}",
                    "type": ev.event_type,
                }
            )
            for other in ev.participants:
                if other != char_id:
                    co_participants[other] = co_participants.get(other, 0) + 1

    if latest_snap is None:
        latest_ch = max((ev.chapter_end for ev in world.events), default=0)
        latest_snap = replay_until(world, latest_ch)
    else:
        latest_ch = latest_snap.until_ch
    st = latest_snap.characters[char_id]

    return {
        "character_id": char_id,
        "name": st.name,
        "events_joined": events_joined,
        "co_participants": dict(sorted(co_participants.items(), key=lambda kv: -kv[1])),
        "latest_state": {
            "chapter": latest_ch,
            "phase": st.phase,
            "status": st.status,
            "balances": st.balances,
            "inventory": st.inventory,
            "skills": sorted(st.skills),
            "gear": st.gear,
            "runes": {
                rid: [
                    {"instance": rs.instance_no, "status": rs.status, "integrity": rs.integrity}
                    for rs in rlist
                ]
                for rid, rlist in st.runes.items()
            },
        },
    }


def foreshadow_radar(world: WorldData, at_ch: int) -> list[dict[str, Any]]:
    """Return SLA warnings (OVERDUE / DUE_SOON / STALE) for foreshadowing threads at chapter `at_ch`."""
    alerts: list[dict[str, Any]] = []
    ev_map = world.events_by_id()
    for f in world.foreshadowing.values():
        planted_ch = f.resolve_planted_ch(ev_map)
        resolved_ch = f.resolve_resolved_ch(ev_map)
        payoff_ch = f.resolve_payoff_ch(ev_map)
        if planted_ch > at_ch or f.status == "intentionally_open":
            continue
        if resolved_ch is not None and resolved_ch <= at_ch:
            continue
        if resolved_ch is None and f.status == "resolved":
            continue
        last_touch = f.last_touch_at(at_ch, ev_map)
        gap = at_ch - last_touch
        if payoff_ch is not None and at_ch > payoff_ch:
            alerts.append(
                {
                    "id": f.id,
                    "title": f.title,
                    "level": "OVERDUE",
                    "detail": f"已超过目标回收章 {payoff_ch}（逾期 {at_ch - payoff_ch} 章），需回收或更新目标章",
                }
            )
        elif payoff_ch is not None and 0 <= (payoff_ch - at_ch) <= 15:
            alerts.append(
                {
                    "id": f.id,
                    "title": f.title,
                    "level": "DUE_SOON",
                    "detail": f"目标回收章 {payoff_ch}（距当前仅 {payoff_ch - at_ch} 章）",
                }
            )
        elif gap >= 120:
            alerts.append(
                {
                    "id": f.id,
                    "title": f.title,
                    "level": "STALE",
                    "detail": f"距上次强化（第 {last_touch} 章）已过 {gap} 章，建议补一次轻触提醒",
                }
            )
    return alerts




def foreshadow_sweep(world: WorldData, checkpoints: list[int] | None = None) -> dict[str, Any]:
    """Run non-blocking SLA sweep across key chapters to surface OVERDUE / DUE_SOON / STALE threads."""
    max_ch = max((ev.chapter_end for ev in world.events), default=1024)
    if checkpoints is None:
        vol_cfg = world.constants.get("timeline", {}).get("volume_chapters", {})
        v1 = int(vol_cfg.get("vol1", 250))
        v2 = v1 + int(vol_cfg.get("vol2", 454))
        checkpoints = sorted({100, 200, v1, 400, 550, v2, 845, max_ch})
    by_checkpoint: dict[str, list[dict[str, Any]]] = {}
    unique_stale: set[str] = set()
    unique_overdue: set[str] = set()
    for ch in checkpoints:
        alerts = foreshadow_radar(world, ch)
        by_checkpoint[f"ch_{ch}"] = alerts
        for a in alerts:
            if a["level"] == "STALE":
                unique_stale.add(a["id"])
            elif a["level"] == "OVERDUE":
                unique_overdue.add(a["id"])
    return {
        "checkpoints": checkpoints,
        "unique_overdue_ids": sorted(unique_overdue),
        "unique_stale_ids": sorted(unique_stale),
        "by_checkpoint": by_checkpoint,
    }


def _load_prev_chapter_handoff(root: Path | None, chapter: int) -> dict[str, Any] | None:
    if root is None or chapter <= 1:
        return None
    prev = chapter - 1
    candidates = [
        root / "chapters" / f"ch_{prev:04d}.md",
        root / "chapters" / f"ch_{prev:03d}.md",
    ]
    for path in candidates:
        if path.exists():
            try:
                meta, body = load_frontmatter_md(path)
                if meta.get("status") == "template":
                    return None
                # Strip HTML comments to extract actual prose tail (~400 chars)
                import re as _re
                prose = _re.sub(r"<!--.*?-->", "", body, flags=_re.DOTALL).strip()
                if prose:
                    meta = dict(meta)
                    meta["_tail_prose"] = prose[-400:]
                return meta
            except ValueError:
                return None
    return None


def build_context_pack(
    world: WorldData,
    chapter: int,
    *,
    root: Path | None = None,
    pov: str | None = None,
) -> str:
    """Build a Spoiler-Free Chapter Writing Brief for Stage 4 drafting.

    Design rules:
    - ADR records are NEVER injected into writing context (author-only archive).
    - Ongoing event outcome summaries (`ev.summary`) are withheld until `chapter > ev.chapter_end`;
      only spoiler-safe `ev.brief_start` is shown during an active event.
    - When `pov` is specified, character beliefs are filtered strictly to that POV character.
    """
    active_events = [
        ev for ev in world.events if ev.chapter_start <= chapter <= ev.chapter_end
    ]
    pre_snap = replay_until(world, chapter, include_settlement_at_until=False)

    pov_label = f" · POV `{pov}`" if pov else ""
    lines: list[str] = [
        f"# 第 {chapter} 章写作简报（Spoiler-Free Context Pack{pov_label}）",
        "",
        "> **防剧透时间锁已启用**：所有 `truth_revealed_ch > 当前章` 的底层真相、进行中事件的结局摘要及设计决策日志（ADR）均已物理剥离，仅呈现当前章角色可见信息边界。",
        "",
    ]

    prev_meta = _load_prev_chapter_handoff(root, chapter)
    if prev_meta:
        lines.append("## 零、上一章衔接（自动读取正文头）")
        if prev_meta.get("title"):
            lines.append(f"- 上一章：第 {chapter - 1} 章《{prev_meta['title']}》")
        if prev_meta.get("summary"):
            lines.append(f"- 上章摘要：{prev_meta['summary']}")
        if prev_meta.get("pov"):
            lines.append(f"- 上章视角 / 地点：{prev_meta['pov']} @ {prev_meta.get('location', '未知')}")
        if prev_meta.get("foreshadowing_touched"):
            lines.append(f"- 上章触及伏笔：{', '.join(prev_meta['foreshadowing_touched'])}")
        if prev_meta.get("cliffhanger"):
            lines.append(f"- 章末钩子：{prev_meta['cliffhanger']}")
        if prev_meta.get("_tail_prose"):
            lines.append("- 上章正文尾段摘录：")
            lines.append(f"  > {prev_meta['_tail_prose'].replace(chr(10), ' ')}")
        lines.append("")

    if not active_events:
        lines.append("- 当前章暂未在 `data/events/` 中挂载具体事件，以下提供全书活跃主线与基线状态。")
        active_chars = [pov] if pov and pov in pre_snap.characters else list(world.characters.keys())
    else:
        lines.append("## 一、本章时空与事件挂载")
        active_chars_set: set[str] = set()
        for ev in active_events:
            loc_name = (
                world.locations[ev.location_id].name
                if ev.location_id and ev.location_id in world.locations
                else "未指定"
            )
            lines.append(
                f"- **事件 `{ev.id}`｜{ev.title}**（`{ev.week}` · 域：`{ev.realm}` · 地点：{loc_name} · 章区间 `{ev.chapter_start}–{ev.chapter_end}`）"
            )
            if ev.location_id and ev.location_id in world.locations:
                loc_obj = world.locations[ev.location_id]
                loc_bits = [f"重力 `{loc_obj.gravity_g}g`"]
                if loc_obj.paper_policy:
                    loc_bits.append(f"纸笔/记录规则：{loc_obj.paper_policy}")
                if loc_obj.transit_notes:
                    loc_bits.append(f"通行约束：{loc_obj.transit_notes}")
                lines.append(f"  - 场景物理与社会硬约束：{'；'.join(loc_bits)}")
            if ev.brief_start:
                lines.append(f"  - 开场前导：{ev.brief_start}")
            active_chars_set.update(ev.participants)
            if ev.trial_id and ev.trial_id in world.trials:
                t = world.trials[ev.trial_id]
                lines.append(
                    f"  - 关联试炼：**{t.name}**（{t.team_structure}，{t.rounds_or_duration}）"
                )
                if t.temp_items:
                    t_names = [
                        f"【{world.trial_temp_items[tid].name}】"
                        for tid in t.temp_items
                        if tid in world.trial_temp_items
                    ]
                    lines.append(f"  - 场内限定临时件：{', '.join(t_names)}")
        active_chars = sorted(active_chars_set)

    lines.extend(["", "## 二、出场角色战前状态（截至上一章结束）"])
    for cid in active_chars:
        st = pre_snap.characters.get(cid)
        if not st:
            continue
        inv_str = ", ".join(
            f"{world.items[k].diegetic_alias if k in world.items else (world.trial_temp_items[k].name if k in world.trial_temp_items else world.story_artifacts[k].diegetic_alias)}×{v}"
            for k, v in st.inventory.items()
            if k in world.items or k in world.trial_temp_items or k in world.story_artifacts
        ) or "无"
        sk_str = ", ".join(
            world.skills[s].diegetic_hint for s in sorted(st.skills) if s in world.skills
        ) or "无"
        gear_str = ", ".join(
            f"{world.gear[g].diegetic_alias}×{v}"
            for g, v in st.gear.items()
            if g in world.gear
        )
        rune_parts = []
        for rid, rlist in st.runes.items():
            alias = world.runes[rid].diegetic_alias if rid in world.runes else rid
            active_list = [rs for rs in rlist if rs.status != "destroyed"]
            if len(active_list) == 1:
                rs = active_list[0]
                rune_parts.append(f"{alias}({rs.status}, 完整度 {int(round(rs.integrity * 100))}%)")
            elif len(active_list) > 1:
                avg_int = int(round(sum(rs.integrity for rs in active_list) / len(active_list) * 100))
                rune_parts.append(f"{alias}×{len(active_list)}(均值完整度 {avg_int}%)")
        rune_str = ", ".join(rune_parts)

        meta_bits = [
            f"阶段 `Phase {st.phase}`",
            f"状态 `{st.status}`",
            f"信用 `{st.balances['credit']}` / 蜂巢币 `{st.balances['hive_coin']}` / 能量点 `{st.balances['energy_point']}`",
        ]
        if st.balances.get("medical_debt", 0):
            meta_bits.append(f"医疗债 `{st.balances['medical_debt']}`")
        if st.phase_mod8 is not None and st.phase >= 2:
            meta_bits.append(f"真实外勤相位 `mod8={st.phase_mod8}`")
        if st.sim_card_cooldown > 0 or st.real_card_cooldown > 0:
            meta_bits.append(
                f"组队卡冷却 `sim:{st.sim_card_cooldown} / real:{st.real_card_cooldown}`"
            )

        lines.append(f"- **{st.name} (`{cid}`)**｜" + "｜".join(meta_bits))
        lines.append(f"  - 模拟背包（正文俗名）：{inv_str}")
        lines.append(f"  - 技能（动作化表达，禁止对话直呼全称）：{sk_str}")
        if gear_str:
            lines.append(f"  - 真实界装具：{gear_str}")
        if rune_str:
            lines.append(f"  - 实体符文：{rune_str}")
        if cid in world.characters and world.characters[cid].forbidden_speech_patterns:
            lines.append(
                f"  - 角色禁语：{', '.join(world.characters[cid].forbidden_speech_patterns)}"
            )

    lines.extend(["", "## 三、当前有效伏笔与角色认知（严禁越界剧透）"])
    shown_any = False
    ev_map = world.events_by_id()
    allowed_belief_chars = {pov} if pov else set(active_chars)
    for f in world.foreshadowing.values():
        if f.resolve_planted_ch(ev_map) > chapter:
            continue
        resolved_ch = f.resolve_resolved_ch(ev_map)
        if f.status == "resolved" and resolved_ch is not None and resolved_ch < chapter - 10:
            continue
        shown_any = True
        truth_ch = f.resolve_truth_revealed_ch(ev_map)
        if truth_ch is not None and truth_ch <= chapter:
            lines.append(f"- **`{f.id}` {f.title}**（已揭晓真相）：{f.truth_author_only}")
        else:
            beliefs = [
                cb
                for cb in f.character_beliefs
                if cb.from_ch <= chapter <= cb.to_ch
                and (not allowed_belief_chars or cb.character_id in allowed_belief_chars)
            ]
            belief_text = (
                "；".join(f"{cb.character_id} 认为：{cb.belief}" for cb in beliefs)
                if beliefs
                else "当前视角角色尚未形成明确假说（底层真相已锁定屏蔽）"
            )
            lines.append(f"- **`{f.id}` {f.title}**（`{f.evidence_tier}`｜未揭晓）：{belief_text}")
    if not shown_any:
        lines.append("- 本章暂无已埋设伏笔。")

    radar_alerts = foreshadow_radar(world, chapter)
    if radar_alerts:
        lines.extend(["", "## 四、伏笔节奏提醒（不涉未揭晓真相）"])
        for a in radar_alerts:
            lines.append(f"- **[{a['level']}] `{a['id']}` {a['title']}**：{a['detail']}")

    return "\n".join(lines) + "\n"
