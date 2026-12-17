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
    snap = replay_until(world, until_ch=max(ev.chapter_end for ev in world.events))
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


def test_adr_never_injected_into_context_pack():
    """User rule #1: ADRs are author-only reference and must never be injected into writing context packs."""
    world = load_world(ROOT)
    pack = build_context_pack(world, chapter=120, root=ROOT)
    assert "ADR-001" not in pack
    assert "ADR-011" not in pack
    assert "适用铁律（ADR）" not in pack


def test_context_pack_pov_filter_and_no_ongoing_spoiler():
    """POV filter limits belief cards, and ongoing events must not leak post-settlement ev.summary."""
    world = load_world(ROOT)
    # Chapter 120 is inside T14 (115-150); ongoing event summary must not leak its ending
    pack = build_context_pack(world, chapter=120, pov="CHR-LU-CHEN", root=ROOT)
    ev_t14 = next(ev for ev in world.events if ev.trial_id == "T14_salt_rime_council")
    assert ev_t14.summary not in pack
    assert "POV `CHR-LU-CHEN`" in pack


def test_builds_dual_realm_separation_and_no_artifacts():
    """User rule #8: sim_loadout allows IT/SK/RN; real_loadout allows only TG/RN; zero ART-* in any build."""
    world = load_world(ROOT)
    assert len(world.builds) >= 30
    for b in world.builds.values():
        assert b.realm_note.strip() != "", f"Build {b.id} missing realm_note"
        for eid in b.core_entities + b.sim_loadout + b.real_loadout:
            assert eid not in world.story_artifacts, f"Build {b.id} illegally equips artifact {eid}"
        for eid in b.sim_loadout:
            assert eid.startswith(("IT-", "SK-", "RN-")), f"Build {b.id} invalid sim_loadout entity {eid}"
        for eid in b.real_loadout:
            assert eid.startswith(("TG-", "RN-")), f"Build {b.id} invalid real_loadout entity {eid}"


def test_lu_chen_self_owned_rune_stock_by_ch844():
    """User rule #7: Lu Chen self-acquires 21+ physical rune plates (incl. multi-instance) by Ch 844 without borrowing."""
    world = load_world(ROOT)
    snap = replay_until(world, until_ch=844)
    assert snap.causal_errors == []
    lc = snap.characters["CHR-LU-CHEN"]
    assert lc.total_active_runes() >= 21, f"Expected >=21 active runes, got {lc.total_active_runes()}"
    assert len(lc.active_rune_instances("RN-002")) >= 2
    assert len(lc.active_rune_instances("RN-014")) >= 2
    assert len(lc.active_rune_instances("RN-023")) >= 2
    for high_id in ("RN-011", "RN-022", "RN-033"):
        assert len(lc.active_rune_instances(high_id)) >= 1


def test_outlines_synced_from_trials():
    """User rule #11: Master & Volume outlines must stay cleanly synced with data/trials/*.md."""
    from engine.compiler import sync_outlines_from_trials

    world = load_world(ROOT)
    stale = sync_outlines_from_trials(world, ROOT, check_only=True)
    assert stale == [], f"Outlines out of sync with data/trials/: {stale}"


def test_scenario_derived_items_and_vol2_hive_coin_sink():
    world = load_world(ROOT)
    for iid in ("IT-201", "IT-202", "IT-203", "IT-204"):
        assert iid in world.items, f"Missing scenario-derived item {iid}"
        assert world.items[iid].price_hive_coin == 0
    snap_704 = replay_until(world, until_ch=704)
    lc = snap_704.characters["CHR-LU-CHEN"]
    assert 600 <= lc.balances["hive_coin"] <= 1300, f"Unexpected Ch 704 hive_coin: {lc.balances['hive_coin']}"
    assert "SK-007" in lc.skills and "SK-045" in lc.skills and "SK-022" in lc.skills


def test_pacing_full_1024_coverage_zero_gaps():
    world = load_world(ROOT)
    total_ch = int(world.constants["timeline"]["total_chapters"])
    assert total_ch == 1024
    covered = set()
    for ev in world.events:
        for c in range(ev.chapter_start, ev.chapter_end + 1):
            assert c not in covered, f"Overlap at chapter {c} ({ev.id})"
            covered.add(c)
    missing = set(range(1, total_ch + 1)) - covered
    assert not missing, f"Uncovered chapters: {sorted(missing)[:10]}"


def test_foreshadow_overdue_reachable_and_qi_ji_medical_debt():
    from engine.graph import foreshadow_radar

    world = load_world(ROOT)
    # Because open threads leave resolved_ch=None until written, querying past target_payoff_ch surfaces OVERDUE
    alerts_late = foreshadow_radar(world, at_ch=1024)
    assert any(a["level"] == "OVERDUE" for a in alerts_late), "OVERDUE branch must be reachable for unwritten open threads"
    snap_774 = replay_until(world, until_ch=774)
    assert snap_774.characters["CHR-QI-JI"].balances["medical_debt"] > 0


def test_inline_refs_synced_and_ape_ruin_locations_bound():
    from engine.compiler import resolve_inline_ref, sync_inline_refs

    w = load_world(ROOT)
    # 1. All inline SSOT ref macros must resolve cleanly and be synced
    stale, errors = sync_inline_refs(w, ROOT, check_only=True)
    assert errors == [], f"Broken inline refs: {errors}"
    assert stale == [], f"Stale inline refs (run `beehive compile`): {stale}"

    # 2. Spot-check inline ref resolution directly from SSOT
    assert resolve_inline_ref(w, "total_ch", "book") == "1,024"
    assert resolve_inline_ref(w, "vol_count", "vol1") == "250"
    assert resolve_inline_ref(w, "vol_count", "vol2") == "454"
    assert resolve_inline_ref(w, "vol_count", "vol3") == "320"
    assert resolve_inline_ref(w, "ch", "T06_field_three") == "205–243"
    assert resolve_inline_ref(w, "price", "IT-015") == "60"
    assert resolve_inline_ref(w, "price", "RN-059") == "215"
    assert resolve_inline_ref(w, "skill", "SK-001") == "SK-001 多线注意分配"
    assert resolve_inline_ref(w, "reward", "T05_zero_train") == "960"
    assert resolve_inline_ref(w, "ev_count", "EV-V3-005") == "44"

    # 3. Critical ape-ruin Prototype 2 location & F-7-11 must be bound on EV-V2-004C
    ev_r6 = next(e for e in w.events if e.id == "EV-V2-004C")
    assert ev_r6.location_id == "LOC-REAL-T5-ENERGYWELL"
    assert "F-7-11" in ev_r6.foreshadowing_refs
