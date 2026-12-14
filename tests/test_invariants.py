"""Pytest worldbuilding invariant test suite for Beehive World Engine."""

from pathlib import Path

from engine.economy import (
    calc_rune_lifecycle_prices,
    calc_sim_card_price,
    calc_trial_reward,
    evaluate_macro_steady_state,
)
from engine.graph import build_context_pack, trace_entity
from engine.schema import load_world
from engine.timeline import next_real_mission_week, replay_until


ROOT = Path(__file__).resolve().parent.parent


def test_schema_and_foreign_keys_valid():
    world = load_world(ROOT)
    errors = world.validate_references()
    assert errors == [], f"Foreign key / schema errors: {errors}"


def test_three_ledgers_strictly_isolated():
    """ADR-003: Zero cross-ledger conversion between energy_point and hive_coin."""
    world = load_world(ROOT)
    econ = world.constants["economy"]
    assert econ.get("three_ledgers_isolated") is True
    assert "energy_to_hive_rate" not in econ
    assert "monthly_energy_to_hive_cap" not in econ


def test_no_singleton_runes_and_lifecycle_no_price_inversion():
    """ADR-001: No unique singleton runes; official refurb & black-market landed < new price."""
    world = load_world(ROOT)
    for r in world.runes.values():
        assert r.is_unique_singleton is False
        assert r.integrity_floor_overclock >= 0.75
        if r.price_new_ep:
            prices = calc_rune_lifecycle_prices(r.price_new_ep)
            assert prices["official_refurb"][1] < r.price_new_ep
            assert prices["black_landed"][1] <= prices["official_refurb"][0]


def test_protagonist_can_modify_or_craft_custom_runes():
    """Verify protagonist retains rune modification / custom-craft engineering capability."""
    world = load_world(ROOT)
    custom = [r for r in world.runes.values() if r.craftable_or_modifiable_by_protagonist]
    assert len(custom) >= 1
    assert any(r.manufacturing_source == "protagonist_custom" for r in custom)


def test_macro_economy_steady_state():
    """Macro power margin > 0, refurbish cycle near steady state, R3 penetration < 1%."""
    world = load_world(ROOT)
    report = evaluate_macro_steady_state(world.constants)
    assert report.healthy is True
    assert report.total_supply_gw > report.total_consumption_gw
    assert 0.90 <= report.refurbish_cycle_ratio <= 1.10
    assert report.r3_penetration_rate < 0.01


def test_dynamic_sim_economy_formulas():
    """ADR-002: Dynamic trial reward and card pricing scale smoothly without overflow."""
    assert calc_trial_reward(400, 1.0, "B") == 400
    assert calc_trial_reward(400, 1.0, "S") == 800
    assert calc_sim_card_price(150, phase=1, team_size_pool=6) == 150
    assert calc_sim_card_price(150, phase=2, team_size_pool=12) == 338
    assert calc_sim_card_price(150, phase=2, team_size_pool=18) == 450


def test_event_replay_causality_and_balances():
    """Replay W0-W4 sample events: zero causal errors, balances and inventory exact."""
    world = load_world(ROOT)
    snap = replay_until(world, until_ch=22)
    assert snap.causal_errors == []
    lu = snap.characters["CHR-LU-CHEN"]
    assert lu.phase == 1
    assert lu.balances["hive_coin"] == 120
    assert lu.inventory == {"IT-005": 1, "IT-006": 1}


def test_forward_cycle_alignment_phase_math():
    """ADR-005: Verify 8-citizen-week forward alignment math."""
    aligned_mod8 = 33 % 8
    assert aligned_mod8 == 1
    assert next_real_mission_week(34, aligned_mod8) == 41


def test_spoiler_free_context_pack_strips_future_truths():
    """Stage 4 Spoiler-Free Horizon must strip truth_author_only before truth_revealed_ch."""
    world = load_world(ROOT)
    brief_ch20 = build_context_pack(world, chapter=20)
    assert "F-SYS-0" in brief_ch20
    assert "静默产线七昼夜" not in brief_ch20
    assert "物理剥离" in brief_ch20

    brief_ch450 = build_context_pack(world, chapter=450)
    assert "静默产线七昼夜" in brief_ch450


def test_entity_trace_graph():
    world = load_world(ROOT)
    tr = trace_entity(world, "IT-006")
    assert tr["diegetic_alias"] == "烟雾罐"
    assert len(tr["appearances"]) >= 1
