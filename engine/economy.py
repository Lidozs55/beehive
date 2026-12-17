"""Economy formulas and macro steady-state verification for Beehive."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


DEFAULT_RATING_MULTIPLIERS: dict[str, float] = {
    "S": 2.0,
    "A": 1.5,
    "B": 1.0,
    "C": 0.7,
    "D": 0.3,
}

DEFAULT_RUNE_LIFECYCLE_RATIOS: dict[str, list[float]] = {
    "new": [1.00, 1.00],
    "official_refurb": [0.65, 0.70],
    "black_raw": [0.35, 0.45],
    "private_repair_fee": [0.15, 0.20],
}

DEFAULT_POOL_MULTIPLIERS: dict[int, float] = {6: 1.0, 12: 1.5, 18: 2.0}


def calc_trial_reward(
    base_pool: int,
    difficulty_factor: float,
    rating: str,
    constants: dict[str, Any] | None = None,
) -> int:
    """Dynamic simulated trial reward: base_pool * difficulty_factor * rating_mult."""
    multipliers = (
        constants.get("economy", {}).get("sim_rating_multipliers", DEFAULT_RATING_MULTIPLIERS)
        if constants
        else DEFAULT_RATING_MULTIPLIERS
    )
    if rating not in multipliers:
        raise ValueError(f"Unknown rating: {rating}")
    return int(round(base_pool * difficulty_factor * float(multipliers[rating])))


def calc_sim_card_price(
    base_price: int,
    phase: int,
    team_size_pool: int,
    constants: dict[str, Any] | None = None,
) -> int:
    """Dynamic simulated team/intel card price by phase and pool scale (6/12/18)."""
    econ = constants.get("economy", {}) if constants else {}
    phase_mult = 1.0 if phase <= 1 else float(econ.get("sim_card_p2_multiplier", 1.5))
    pool_cfg = econ.get("sim_card_pool_multipliers", DEFAULT_POOL_MULTIPLIERS)
    pool_mult = float(pool_cfg.get(team_size_pool, pool_cfg.get(str(team_size_pool), 1.0)))
    return int(round(base_price * phase_mult * pool_mult))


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


@dataclass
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


def _check_by_grade_totals(rune_macro: dict[str, Any]) -> bool:
    """Verify per-grade steady-state subtotals sum cleanly to top-level aggregates."""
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
