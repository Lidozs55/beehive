"""Event-sourcing timeline replay, phase alignment, and causal integrity checks."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from engine.schema import EventEffect, WorldData, WorldEvent


NON_NEGATIVE_CURRENCIES = ("credit", "hive_coin", "energy_point", "medical_debt")

REALM_FORBIDDEN_CURRENCIES: dict[str, set[str]] = {
    "sim": {"energy_point", "medical_debt"},
    "trial": {"energy_point", "medical_debt"},
    "real": {"credit", "hive_coin"},
}

TIER_TO_WEAR_KEY: dict[str, str] = {
    "初等": "tier1_basic",
    "中等": "tier2_medium",
    "高等": "tier3_high",
}

REAL_ONLY_RUNE_ACTIONS = frozenset({"acquire", "repair", "modify", "destroy"})


@dataclass
class RuneInstanceState:
    rune_id: str
    instance_no: int = 1
    status: str = "active"  # active | shutdown | destroyed
    integrity: float = 1.0
    refurb_count: int = 0
    efficiency: float = 1.0
    source_channel: str = "official"  # official | black
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance": self.instance_no,
            "status": self.status,
            "integrity": self.integrity,
            "refurb_count": self.refurb_count,
            "efficiency": self.efficiency,
        }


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
        return [r for r in self.runes.get(rune_id, []) if r.status == "active"]

    def operational_rune_instances(self, rune_id: str) -> list[RuneInstanceState]:
        return [r for r in self.runes.get(rune_id, []) if r.status != "destroyed"]

    def total_active_runes(self) -> int:
        return sum(1 for lst in self.runes.values() for r in lst if r.status != "destroyed")

    def held_entity_ids(self) -> set[str]:
        """Return all currently usable entity IDs (items/artifacts/TTIs, gear, active runes)."""
        held = {k for k, v in self.inventory.items() if v > 0}
        held.update(k for k, v in self.gear.items() if v > 0)
        held.update(rid for rid in self.runes if self.active_rune_instances(rid))
        return held

    def to_dict(self, *, chapter: int | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if chapter is not None:
            payload["chapter"] = chapter
        payload.update(
            {
                "character_id": self.character_id,
                "name": self.name,
                "phase": self.phase,
                "status": self.status,
                "balances": dict(self.balances),
                "inventory": dict(self.inventory),
                "skills": sorted(self.skills),
                "gear": dict(self.gear),
                "runes": {
                    rid: [inst.to_dict() for inst in rlist]
                    for rid, rlist in self.runes.items()
                },
                "phase_mod8": self.phase_mod8,
                "sim_card_cooldown": self.sim_card_cooldown,
                "real_card_cooldown": self.real_card_cooldown,
            }
        )
        return payload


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


def _wear_rules(world: WorldData) -> dict[str, Any]:
    return world.constants.get("runes", {}).get("damage_and_refurb_rules", {})


def _is_real_compatible_item(world: WorldData, iid: str) -> bool:
    art = world.story_artifacts.get(iid)
    return art is not None and art.realm in ("real", "dual")


def _apply_effects(
    world: WorldData,
    ev: WorldEvent,
    effects: list[EventEffect],
    states: dict[str, CharacterState],
    errors: list[str],
    used_cards_in_event: dict[tuple[str, str], bool],
) -> None:
    forbidden_currencies = REALM_FORBIDDEN_CURRENCIES.get(ev.realm, set())
    wear_rules = _wear_rules(world)
    shutdown_floors = wear_rules.get("shutdown_integrity_floor", {})
    max_refurbs = wear_rules.get("max_refurb_cycles", {})
    eff_drops = wear_rules.get("permanent_efficiency_drop_per_refurb", {})

    for eff in effects:
        st = states[eff.character_id]
        if st.status == "dead":
            errors.append(
                f"Causal error at {ev.id} (ch {ev.chapter_start}-{ev.chapter_end}): dead character {eff.character_id} receives effect"
            )
            continue

        for cd in eff.currencies:
            if cd.currency in forbidden_currencies:
                errors.append(
                    f"Ledger isolation error at {ev.id} (realm={ev.realm}): {eff.character_id} mutated forbidden currency `{cd.currency}` ({cd.amount})"
                )
            st.balances[cd.currency] = st.balances.get(cd.currency, 0) + cd.amount
            if cd.currency in NON_NEGATIVE_CURRENCIES and st.balances[cd.currency] < 0:
                errors.append(
                    f"Ledger error at {ev.id}: {eff.character_id} {cd.currency} < 0 ({st.balances[cd.currency]})"
                )

        for iid in eff.add_items:
            if ev.realm == "real" and not _is_real_compatible_item(world, iid):
                errors.append(
                    f"Realm isolation error at {ev.id} (realm=real): {eff.character_id} cannot acquire sim-only item {iid}"
                )
            st.inventory[iid] = st.inventory.get(iid, 0) + 1
        for iid in eff.remove_items:
            if ev.realm == "real" and not _is_real_compatible_item(world, iid):
                errors.append(
                    f"Realm isolation error at {ev.id} (realm=real): {eff.character_id} cannot consume sim-only item {iid}"
                )
            st.inventory[iid] = st.inventory.get(iid, 0) - 1
            if st.inventory[iid] < 0:
                errors.append(
                    f"Inventory error at {ev.id}: {eff.character_id} negative count for {iid}"
                )
            elif st.inventory[iid] == 0:
                del st.inventory[iid]

        for sid in eff.add_skills:
            if ev.realm == "real":
                errors.append(
                    f"Realm isolation error at {ev.id} (realm=real): {eff.character_id} cannot learn sim skill {sid}"
                )
            st.skills.add(sid)

        for gid in eff.add_gear:
            if ev.realm in ("sim", "trial"):
                errors.append(
                    f"Realm isolation error at {ev.id} (realm={ev.realm}): {eff.character_id} cannot acquire real gear {gid}"
                )
            st.gear[gid] = st.gear.get(gid, 0) + 1
        for gid in eff.remove_gear:
            if ev.realm in ("sim", "trial"):
                errors.append(
                    f"Realm isolation error at {ev.id} (realm={ev.realm}): {eff.character_id} cannot consume real gear {gid}"
                )
            st.gear[gid] = st.gear.get(gid, 0) - 1
            if st.gear[gid] < 0:
                errors.append(
                    f"Gear error at {ev.id}: {eff.character_id} negative count for {gid}"
                )
            elif st.gear[gid] == 0:
                del st.gear[gid]

        for rc in eff.rune_changes:
            if ev.realm in ("sim", "trial") and (
                rc.action in REAL_ONLY_RUNE_ACTIONS
                or (rc.action == "overclock" and rc.integrity_after is not None)
            ):
                errors.append(
                    f"Realm isolation error at {ev.id} (realm={ev.realm}): {eff.character_id} cannot {rc.action} physical rune {rc.rune_id}"
                )
            r_def = world.runes[rc.rune_id]
            wear_key = TIER_TO_WEAR_KEY.get(r_def.grade, "tier1_basic")
            shutdown_floor = float(shutdown_floors.get(wear_key, 0.5))

            if rc.integrity_after is not None and not (0.0 <= rc.integrity_after <= 1.0):
                errors.append(
                    f"Rune integrity range error at {ev.id}: {rc.rune_id} integrity_after={rc.integrity_after} not in [0.0, 1.0]"
                )

            if rc.action == "acquire":
                existing = st.runes.setdefault(rc.rune_id, [])
                init_int = rc.integrity_after if rc.integrity_after is not None else 1.0
                existing.append(
                    RuneInstanceState(
                        rune_id=rc.rune_id,
                        instance_no=len(existing) + 1,
                        status="shutdown" if init_int < shutdown_floor else "active",
                        integrity=init_int,
                        source_channel=rc.refurb_channel or "official",
                        notes=[rc.notes] if rc.notes else [],
                    )
                )
                continue

            instances = st.runes.get(rc.rune_id, [])
            if not instances:
                errors.append(
                    f"Rune state error at {ev.id}: {eff.character_id} cannot {rc.action} unacquired rune {rc.rune_id}"
                )
                continue

            operational = [inst for inst in instances if inst.status != "destroyed"]
            if not operational:
                errors.append(
                    f"Rune state error at {ev.id}: {eff.character_id} cannot {rc.action} already destroyed rune {rc.rune_id}"
                )
                continue

            if rc.instance_no is not None:
                matched = [inst for inst in operational if inst.instance_no == rc.instance_no]
                if not matched:
                    errors.append(
                        f"Rune instance error at {ev.id}: {eff.character_id} has no operational {rc.rune_id}#{rc.instance_no}"
                    )
                    continue
                r_st = matched[0]
            else:
                r_st = operational[-1]

            if rc.action == "overclock":
                if r_st.status == "shutdown":
                    errors.append(
                        f"Rune overclock error at {ev.id}: {rc.rune_id}#{r_st.instance_no} is shutdown (integrity {r_st.integrity} < {shutdown_floor})"
                    )
                elif r_st.integrity < r_def.integrity_floor_overclock:
                    errors.append(
                        f"Rune overclock error at {ev.id}: {rc.rune_id} integrity {r_st.integrity} < {r_def.integrity_floor_overclock}"
                    )
            elif rc.action == "repair":
                max_cyc = int(max_refurbs.get(wear_key, 3))
                r_st.refurb_count += 1
                if r_st.refurb_count > max_cyc:
                    errors.append(
                        f"Rune refurb limit error at {ev.id}: {rc.rune_id}#{r_st.instance_no} exceeded max refurb cycles ({r_st.refurb_count} > {max_cyc})"
                    )
                channel = rc.refurb_channel or r_st.source_channel
                drop_key = f"{channel}_{'t3' if r_def.grade == '高等' else 't1_t2'}"
                drop = float(eff_drops.get(drop_key, 0.06))
                r_st.efficiency = round(max(0.0, r_st.efficiency - drop), 4)
                if rc.integrity_after is None:
                    r_st.integrity = 1.0
                r_st.status = "destroyed" if r_st.efficiency <= 0.0 else "active"

            if rc.integrity_after is not None:
                r_st.integrity = rc.integrity_after
            if rc.action == "destroy" or r_st.efficiency <= 0.0:
                r_st.status = "destroyed"
                if rc.action == "destroy":
                    r_st.integrity = 0.0
            elif r_st.integrity < shutdown_floor:
                r_st.status = "shutdown"
            elif r_st.status == "shutdown" and r_st.integrity >= shutdown_floor:
                r_st.status = "active"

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


class TimelineReplayer:
    """Single-pass monotonic event-sourcing cursor for O(C + E) timeline inspection."""

    def __init__(self, world: WorldData) -> None:
        self.world = world
        self.states = init_character_states(world)
        self.errors: list[str] = []
        self._used_cards: dict[tuple[str, str], bool] = {}
        self._actions: list[tuple[int, int, int, WorldEvent]] = []
        for idx, ev in enumerate(world.events):
            self._actions.append((ev.chapter_start, 0, idx, ev))
            self._actions.append((ev.chapter_end, 1, idx, ev))
        self._actions.sort(key=lambda x: (x[0], x[1], x[2]))
        self._cursor = 0
        self._last_key: tuple[int, int] = (-1, -1)

    def advance_to(
        self,
        until_ch: int,
        *,
        include_settlement: bool = True,
    ) -> TimelineSnapshot:
        """Advance state monotonically up to `until_ch` and return a snapshot view."""
        target_key = (until_ch, 1 if include_settlement else 0)
        if target_key < self._last_key:
            raise ValueError(
                f"TimelineReplayer requires monotonic chapter queries: {target_key} < {self._last_key}"
            )
        self._last_key = target_key

        while self._cursor < len(self._actions):
            ch, phase_order, _idx, ev = self._actions[self._cursor]
            if (ch, phase_order) > target_key:
                break
            self._step(phase_order, ev)
            self._cursor += 1

        return TimelineSnapshot(
            until_ch=until_ch,
            characters=copy.deepcopy(self.states),
            causal_errors=list(self.errors),
        )

    def _step(self, phase_order: int, ev: WorldEvent) -> None:
        if phase_order == 0:
            for pid in ev.participants:
                if pid in self.states and self.states[pid].status == "dead":
                    self.errors.append(
                        f"Causal error at {ev.id} (ch {ev.chapter_start}): dead character {pid} participates"
                    )
            if ev.entry_effects:
                _apply_effects(
                    self.world, ev, ev.entry_effects, self.states, self.errors, self._used_cards
                )
            return

        if ev.effects:
            _apply_effects(
                self.world, ev, ev.effects, self.states, self.errors, self._used_cards
            )

        # Decrement team-card cooldown strictly for event participants who did NOT use that card here.
        if ev.event_type == "trial":
            for pid in ev.participants:
                st = self.states.get(pid)
                if st and st.status != "dead" and st.sim_card_cooldown > 0:
                    if not self._used_cards.get((ev.id, f"{pid}:sim"), False):
                        st.sim_card_cooldown -= 1
            if ev.trial_id and ev.trial_id in self.world.trials:
                trial_tti_ids = set(self.world.trials[ev.trial_id].temp_items)
                for pid in ev.participants:
                    if pid in self.states:
                        for tid in trial_tti_ids:
                            if self.states[pid].inventory.get(tid, 0) > 0:
                                self.errors.append(
                                    f"TTI leak at {ev.id}: {pid} still holds trial temp item {tid} after {ev.trial_id} ended"
                                )
        elif ev.event_type == "mission":
            for pid in ev.participants:
                st = self.states.get(pid)
                if st and st.status != "dead" and st.real_card_cooldown > 0:
                    if not self._used_cards.get((ev.id, f"{pid}:real"), False):
                        st.real_card_cooldown -= 1


def replay_until(
    world: WorldData,
    until_ch: int,
    *,
    include_settlement_at_until: bool = True,
) -> TimelineSnapshot:
    """Replay character state up to `until_ch` using atomic chronological ordering."""
    return TimelineReplayer(world).advance_to(
        until_ch,
        include_settlement=include_settlement_at_until,
    )


def next_real_mission_week(current_week: int, phase_mod8: int) -> int:
    """Compute the next real-world mission week >= current_week under 8-citizen-week cycle."""
    rem = (phase_mod8 - (current_week % 8)) % 8
    return current_week + rem
