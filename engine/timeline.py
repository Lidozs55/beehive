"""Event-sourcing timeline replay, phase alignment, and causal integrity checks."""

from __future__ import annotations

from dataclasses import dataclass, field

from engine.schema import EventEffect, WorldData, WorldEvent


NON_NEGATIVE_CURRENCIES = ("credit", "hive_coin", "energy_point")


@dataclass
class RuneInstanceState:
    rune_id: str
    instance_no: int = 1
    status: str = "active"
    integrity: float = 1.0
    notes: list[str] = field(default_factory=list)


@dataclass
class CharacterState:
    character_id: str
    name: str
    phase: int = 0
    status: str = "active"
    balances: dict[str, int] = field(
        default_factory=lambda: {
            "credit": 100,
            "hive_coin": 0,
            "energy_point": 0,
            "medical_debt": 0,
        }
    )
    inventory: dict[str, int] = field(default_factory=dict)
    skills: set[str] = field(default_factory=set)
    gear: dict[str, int] = field(default_factory=dict)
    runes: dict[str, list[RuneInstanceState]] = field(default_factory=dict)
    phase_mod8: int | None = None
    sim_card_cooldown: int = 0
    real_card_cooldown: int = 0

    def active_rune_instances(self, rune_id: str) -> list[RuneInstanceState]:
        return [r for r in self.runes.get(rune_id, []) if r.status != "destroyed"]

    def total_active_runes(self) -> int:
        return sum(1 for lst in self.runes.values() for r in lst if r.status != "destroyed")


@dataclass
class TimelineSnapshot:
    until_ch: int
    characters: dict[str, CharacterState]
    causal_errors: list[str] = field(default_factory=list)


def init_character_states(world: WorldData) -> dict[str, CharacterState]:
    states: dict[str, CharacterState] = {}
    for cid, c in world.characters.items():
        states[cid] = CharacterState(
            character_id=cid,
            name=c.name,
            phase=c.initial_phase,
            phase_mod8=c.initial_phase_mod8,
        )
    for nid, n in world.npcs.items():
        states[nid] = CharacterState(character_id=nid, name=n.name)
    return states


def _apply_effects(
    world: WorldData,
    ev: WorldEvent,
    effects: list[EventEffect],
    states: dict[str, CharacterState],
    errors: list[str],
    used_cards_in_event: dict[tuple[str, str], bool],
) -> None:
    for eff in effects:
        st = states[eff.character_id]
        if st.status == "dead":
            errors.append(
                f"Causal error at {ev.id} (ch {ev.chapter_start}-{ev.chapter_end}): dead character {eff.character_id} receives effect"
            )
            continue

        for cd in eff.currencies:
            st.balances[cd.currency] = st.balances.get(cd.currency, 0) + cd.amount
            if cd.currency in NON_NEGATIVE_CURRENCIES and st.balances[cd.currency] < 0:
                errors.append(
                    f"Ledger error at {ev.id}: {eff.character_id} {cd.currency} < 0 ({st.balances[cd.currency]})"
                )

        for iid in eff.add_items:
            st.inventory[iid] = st.inventory.get(iid, 0) + 1
        for iid in eff.remove_items:
            st.inventory[iid] = st.inventory.get(iid, 0) - 1
            if st.inventory[iid] < 0:
                errors.append(
                    f"Inventory error at {ev.id}: {eff.character_id} negative count for {iid}"
                )
            elif st.inventory[iid] == 0:
                del st.inventory[iid]

        for sid in eff.add_skills:
            st.skills.add(sid)

        for gid in eff.add_gear:
            st.gear[gid] = st.gear.get(gid, 0) + 1
        for gid in eff.remove_gear:
            st.gear[gid] = st.gear.get(gid, 0) - 1
            if st.gear[gid] < 0:
                errors.append(
                    f"Gear error at {ev.id}: {eff.character_id} negative count for {gid}"
                )
            elif st.gear[gid] == 0:
                del st.gear[gid]

        for rc in eff.rune_changes:
            r_def = world.runes[rc.rune_id]
            if rc.action == "acquire":
                existing = st.runes.setdefault(rc.rune_id, [])
                existing.append(
                    RuneInstanceState(
                        rune_id=rc.rune_id,
                        instance_no=len(existing) + 1,
                        integrity=rc.integrity_after if rc.integrity_after is not None else 1.0,
                        notes=[rc.notes] if rc.notes else [],
                    )
                )
            else:
                instances = st.runes.get(rc.rune_id, [])
                if not instances:
                    errors.append(
                        f"Rune state error at {ev.id}: {eff.character_id} cannot {rc.action} unacquired rune {rc.rune_id}"
                    )
                    continue
                active = [inst for inst in instances if inst.status != "destroyed"]
                if not active:
                    errors.append(
                        f"Rune state error at {ev.id}: {eff.character_id} cannot {rc.action} already destroyed rune {rc.rune_id}"
                    )
                    continue
                r_st = active[-1]
                if rc.action == "overclock" and r_st.integrity < r_def.integrity_floor_overclock:
                    errors.append(
                        f"Rune overclock error at {ev.id}: {rc.rune_id} integrity {r_st.integrity} < {r_def.integrity_floor_overclock}"
                    )
                if rc.integrity_after is not None:
                    r_st.integrity = rc.integrity_after
                if rc.action == "destroy":
                    r_st.status = "destroyed"
                    r_st.integrity = 0.0
                if rc.notes:
                    r_st.notes.append(rc.notes)

        if eff.set_phase is not None:
            st.phase = eff.set_phase
        if eff.set_status is not None:
            st.status = eff.set_status

        if eff.team_card_used == "sim":
            if st.sim_card_cooldown > 0:
                errors.append(
                    f"Cooldown error at {ev.id}: {eff.character_id} used sim team card while on cooldown ({st.sim_card_cooldown})"
                )
            st.sim_card_cooldown = 2
            used_cards_in_event[(ev.id, f"{eff.character_id}:sim")] = True
        elif eff.team_card_used == "real":
            if st.real_card_cooldown > 0:
                errors.append(
                    f"Cooldown error at {ev.id}: {eff.character_id} used real team card while on cooldown ({st.real_card_cooldown})"
                )
            st.real_card_cooldown = 2
            used_cards_in_event[(ev.id, f"{eff.character_id}:real")] = True

        if eff.phase_align_week is not None:
            if st.phase < 2:
                errors.append(
                    f"Phase align error at {ev.id}: {eff.character_id} is Phase {st.phase} (< 2)"
                )
            st.phase_mod8 = eff.phase_align_week % 8


def replay_until(
    world: WorldData,
    until_ch: int,
    *,
    include_settlement_at_until: bool = True,
) -> TimelineSnapshot:
    """Replay character state up to `until_ch` using atomic chronological ordering.

    Ordering per event:
      - (chapter_start, 0): participant alive check + entry_effects
      - (chapter_end, 1): settlement effects + cooldown tick for non-card windows + TTI cleanup check
    """
    states = init_character_states(world)
    errors: list[str] = []
    used_cards_in_event: dict[tuple[str, str], bool] = {}

    actions: list[tuple[int, int, int, WorldEvent]] = []
    for idx, ev in enumerate(world.events):
        if ev.chapter_start <= until_ch:
            actions.append((ev.chapter_start, 0, idx, ev))
        if ev.chapter_end < until_ch or (include_settlement_at_until and ev.chapter_end == until_ch):
            actions.append((ev.chapter_end, 1, idx, ev))

    actions.sort(key=lambda x: (x[0], x[1], x[2]))

    for _ch, phase_order, _idx, ev in actions:
        if phase_order == 0:
            for pid in ev.participants:
                if pid in states and states[pid].status == "dead":
                    errors.append(
                        f"Causal error at {ev.id} (ch {ev.chapter_start}): dead character {pid} participates"
                    )
            if ev.entry_effects:
                _apply_effects(world, ev, ev.entry_effects, states, errors, used_cards_in_event)
        else:
            if ev.effects:
                _apply_effects(world, ev, ev.effects, states, errors, used_cards_in_event)

            # Decrement team-card cooldown at settlement for participants who did NOT use that card in this window
            # (fixes off-by-one: using a card sets cooldown=2, blocking the next 2 full windows).
            if ev.event_type == "trial":
                for pid, st in states.items():
                    if st.status != "dead" and st.sim_card_cooldown > 0:
                        if not used_cards_in_event.get((ev.id, f"{pid}:sim"), False):
                            st.sim_card_cooldown -= 1
                # Ensure trial-scoped temporary items (TTI-*) do not leak past trial exit
                if ev.trial_id and ev.trial_id in world.trials:
                    trial_tti_ids = set(world.trials[ev.trial_id].temp_items)
                    for pid in ev.participants:
                        if pid in states:
                            leaked = [tid for tid in trial_tti_ids if states[pid].inventory.get(tid, 0) > 0]
                            for tid in leaked:
                                errors.append(
                                    f"TTI leak at {ev.id}: {pid} still holds trial temp item {tid} after {ev.trial_id} ended"
                                )
            elif ev.event_type == "mission":
                for pid, st in states.items():
                    if st.status != "dead" and st.real_card_cooldown > 0:
                        if not used_cards_in_event.get((ev.id, f"{pid}:real"), False):
                            st.real_card_cooldown -= 1

    return TimelineSnapshot(until_ch=until_ch, characters=states, causal_errors=errors)


def next_real_mission_week(current_week: int, phase_mod8: int) -> int:
    """Compute the next real-world mission week >= current_week under 8-citizen-week cycle."""
    rem = (phase_mod8 - (current_week % 8)) % 8
    return current_week + rem
