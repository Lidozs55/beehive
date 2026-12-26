"""Unified diagnostics, cross-table referential integrity, realm isolation, and macro steady-state validators."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from tools.engine.models import PURCHASABLE_ID_RE, TG_REF_RE, WorldData


DEFAULT_RUNE_LIFECYCLE_RATIOS: dict[str, list[float]] = {
    "new": [1.00, 1.00],
    "official_refurb": [0.65, 0.70],
    "black_raw": [0.35, 0.45],
    "private_repair_fee": [0.15, 0.20],
}


@dataclass(frozen=True)
class Diagnostic:
    level: Literal["ERR", "WARN"]
    code: str
    message: str
    path: str = ""
    line: int = 0

    def format_line(self) -> str:
        loc = f"{self.path}:{self.line} " if self.path and self.line else (f"{self.path} " if self.path else "")
        return f"[{self.level}] {loc}{self.code} — {self.message}"


@dataclass(frozen=True)
class MacroSteadyStateReport:
    total_consumption_gw: float
    crystal_supply_gw: float
    aux_supply_gw: float
    total_supply_gw: float
    power_margin_gw: float
    refurbish_cycle_ratio: float
    r3_penetration_rate: float
    by_grade_consistent: bool
    healthy: bool


def calc_rune_lifecycle_prices(
    new_price_ep: int,
    constants: dict[str, Any] | None = None,
) -> dict[str, tuple[int, int]]:
    """Compute official-refurbished and black-market landed prices from constants.yaml."""
    ratios = (
        constants.get("runes", {}).get("lifecycle_price_ratios", DEFAULT_RUNE_LIFECYCLE_RATIOS)
        if constants
        else DEFAULT_RUNE_LIFECYCLE_RATIOS
    )
    r_refurb = ratios["official_refurb"]
    r_black = ratios["black_raw"]
    r_repair = ratios["private_repair_fee"]

    refurb_lo = int(round(new_price_ep * float(r_refurb[0])))
    refurb_hi = int(round(new_price_ep * float(r_refurb[1])))
    black_raw_lo = int(round(new_price_ep * float(r_black[0])))
    black_raw_hi = int(round(new_price_ep * float(r_black[1])))
    repair_lo = int(round(new_price_ep * float(r_repair[0])))
    repair_hi = int(round(new_price_ep * float(r_repair[1])))
    return {
        "new": (new_price_ep, new_price_ep),
        "official_refurb": (refurb_lo, refurb_hi),
        "black_raw": (black_raw_lo, black_raw_hi),
        "private_repair_fee": (repair_lo, repair_hi),
        "black_landed": (black_raw_lo + repair_lo, black_raw_hi + repair_hi),
    }


def _check_by_grade_totals(rune_macro: dict[str, Any]) -> bool:
    by_grade = rune_macro.get("by_grade")
    if not isinstance(by_grade, dict) or not by_grade:
        return True
    checks = (
        ("annual_attrition_demand", "annual_attrition_demand"),
        ("annual_official_refurbish", "annual_official_refurbish"),
        ("annual_black_repair", "annual_black_repair"),
        ("annual_new_fab_supply", "annual_new_fab"),
        ("annual_raw_substrate_mining_kg", "annual_raw_mining_kg"),
    )
    for top_key, grade_key in checks:
        if top_key not in rune_macro:
            continue
        sub_sum = sum(float(g.get(grade_key, 0)) for g in by_grade.values() if isinstance(g, dict))
        if abs(sub_sum - float(rune_macro[top_key])) > 1e-6:
            return False
    return True


def evaluate_macro_steady_state(constants: dict[str, Any]) -> MacroSteadyStateReport:
    """Deterministic macro steady-state verification of power, runes, and R3 scarcity."""
    energy = constants["energy"]
    rune_macro = constants["runes"]["steady_state"]
    sim_macro = constants["economy"]["sim_macro"]

    total_consumption = float(energy["total_consumption_gw"])
    crystal_supply = float(energy["crystal_supply_gw"])
    aux_supply = float(energy["aux_supply_gw"])
    total_supply = round(crystal_supply + aux_supply, 4)
    margin = round(total_supply - total_consumption, 4)

    attrition_demand = float(rune_macro["annual_attrition_demand"])
    refurb_supply = float(rune_macro["annual_refurbish_supply"])
    new_fab_supply = float(rune_macro.get("annual_new_fab_supply", 0))
    refurb_ratio = refurb_supply / attrition_demand
    closure_ratio = (refurb_supply + new_fab_supply) / attrition_demand if new_fab_supply > 0 else refurb_ratio
    r3_penetration = float(sim_macro["expected_r3_penetration_rate"])
    by_grade_ok = _check_by_grade_totals(rune_macro)

    healthy = (
        total_supply > total_consumption
        and 0.95 <= closure_ratio <= 1.05
        and 0.50 <= refurb_ratio <= 0.90
        and r3_penetration < 0.01
        and by_grade_ok
    )
    return MacroSteadyStateReport(
        total_consumption_gw=total_consumption,
        crystal_supply_gw=crystal_supply,
        aux_supply_gw=aux_supply,
        total_supply_gw=total_supply,
        power_margin_gw=margin,
        refurbish_cycle_ratio=round(refurb_ratio, 3),
        r3_penetration_rate=r3_penetration,
        by_grade_consistent=by_grade_ok,
        healthy=healthy,
    )


def check_realm_entity_compat(realm: str, entity_id: str, world: WorldData) -> str | None:
    """Single source of truth for dual-realm entity compatibility. Returns error string or None."""
    if entity_id in world.story_artifacts:
        art = world.story_artifacts[entity_id]
        if art.realm == "dual":
            return None
        if realm == "real" and art.realm != "real":
            return f"sim-only artifact {entity_id} used in real realm"
        if realm in ("sim", "trial") and art.realm == "real":
            return f"real-only artifact {entity_id} used in {realm} realm"
        return None

    if realm == "real" and entity_id.startswith(("IT-", "TTI-", "SK-")):
        return f"sim-only entity {entity_id} used in real realm"
    if realm in ("sim", "trial") and entity_id.startswith("TG-"):
        return f"real gear {entity_id} used in {realm} realm"
    return None


def validate_world(world: WorldData, *, strict_foreshadow_order: bool = False) -> list[Diagnostic]:
    """Run all cross-table FK, ADR, ledger, location, macro steady-state, and foreshadowing checks."""
    diags: list[Diagnostic] = []

    def err(code: str, msg: str, path: str = "") -> None:
        diags.append(Diagnostic(level="ERR", code=code, message=msg, path=path))

    def warn(code: str, msg: str, path: str = "") -> None:
        diags.append(Diagnostic(level="WARN", code=code, message=msg, path=path))

    char_ids = world.all_character_ids()
    ent_ids = world.all_entity_ids()
    ev_map = world.events_by_id()

    econ = world.constants.get("economy", {})
    if "energy_to_hive_rate" in econ or "monthly_energy_to_hive_cap" in econ:
        err("ADR-003", "cross-ledger energy_to_hive rate found in constants.yaml", "canon/constants.yaml")

    macro = evaluate_macro_steady_state(world.constants)
    if not macro.healthy:
        err("MACRO-STEADY-STATE", f"Macro steady-state check failed: {macro}", "canon/constants.yaml")

    vol_ranges = world.volume_ranges()
    for vol_num, (expected_start, expected_end) in vol_ranges.items():
        vol_evs = [ev for ev in world.events if ev.volume == vol_num]
        if vol_evs:
            actual_start = min(ev.chapter_start for ev in vol_evs)
            actual_end = max(ev.chapter_end for ev in vol_evs)
            if (actual_start, actual_end) != (expected_start, expected_end):
                err(
                    "VOL-SPAN-DRIFT",
                    f"Volume {vol_num} constants span ({expected_start}-{expected_end}) disagrees with events span ({actual_start}-{actual_end})",
                    "canon/constants.yaml",
                )

    for it in world.items.values():
        if it.shop_shelf == "场景衍生" and it.price_hive_coin != 0:
            err("SHOP-SHELF", f"Scenario drop {it.id} ({it.name}) must have price_hive_coin == 0", "canon/entities/items/")
        elif it.shop_shelf != "场景衍生" and it.price_hive_coin <= 0:
            err("SHOP-SHELF", f"Shop item {it.id} ({it.name}) on shelf {it.shop_shelf} must have price_hive_coin > 0", "canon/entities/items/")
        if "Phase 3" in it.unlock_rule:
            err("ADR-011", f"shop item {it.id} ({it.name}) references Phase 3/story relic unlock_rule", "canon/entities/items/")
        if it.real_world_equivalent:
            for m in TG_REF_RE.finditer(it.real_world_equivalent):
                tg_id = m.group(1)
                if tg_id not in world.gear:
                    err("FK-MISSING", f"Item {it.id} real_world_equivalent references unknown gear {tg_id}", "canon/entities/items/")

    for r in world.runes.values():
        if r.parent_rune_id and r.parent_rune_id not in world.runes:
            err("FK-MISSING", f"Rune {r.id} references unknown parent_rune_id {r.parent_rune_id}", "canon/entities/runes.yaml")

    for ti in world.trial_temp_items.values():
        if ti.trial_id not in world.trials:
            err("FK-MISSING", f"TrialTempItem {ti.id} references unknown trial_id {ti.trial_id}", "canon/narrative/trial_temp_items.yaml")

    for t in world.trials.values():
        if not t.event_id:
            err("TRIAL-NO-EVENT", f"Trial {t.id} missing required event_id anchor", "canon/narrative/trials.yaml")
        elif t.event_id not in ev_map:
            err("FK-MISSING", f"Trial {t.id} references unknown event_id {t.event_id}", "canon/narrative/trials.yaml")
        for pid in t.participants:
            if pid not in char_ids:
                err("FK-MISSING", f"Trial {t.id} references unknown participant {pid}", "canon/narrative/trials.yaml")
        for tid in t.temp_items:
            if tid not in world.trial_temp_items:
                err("FK-MISSING", f"Trial {t.id} references unknown temp_item {tid}", "canon/narrative/trials.yaml")

    for c in world.characters.values():
        for did in c.decisions:
            if did not in world.decisions:
                err("FK-MISSING", f"Character {c.id} references unknown decision {did}", "canon/characters.yaml")

    for b in world.builds.values():
        for eid in b.core_entities + b.sim_loadout + b.real_loadout:
            if eid not in ent_ids:
                err("FK-MISSING", f"Build {b.id} references unknown entity {eid}", "canon/entities/builds.yaml")
        for eid in b.real_loadout:
            reason = check_realm_entity_compat("real", eid, world)
            if reason:
                err("REALM-ISOLATION", f"Build {b.id} real_loadout illegally contains {eid} ({reason})", "canon/entities/builds.yaml")

    seen_event_ids: set[str] = set()
    mounted_trials: set[str] = set()
    used_locs: set[str] = set()

    for ev in world.events:
        if ev.id in seen_event_ids:
            err("DUP-EVENT", f"Duplicate event id: {ev.id}", "canon/narrative/events/")
        seen_event_ids.add(ev.id)
        if ev.trial_id:
            if ev.trial_id not in world.trials:
                err("FK-MISSING", f"Event {ev.id} references unknown trial_id {ev.trial_id}", "canon/narrative/events/")
            else:
                mounted_trials.add(ev.trial_id)
                tr = world.trials[ev.trial_id]
                if tr.event_id and tr.event_id != ev.id:
                    err("TRIAL-EVENT-MISMATCH", f"Event {ev.id} mounts {tr.id}, but trial.event_id is {tr.event_id}", "canon/narrative/events/")
        if ev.location_id:
            if ev.location_id not in world.locations:
                err("FK-MISSING", f"Event {ev.id} references unknown location_id {ev.location_id}", "canon/narrative/events/")
            else:
                used_locs.add(ev.location_id)
        for pid in ev.participants:
            if pid not in char_ids:
                err("FK-MISSING", f"Event {ev.id} references unknown participant {pid}", "canon/narrative/events/")
        for fid in ev.foreshadowing_refs:
            if fid not in world.foreshadowing:
                err("FK-MISSING", f"Event {ev.id} references unknown foreshadowing {fid}", "canon/narrative/events/")
        participant_set = set(ev.participants)
        for eff in ev.entry_effects + ev.effects:
            if eff.character_id not in char_ids:
                err("FK-MISSING", f"Event {ev.id} effect references unknown character {eff.character_id}", "canon/narrative/events/")
            elif participant_set and eff.character_id not in participant_set:
                err("EVENT-PARTICIPANT", f"Event {ev.id} effect targets non-participant {eff.character_id}", "canon/narrative/events/")
            for iid in eff.add_items + eff.remove_items:
                if iid not in world.items and iid not in world.trial_temp_items and iid not in world.story_artifacts:
                    err("FK-MISSING", f"Event {ev.id} references unknown item {iid}", "canon/narrative/events/")
            for sid in eff.add_skills:
                if sid not in world.skills:
                    err("FK-MISSING", f"Event {ev.id} references unknown skill {sid}", "canon/narrative/events/")
            for gid in eff.add_gear + eff.remove_gear:
                if gid not in world.gear:
                    err("FK-MISSING", f"Event {ev.id} references unknown gear {gid}", "canon/narrative/events/")
            for rc in eff.rune_changes:
                if rc.rune_id not in world.runes:
                    err("FK-MISSING", f"Event {ev.id} references unknown rune {rc.rune_id}", "canon/narrative/events/")

            acquired_ids = (
                set(eff.add_items)
                | set(eff.add_skills)
                | set(eff.add_gear)
                | {rc.rune_id for rc in eff.rune_changes if rc.action == "acquire"}
            )
            for cd in eff.currencies:
                if cd.amount < 0 and any(kw in cd.reason for kw in ("购入", "首购", "合购", "自造", "买断")):
                    for m in PURCHASABLE_ID_RE.finditer(cd.reason):
                        mentioned = m.group(1)
                        if mentioned not in acquired_ids:
                            err(
                                "LEDGER-MISMATCH",
                                f"At {ev.id} ({eff.character_id}): paid {cd.amount} {cd.currency} for {mentioned} ('{cd.reason}') without acquiring it",
                                "canon/narrative/events/",
                            )

    for tid in sorted(set(world.trials.keys()) - mounted_trials):
        err("UNMOUNTED-TRIAL", f"Trial {tid} is not mounted by any WorldEvent.trial_id", "canon/narrative/trials.yaml")

    for loc in world.locations.values():
        if loc.required_in_events and loc.id not in used_locs:
            err("UNREFERENCED-LOC", f"required location {loc.id} ({loc.name}) is not bound to any event", "canon/locations.yaml")

    # Foreshadowing FK + Temporal Monotonicity Gate
    fs_emit = err if strict_foreshadow_order else warn
    for f in world.foreshadowing.values():
        if f.planted_event and f.planted_event not in seen_event_ids:
            err("FK-MISSING", f"Foreshadowing {f.id} references unknown planted_event {f.planted_event}", "canon/narrative/foreshadowing.yaml")
        for reid in f.reinforced_events:
            if reid not in seen_event_ids:
                err("FK-MISSING", f"Foreshadowing {f.id} references unknown reinforced_event {reid}", "canon/narrative/foreshadowing.yaml")
        if f.payoff_event and f.payoff_event not in seen_event_ids:
            err("FK-MISSING", f"Foreshadowing {f.id} references unknown payoff_event {f.payoff_event}", "canon/narrative/foreshadowing.yaml")
        if f.truth_revealed_event and f.truth_revealed_event not in seen_event_ids:
            err("FK-MISSING", f"Foreshadowing {f.id} references unknown truth_revealed_event {f.truth_revealed_event}", "canon/narrative/foreshadowing.yaml")
        if f.resolved_event and f.resolved_event not in seen_event_ids:
            err("FK-MISSING", f"Foreshadowing {f.id} references unknown resolved_event {f.resolved_event}", "canon/narrative/foreshadowing.yaml")
        for cb in f.character_beliefs:
            if cb.character_id not in char_ids:
                err("FK-MISSING", f"Foreshadowing {f.id} belief references unknown character {cb.character_id}", "canon/narrative/foreshadowing.yaml")

        # Temporal monotonicity checks (catches planted > payoff / payoff > truth_revealed inversions)
        try:
            planted = f.resolve_planted_ch(ev_map)
        except ValueError:
            continue
        payoff = f.resolve_payoff_ch(ev_map)
        truth = f.resolve_truth_revealed_ch(ev_map)
        if payoff is not None and planted > payoff:
            fs_emit(
                "FS-TIME-INVERSION",
                f"Foreshadowing {f.id}: planted_ch ({planted}) > target_payoff_ch ({payoff})",
                "canon/narrative/foreshadowing.yaml",
            )
        if truth is not None and planted > truth:
            fs_emit(
                "FS-TIME-INVERSION",
                f"Foreshadowing {f.id}: planted_ch ({planted}) > truth_revealed_ch ({truth})",
                "canon/narrative/foreshadowing.yaml",
            )
        if payoff is not None and truth is not None and payoff < truth:
            fs_emit(
                "FS-TIME-ORDER",
                f"Foreshadowing {f.id}: target_payoff_ch ({payoff}) < truth_revealed_ch ({truth})",
                "canon/narrative/foreshadowing.yaml",
            )

    return diags
