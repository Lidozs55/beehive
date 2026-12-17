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


def test_scenario_derived_items_zero_shop_price():
    """Scenario-derived special items (IT-200+) are trial drops and must never carry a shop price."""
    world = load_world(ROOT)
    special_items = [it for it in world.items.values() if int(it.id.split("-")[1]) >= 200]
    assert len(special_items) >= 4
    for it in special_items:
        assert it.price_hive_coin == 0, f"Special item {it.id} should have price_hive_coin == 0"


def test_pacing_full_chapter_coverage_zero_gaps():
    """All chapters 1..total_chapters must be covered without gaps or overlaps."""
    world = load_world(ROOT)
    total_ch = int(world.constants["timeline"]["total_chapters"])
    covered: set[int] = set()
    for ev in world.events:
        for c in range(ev.chapter_start, ev.chapter_end + 1):
            assert c not in covered, f"Overlap at chapter {c} ({ev.id})"
            covered.add(c)
    missing = set(range(1, total_ch + 1)) - covered
    assert not missing, f"Uncovered chapters: {sorted(missing)[:10]}"


def test_foreshadow_overdue_reachable():
    """Open foreshadowing threads (resolved_ch=None) must surface OVERDUE past target_payoff_ch."""
    from engine.graph import foreshadow_radar

    world = load_world(ROOT)
    total_ch = int(world.constants["timeline"]["total_chapters"])
    alerts_late = foreshadow_radar(world, at_ch=total_ch)
    assert any(a["level"] == "OVERDUE" for a in alerts_late)


def test_inline_refs_synced_and_required_locations_bound():
    """Inline SSOT ref macros must resolve dynamically from SSOT, and required locations must bind to events."""
    from engine.compiler import resolve_inline_ref, sync_inline_refs

    w = load_world(ROOT)
    stale, errors = sync_inline_refs(w, ROOT, check_only=True)
    assert errors == [], f"Broken inline refs: {errors}"
    assert stale == [], f"Stale inline refs (run `beehive compile`): {stale}"

    # Verify resolver matches live SSOT fields dynamically (no hardcoded plot numbers)
    tl = w.constants["timeline"]
    assert resolve_inline_ref(w, "total_ch", "book") == f"{int(tl['total_chapters']):,}"
    sample_item = next(it for it in w.items.values() if it.price_hive_coin > 0)
    assert resolve_inline_ref(w, "price", sample_item.id) == str(sample_item.price_hive_coin)
    sample_trial = next(iter(w.trials.values()))
    assert resolve_inline_ref(w, "ch", sample_trial.id) == f"{sample_trial.chapter_start}–{sample_trial.chapter_end}"

    used_locs = {ev.location_id for ev in w.events if ev.location_id}
    req_locs = [loc for loc in w.locations.values() if loc.required_in_events]
    assert len(req_locs) >= 1
    for loc in req_locs:
        assert loc.id in used_locs, f"Required location {loc.id} is not bound to any event"


def test_chapter_doc_and_enriched_context_pack():
    """ChapterDoc parses chapters/ch_0001.md cleanly and context-pack injects location constraints."""
    from engine.schema import ChapterDoc, load_frontmatter_md

    w = load_world(ROOT)
    fm, body = load_frontmatter_md(ROOT / "chapters" / "ch_0001.md")
    cdoc = ChapterDoc(**fm, body_md=body, source_path="chapters/ch_0001.md")
    assert cdoc.chapter == 1
    assert cdoc.pov in w.all_character_ids()

    pack = build_context_pack(w, chapter=1, pov="CHR-LU-CHEN", root=ROOT)
    assert "场景物理与社会硬约束" in pack
