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
    fm, body = load_frontmatter_md(ROOT / "story" / "chapters" / "ch_0001.md")
    cdoc = ChapterDoc(**fm, body_md=body, source_path="story/chapters/ch_0001.md")
    assert cdoc.chapter == 1
    assert cdoc.pov in w.all_character_ids()

    pack = build_context_pack(w, chapter=1, pov="CHR-LU-CHEN", root=ROOT)
    assert "场景物理与社会硬约束" in pack


def test_timeline_replayer_cooldown_isolation_and_refurb_lifecycle():
    """Verify participant-only cooldown ticks, realm ledger isolation, medical_debt >= 0, and refurb limits."""
    from engine.schema import CurrencyDelta, EventEffect, RuneStateDelta, WorldEvent
    from engine.timeline import TimelineReplayer, replay_until

    world = load_world(ROOT)
    # 1. TimelineReplayer matches replay_until across checkpoints
    replayer = TimelineReplayer(world)
    for ch in (1, 100, 205, 500, 704, 1024):
        s_inc = replayer.advance_to(ch, include_settlement=True)
        s_full = replay_until(world, ch, include_settlement_at_until=True)
        assert s_inc.characters["CHR-LU-CHEN"].balances == s_full.characters["CHR-LU-CHEN"].balances
        assert s_inc.causal_errors == s_full.causal_errors

    # 2. Synthetic world check: non-participant cooldown must NOT decrement; realm currency isolation & refurb limit
    test_world = world.model_copy(deep=True)
    test_world.events = [
        WorldEvent(
            id="EV-TEST-1",
            title="Use sim card",
            volume=1,
            chapter_start=1,
            chapter_end=2,
            week="W1",
            realm="trial",
            event_type="trial",
            participants=["CHR-LU-CHEN"],
            entry_effects=[EventEffect(character_id="CHR-LU-CHEN", team_card_used="sim")],
        ),
        WorldEvent(
            id="EV-TEST-2",
            title="Other character trial",
            volume=1,
            chapter_start=3,
            chapter_end=4,
            week="W2",
            realm="trial",
            event_type="trial",
            participants=["CHR-SHEN-ZHIWEI"],
        ),
        WorldEvent(
            id="EV-TEST-3",
            title="Realm leak & negative medical debt & refurb overflow",
            volume=2,
            chapter_start=5,
            chapter_end=6,
            week="W30",
            realm="real",
            event_type="mission",
            participants=["CHR-LU-CHEN"],
            effects=[
                EventEffect(
                    character_id="CHR-LU-CHEN",
                    currencies=[
                        CurrencyDelta(currency="hive_coin", amount=10),
                        CurrencyDelta(currency="medical_debt", amount=-5),
                    ],
                    rune_changes=[
                        RuneStateDelta(rune_id="RN-002", action="acquire", integrity_after=0.7),
                        RuneStateDelta(rune_id="RN-002", action="repair", integrity_after=0.95),
                        RuneStateDelta(rune_id="RN-002", action="repair", integrity_after=0.95),
                        RuneStateDelta(rune_id="RN-002", action="repair", integrity_after=0.95),
                        RuneStateDelta(rune_id="RN-002", action="repair", integrity_after=0.95),
                    ],
                )
            ],
        ),
    ]
    snap_after_other = replay_until(test_world, 4)
    assert snap_after_other.characters["CHR-LU-CHEN"].sim_card_cooldown == 2, (
        "Non-participant trial must not decrement Lu Chen's sim_card_cooldown"
    )
    snap_end = replay_until(test_world, 6)
    err_text = "\n".join(snap_end.causal_errors)
    assert "Ledger isolation error" in err_text
    assert "medical_debt < 0" in err_text
    assert "exceeded max refurb cycles" in err_text


def test_lint_honors_err_severity_and_real_realm_sim_aliases(tmp_path):
    """Verify lint elevates severity: err deprecated terms to ERR and catches sim item aliases in real chapters."""
    from engine.lint import lint_markdown_files

    world = load_world(ROOT)
    ch_dir = tmp_path / "story" / "chapters"
    ch_dir.mkdir(parents=True)
    sample = ch_dir / "ch_0999.md"
    # Pick a real sim item with alias >= 3 chars not colliding with real gear
    sample_item = next(
        it for it in world.items.values() if it.diegetic_alias and len(it.diegetic_alias) >= 3
    )
    sample.write_text(
        f"---\nchapter: 999\nrealm: real\n---\n\n他在荒野掏出了{sample_item.diegetic_alias}，换算1币等于1点。\n",
        encoding="utf-8",
    )
    findings = lint_markdown_files(world, [sample], tmp_path, strict_id_existence=True)
    assert any(f.rule == "L1-REAL-REALM-SIM-ITEM" for f in findings)
    # Any severity=="err" pattern in glossary must produce ERR level
    err_dep = next((d for d in world.glossary.deprecated_terms if d.severity == "err"), None)
    if err_dep:
        sample2 = ch_dir / "ch_0998.md"
        # Use literal example from deprecated pattern if simple; otherwise verify rule behavior directly
        sample2.write_text("---\nchapter: 998\nrealm: sim\n---\n\n护腕双槽并机\n", encoding="utf-8")
        findings2 = lint_markdown_files(world, [sample2], tmp_path)
        assert any(f.level == "ERR" and f.rule.startswith("L1-DEPRECATED") for f in findings2)


def test_armory_1to1_mirror_via_reference():
    """真实端 TG-37..65 通过 mirror_of 单源引用 items.yaml (IT-121..149) 继承名称与俗名，消除双写与冗余分文件。"""
    import re
    import yaml

    ent_dir = ROOT / "data" / "entities"
    assert not (ent_dir / "weapons.yaml").exists()
    assert not (ent_dir / "gear_weapons.yaml").exists()
    assert not (ent_dir / "scenario_items.yaml").exists()

    raw_gear = yaml.safe_load((ent_dir / "gear.yaml").read_text(encoding="utf-8"))
    mirrored_raw = [g for g in raw_gear if g.get("mirror_of")]
    assert len(mirrored_raw) == 29
    for g in mirrored_raw:
        assert "name" not in g and "diegetic_alias" not in g, f"{g['id']} should inherit name/alias via mirror_of"

    world = load_world(ROOT)
    matched_its: set[str] = set()
    for g in world.gear.values():
        if not g.mirror_of:
            continue
        it = world.items[g.mirror_of]
        assert g.name == it.name
        assert g.diegetic_alias == it.diegetic_alias
        m = re.search(r"(TG-\d+)", it.real_world_equivalent or "")
        assert m and m.group(1) == g.id, f"{it.id} real_world_equivalent mismatch with {g.id}"
        matched_its.add(it.id)
    assert len(matched_its) == 29


def test_v4_engine_bugfixes_and_topic_dossier(tmp_path):
    """Regression tests for graph.tier fallback, timeline deepcopy, dead-char prose mention, and dossier."""
    from engine.chapters import audit_chapters
    from engine.graph import build_context_pack, build_topic_dossier
    from engine.timeline import TimelineReplayer

    world = load_world(ROOT)
    # 1. Unmapped chapter without --pov must not crash on CharacterDoc.tier
    cp = build_context_pack(world, 9999, pov=None, root=ROOT)
    assert "未在" in cp and "陆沉" in cp

    # 2. TimelineReplayer.advance_to must return deep-copied snapshots
    replayer = TimelineReplayer(world)
    s1 = replayer.advance_to(1, include_settlement=False)
    s1_coins = s1.characters["CHR-LU-CHEN"].balances["hive_coin"]
    s2 = replayer.advance_to(100, include_settlement=True)
    assert s1.characters["CHR-LU-CHEN"].balances["hive_coin"] == s1_coins
    assert s1.characters["CHR-LU-CHEN"] is not s2.characters["CHR-LU-CHEN"]

    # 3. Mentioning a deceased character in prose (memories/dialogue) must NOT deadlock validation
    ch_dir = tmp_path / "story" / "chapters"
    ch_dir.mkdir(parents=True)
    # Qi Ji dies in Vol 3; mentioning him in prose at ch 1020 without listing in characters_present must pass
    (ch_dir / "ch_1020.md").write_text(
        "---\nchapter: 1020\ntitle: 尾声测试\nvolume: 3\nweek: W108\nrealm: real\n"
        "pov: CHR-LU-CHEN\nlocation: LOC-REAL-OUTPOST\ncharacters_present: [CHR-LU-CHEN]\n"
        "status: draft\n---\n\n陆沉想起祁霁留在检修道上的那张回执，沉默了三秒。\n",
        encoding="utf-8",
    )
    issues = audit_chapters(world, tmp_path)
    assert not any("祁霁" in x for x in issues), f"Dead-char prose mention should not fail: {issues}"

    # 4. Topic dossier aggregates cross-repo evidence
    dossier = build_topic_dossier(world, ROOT, "RN-011")
    assert "结构化 SSOT 定义" in dossier and "全仓文本命中" in dossier and "runes.yaml" in dossier


def test_tier3_rune_wear_rules_and_dual_realm_isolation():
    """Verify Tier-3 runes honor shutdown_floor=0.6, max_refurb_cycles=2, and dual-realm item/gear/rune isolation."""
    from engine.schema import EventEffect, RuneStateDelta, WorldEvent
    from engine.timeline import replay_until

    world = load_world(ROOT)
    test_world = world.model_copy(deep=True)
    test_world.events = [
        WorldEvent(
            id="EV-T3-WEAR",
            title="Tier-3 refurb and shutdown checks",
            volume=2,
            chapter_start=1,
            chapter_end=2,
            week="W30",
            realm="real",
            event_type="mission",
            participants=["CHR-LU-CHEN"],
            effects=[
                EventEffect(
                    character_id="CHR-LU-CHEN",
                    add_items=["IT-001"],
                    rune_changes=[
                        RuneStateDelta(rune_id="RN-011", action="acquire", integrity_after=0.55, refurb_channel="official"),
                        RuneStateDelta(rune_id="RN-011", action="repair", integrity_after=0.95, refurb_channel="official"),
                        RuneStateDelta(rune_id="RN-011", action="repair", integrity_after=0.95, refurb_channel="black"),
                        RuneStateDelta(rune_id="RN-011", action="repair", integrity_after=0.95, refurb_channel="official"),
                    ],
                )
            ],
        ),
        WorldEvent(
            id="EV-SIM-LEAK",
            title="Sim event illegally touching real gear",
            volume=2,
            chapter_start=3,
            chapter_end=4,
            week="W31",
            realm="sim",
            event_type="rest",
            participants=["CHR-LU-CHEN"],
            effects=[
                EventEffect(
                    character_id="CHR-LU-CHEN",
                    add_gear=["TG-01"],
                )
            ],
        ),
    ]

    snap = replay_until(test_world, 4)
    err_text = "\n".join(snap.causal_errors)
    assert "cannot acquire sim-only item IT-001" in err_text
    assert "cannot acquire real gear TG-01" in err_text
    assert "exceeded max refurb cycles (3 > 2)" in err_text
    inst = snap.characters["CHR-LU-CHEN"].runes["RN-011"][0]
    # 1.0 - 0.08 (official_t3) - 0.12 (black_t3) - 0.08 (official_t3) = 0.72
    assert abs(inst.efficiency - 0.72) < 1e-4

    # Verify truth_revealed_event FK check
    bad_world = world.model_copy(deep=True)
    first_f = next(iter(bad_world.foreshadowing.values()))
    first_f.truth_revealed_event = "EV-DOES-NOT-EXIST"
    fk_errs = bad_world.validate_references()
    assert any("unknown truth_revealed_event EV-DOES-NOT-EXIST" in e for e in fk_errs)


def test_v44_all_builds_sector_alignment_and_thermal_safety():
    """Every build's declared archetype sectors must be backed by matching runes, and high-heat element runes must pair with cooling."""
    from engine.rune_board import COOLING_RUNES, HIGH_HEAT_ELEMENT_RUNES, SECTOR_CHANNELS

    world = load_world(ROOT)
    assert len(world.builds) >= 40

    for b in world.builds.values():
        sim_runes = [x for x in (b.sim_loadout or []) if x.startswith("RN-")]
        real_runes = [x for x in (b.real_loadout or []) if x.startswith("RN-")]
        for label, rlist in (("sim_loadout", sim_runes), ("real_loadout", real_runes)):
            rset = set(rlist)
            if rset & HIGH_HEAT_ELEMENT_RUNES:
                assert rset & COOLING_RUNES, (
                    f"{b.id} ({b.name}) {label} contains high-heat element runes {sorted(rset & HIGH_HEAT_ELEMENT_RUNES)} "
                    f"without cooling rune ({sorted(COOLING_RUNES)})"
                )
        channels = {world.runes[r].channel for r in (sim_runes + real_runes) if r in world.runes}
        for sec in SECTOR_CHANNELS:
            if sec in (b.archetype or ""):
                assert sec in channels, (
                    f"{b.id} ({b.name}) archetype declares sector '{sec}' but loadouts have only {sorted(channels)}"
                )
