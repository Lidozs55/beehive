"""Pure in-memory multi-source aggregation, entity tracing, and Spoiler-Free Context Pack generator."""

from __future__ import annotations

from typing import Any

from engine.schema import WorldData
from engine.timeline import replay_until


def trace_entity(world: WorldData, entity_id: str) -> dict[str, Any]:
    """Trace every event, holder, build, and foreshadowing reference for an entity ID."""
    meta: Any = (
        world.items.get(entity_id)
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
        for eff in ev.effects:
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
        b.id for b in world.builds.values() if entity_id in b.core_entities
    ]
    return {
        "entity_id": entity_id,
        "name": getattr(meta, "name", entity_id),
        "diegetic_alias": getattr(meta, "diegetic_alias", getattr(meta, "diegetic_hint", "")),
        "used_in_builds": used_in_builds,
        "appearances": appearances,
    }


def character_dossier(world: WorldData, char_id: str) -> dict[str, Any]:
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

    latest_ch = max((ev.chapter_end for ev in world.events), default=0)
    snap = replay_until(world, latest_ch)
    st = snap.characters[char_id]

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
                rid: {"status": rs.status, "integrity": rs.integrity}
                for rid, rs in st.runes.items()
            },
        },
    }


def foreshadow_radar(world: WorldData, at_ch: int) -> list[dict[str, Any]]:
    """Return SLA warnings for foreshadowing threads at chapter `at_ch`."""
    alerts: list[dict[str, Any]] = []
    for f in world.foreshadowing.values():
        if f.planted_ch > at_ch or f.status in ("resolved", "intentionally_open"):
            continue
        last_touch = f.last_reinforced_ch or f.planted_ch
        gap = at_ch - last_touch
        if f.target_payoff_ch is not None and 0 <= (f.target_payoff_ch - at_ch) <= 15:
            alerts.append(
                {
                    "id": f.id,
                    "title": f.title,
                    "level": "DUE_SOON",
                    "detail": f"目标回收章 {f.target_payoff_ch}（距当前仅 {f.target_payoff_ch - at_ch} 章）",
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


def build_context_pack(world: WorldData, chapter: int) -> str:
    """Build a Spoiler-Free Chapter Writing Brief (2,500-4,000 token target) for Stage 4 drafting."""
    active_events = [
        ev for ev in world.events if ev.chapter_start <= chapter <= ev.chapter_end
    ]
    pre_snap = replay_until(world, max(0, chapter - 1))

    lines: list[str] = [
        f"# 第 {chapter} 章写作简报（Spoiler-Free Context Pack）",
        "",
        "> **防剧透时间锁已启用**：所有 `truth_revealed_ch > 当前章` 的上帝视角真相均已物理剥离，仅呈现角色当前认知。",
        "",
    ]

    if not active_events:
        lines.append("- 当前章暂未在 `data/events/` 中挂载具体事件，以下提供全书活跃主线与基线状态。")
        active_chars = list(world.characters.keys())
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
            if ev.summary:
                lines.append(f"  - 摘要：{ev.summary}")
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
            f"{world.items[k].diegetic_alias if k in world.items else world.trial_temp_items[k].name}×{v}"
            for k, v in st.inventory.items()
            if k in world.items or k in world.trial_temp_items
        ) or "无"
        sk_str = ", ".join(
            world.skills[s].diegetic_hint for s in sorted(st.skills) if s in world.skills
        ) or "无"
        lines.append(
            f"- **{st.name} (`{cid}`)**｜阶段 `Phase {st.phase}`｜状态 `{st.status}`｜"
            f"信用 `{st.balances['credit']}` / 蜂巢币 `{st.balances['hive_coin']}` / 能量点 `{st.balances['energy_point']}`"
        )
        lines.append(f"  - 背包（正文俗名）：{inv_str}")
        lines.append(f"  - 技能（动作化表达，禁止对话直呼全称）：{sk_str}")
        if cid in world.characters and world.characters[cid].forbidden_speech_patterns:
            lines.append(
                f"  - 角色禁语：{', '.join(world.characters[cid].forbidden_speech_patterns)}"
            )

    lines.extend(["", "## 三、当前有效伏笔与角色认知（严禁越界剧透）"])
    shown_any = False
    for f in world.foreshadowing.values():
        if f.planted_ch > chapter:
            continue
        shown_any = True
        if f.truth_revealed_ch is not None and f.truth_revealed_ch <= chapter:
            lines.append(f"- **`{f.id}` {f.title}**（已揭晓真相）：{f.truth_author_only}")
        else:
            beliefs = [
                cb for cb in f.character_beliefs if cb.from_ch <= chapter <= cb.to_ch
            ]
            belief_text = (
                "；".join(f"{cb.character_id} 认为：{cb.belief}" for cb in beliefs)
                if beliefs
                else "角色尚未形成明确假说（底层真相已锁定屏蔽）"
            )
            lines.append(f"- **`{f.id}` {f.title}**（`{f.evidence_tier}`｜未揭晓）：{belief_text}")
    if not shown_any:
        lines.append("- 本章暂无已埋设伏笔。")

    lines.extend(["", "## 四、本章强制遵守的核心 ADR 红线"])
    for adr in world.decisions.values():
        if adr.status == "locked":
            lines.append(f"- **`{adr.id}` {adr.title}**：{adr.rationale.strip()}")

    return "\n".join(lines) + "\n"
