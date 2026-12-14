"""Lightweight structural invariants for Beehive World Engine.

Design philosophy (anti-over-engineering):
- Only assert true world-breaking structural/logical invariants.
- Never hardcode brittle plot snapshots, character balances, or exact prose strings.
"""

from pathlib import Path

from engine.economy import calc_rune_lifecycle_prices, evaluate_macro_steady_state
from engine.graph import build_context_pack
from engine.schema import load_world
from engine.timeline import replay_until


ROOT = Path(__file__).resolve().parent.parent


def test_schema_and_foreign_keys_valid():
    """All YAML / Frontmatter files parse cleanly and have zero dangling ID references."""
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


def test_no_singleton_runes_and_no_secondhand_inversion():
    """ADR-001: No unique singleton runes; actual & formula refurb/black-market landed < new price."""
    world = load_world(ROOT)
    for r in world.runes.values():
        assert r.is_unique_singleton is False
        assert r.integrity_floor_overclock >= 0.75
        if r.price_new_ep:
            prices = calc_rune_lifecycle_prices(r.price_new_ep, world.constants)
            assert prices["official_refurb"][1] < r.price_new_ep
            assert prices["black_landed"][1] <= prices["official_refurb"][0]
            if r.price_refurb_ep is not None:
                assert r.price_refurb_ep < r.price_new_ep
            if r.price_black_raw_ep is not None and r.price_refurb_ep is not None:
                assert r.price_black_raw_ep < r.price_refurb_ep


def test_macro_power_solvent():
    """Macro energy supply must exceed total Hive consumption."""
    world = load_world(ROOT)
    report = evaluate_macro_steady_state(world.constants)
    assert report.total_supply_gw > report.total_consumption_gw
    assert report.healthy is True


def test_event_replay_causality_and_two_phase_timing():
    """Full timeline replay must have zero causal errors, and settlement effects must not fire before chapter_end."""
    world = load_world(ROOT)
    snap = replay_until(world, until_ch=1024)
    assert snap.causal_errors == [], f"Causal errors in timeline: {snap.causal_errors}"

    # Verify two-phase timing dynamically on multi-chapter events with entry_effects + effects
    multi = [ev for ev in world.events if ev.chapter_end > ev.chapter_start and ev.entry_effects and ev.effects]
    assert len(multi) >= 1
    ev = multi[0]
    mid_snap = replay_until(world, until_ch=ev.chapter_start)
    assert mid_snap.causal_errors == []
    # At chapter_start, settlement phase promotion in ev.effects must not have prematurely fired
    for eff in ev.effects:
        if eff.set_phase is not None:
            st = mid_snap.characters[eff.character_id]
            assert st.phase < eff.set_phase, f"Settlement effect in {ev.id} fired prematurely at ch {ev.chapter_start}"


def test_spoiler_free_context_pack_mechanism():
    """Stage 4 Spoiler-Free Horizon must strip truth_author_only before truth_revealed_ch (dynamic, no hardcoded prose)."""
    world = load_world(ROOT)
    gated = [
        f
        for f in world.foreshadowing.values()
        if f.truth_revealed_ch is not None and f.truth_revealed_ch > f.planted_ch + 1 and f.truth_author_only
    ]
    assert len(gated) >= 1
    sample = gated[0]

    before_brief = build_context_pack(world, chapter=sample.planted_ch + 1, root=ROOT)
    assert sample.id in before_brief
    assert sample.truth_author_only not in before_brief

    after_brief = build_context_pack(world, chapter=sample.truth_revealed_ch + 1, root=ROOT)
    assert sample.truth_author_only in after_brief
