"""Lightweight structural invariants for Beehive World Engine.

Design philosophy (anti-over-engineering):
- Only assert true world-breaking structural/logical invariants.
- Never hardcode brittle plot snapshots, character balances, or exact prose strings.
"""

from pathlib import Path
import re
import shlex

import pytest
import yaml
from pydantic import ValidationError

from tools.engine.chapters import audit_chapters
from tools.engine.cli import build_parser
from tools.engine.compiler import render_docs
from tools.engine.graph import build_context_pack, build_topic_dossier, foreshadow_radar
from tools.engine.lint import ID_REF_RE, lint_markdown_files
from tools.engine.loader import load_frontmatter_md
from tools.engine.models import (
    RUNE_CHANNELS,
    ChapterDoc,
    CurrencyDelta,
    EventEffect,
    Foreshadowing,
    Rune,
    RuneStateDelta,
    WorldEvent,
)
from tools.engine.timeline import TimelineReplayer, replay_until
from tools.engine.validators import (
    calc_rune_lifecycle_prices,
    evaluate_macro_steady_state,
    validate_world,
)

ROOT = Path(__file__).resolve().parents[3]


def test_schema_and_foreign_keys_valid(world):
    """All YAML / pure prose files parse cleanly and have zero dangling ID references."""
    errors = [d for d in validate_world(world) if d.level == "ERR"]
    assert errors == [], f"Foreign key / schema errors: {[e.format() for e in errors]}"


def test_three_ledgers_strictly_isolated(world):
    """ADR-003: Zero cross-ledger conversion between energy_point and hive_coin."""
    econ = world.constants["economy"]
    assert econ.get("three_ledgers_isolated") is True
    assert "energy_to_hive_rate" not in econ
    assert "monthly_energy_to_hive_cap" not in econ


def test_no_singleton_runes_and_no_secondhand_inversion(world):
    """ADR-001: No unique singleton runes; actual & formula refurb/black-market landed < new price."""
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


def test_macro_power_solvent(world):
    """Macro energy supply must exceed total Hive consumption."""
    report = evaluate_macro_steady_state(world.constants)
    assert report.total_supply_gw > report.total_consumption_gw
    assert report.healthy is True


def test_event_replay_causality_and_two_phase_timing(world):
    """Full timeline replay must have zero causal errors, and settlement effects must not fire before chapter_end."""
    max_ch = max(ev.chapter_end for ev in world.events)
    snap = replay_until(world, until_ch=max_ch)
    assert snap.causal_errors == [], f"Timeline causal errors: {snap.causal_errors}"

    multi_ch_ev = next(
        (ev for ev in world.events if ev.chapter_end > ev.chapter_start and ev.effects),
        None,
    )
    if multi_ch_ev is not None:
        mid_snap = replay_until(world, until_ch=multi_ch_ev.chapter_start, include_settlement_at_until=False)
        end_snap = replay_until(world, until_ch=multi_ch_ev.chapter_end, include_settlement_at_until=True)
        assert mid_snap.causal_errors == []
        assert end_snap.causal_errors == []


def test_spoiler_free_context_pack_mechanism(world):
    """Any foreshadowing with truth_revealed_ch > chapter must NEVER leak its truth_author_only into context_pack."""
    ev_map = world.events_by_id()
    f = next(
        (
            fs
            for fs in world.foreshadowing.values()
            if (fs.resolve_truth_revealed_ch(ev_map) or 9999) > fs.resolve_planted_ch(ev_map) + 5
            and len(fs.truth_author_only) >= 12
        ),
        None,
    )
    assert f is not None
    planted = f.resolve_planted_ch(ev_map)
    pack = build_context_pack(world, chapter=planted + 1, root=ROOT)
    assert f.truth_author_only not in pack
    assert f.id in pack


def test_adr_never_injected_into_context_pack(world):
    """Author-only ADRs must never leak into Stage 4 writing context packs."""
    pack = build_context_pack(world, chapter=1, root=ROOT)
    for adr_id in world.decisions:
        assert adr_id not in pack


def test_context_pack_pov_filter_and_no_ongoing_spoiler(world):
    """Ongoing event outcome summary must not leak into context_pack, and --pov must filter beliefs."""
    ev_with_summary = next((ev for ev in world.events if len(ev.summary) >= 15), None)
    assert ev_with_summary is not None
    pack = build_context_pack(world, chapter=ev_with_summary.chapter_start, pov="CHR-LU-CHEN", root=ROOT)
    assert ev_with_summary.summary not in pack
    assert "POV `CHR-LU-CHEN`" in pack


def test_builds_dual_realm_separation_and_no_artifacts(world):
    """Builds must strictly separate sim_loadout and real_loadout, and never place plot artifacts in real_loadout."""
    for b in world.builds.values():
        for eid in b.real_loadout:
            assert not eid.startswith(("IT-", "TTI-", "SK-")), f"Sim entity {eid} leaked into {b.id}.real_loadout"
            art = world.story_artifacts.get(eid)
            if art is not None:
                assert art.realm in ("real", "dual"), f"Sim-only artifact {eid} leaked into {b.id}.real_loadout"


def test_lu_chen_self_owned_rune_stock_by_ch844(world):
    """User rule #7: Lu Chen self-acquires 21+ physical rune plates (incl. multi-instance) by Ch 844 without borrowing."""
    snap = replay_until(world, until_ch=next(e.chapter_end for e in world.events if e.id == "EV-V3-002"))
    assert snap.causal_errors == []
    lc = snap.characters["CHR-LU-CHEN"]
    assert lc.total_active_runes() >= 21, f"Expected >=21 active runes, got {lc.total_active_runes()}"
    assert len(lc.active_rune_instances("RN-002")) >= 2
    assert len(lc.active_rune_instances("RN-014")) >= 2
    assert len(lc.active_rune_instances("RN-023")) >= 2
    for high_id in ("RN-011", "RN-022", "RN-033"):
        assert len(lc.active_rune_instances(high_id)) >= 1


def test_render_docs_pure_in_memory_and_reader_outlines(world):
    """Compiler renders all dist/ views and dist/reader/ outlines purely in memory with zero source mutation."""
    docs = render_docs(world, ROOT)
    assert "00-INDEX.md" in docs
    assert "01-BASELINE-CARD.md" in docs
    assert "catalog/trials.md" in docs
    assert "overview/outline-toc.md" in docs
    reader_keys = [k for k in docs if k.startswith("reader/")]
    assert len(reader_keys) >= 4, f"Expected assembled reader outlines, got {reader_keys}"
    # Every trial's hydrated chapter range must appear in catalog/trials.md
    for t in world.trials.values():
        assert f"`{t.id}`" in docs["catalog/trials.md"]


def test_scenario_derived_items_zero_shop_price(world):
    """Scenario-derived special items (IT-200+) are trial drops and must never carry a shop price."""
    special_items = [it for it in world.items.values() if int(it.id.split("-")[1]) >= 200]
    assert len(special_items) >= 4
    for it in special_items:
        assert it.price_hive_coin == 0, f"Special item {it.id} should have price_hive_coin == 0"


def test_pacing_full_chapter_coverage_zero_gaps(world):
    """All chapters 1..total_chapters must be covered without gaps or overlaps."""
    total_ch = int(world.constants["timeline"]["total_chapters"])
    covered: set[int] = set()
    for ev in world.events:
        for c in range(ev.chapter_start, ev.chapter_end + 1):
            assert c not in covered, f"Overlap at chapter {c} ({ev.id})"
            covered.add(c)
    missing = set(range(1, total_ch + 1)) - covered
    assert not missing, f"Uncovered chapters: {sorted(missing)[:10]}"


def test_foreshadow_overdue_reachable(world):
    """Open foreshadowing threads (resolved_ch=None) must surface OVERDUE past target_payoff_ch."""
    total_ch = int(world.constants["timeline"]["total_chapters"])
    alerts_late = foreshadow_radar(world, at_ch=total_ch)
    assert any(a["level"] == "OVERDUE" for a in alerts_late)


def test_required_locations_bound_and_trials_event_bound(world):
    """Required locations must bind to events, and every trial must hydrate its chapter range from event_id."""
    ev_map = world.events_by_id()
    used_locs = {ev.location_id for ev in world.events if ev.location_id}
    req_locs = [loc for loc in world.locations.values() if loc.required_in_events]
    assert len(req_locs) >= 1
    for loc in req_locs:
        assert loc.id in used_locs, f"Required location {loc.id} is not bound to any event"

    for t in world.trials.values():
        assert t.event_id and t.event_id in ev_map
        ev = ev_map[t.event_id]
        assert t.chapter_start == ev.chapter_start
        assert t.chapter_end == ev.chapter_end


def test_chapter_doc_and_enriched_context_pack(world):
    """ChapterDoc parses chapters/ch_0001.md cleanly and context-pack injects location constraints."""
    fm, body = load_frontmatter_md(ROOT / "manuscript" / "chapters" / "ch_0001.md")
    cdoc = ChapterDoc(**fm, body_md=body, source_path="manuscript/chapters/ch_0001.md")
    assert cdoc.chapter == 1
    assert cdoc.pov in world.all_character_ids()

    pack = build_context_pack(world, chapter=1, pov="CHR-LU-CHEN", root=ROOT)
    assert "场景物理与社会硬约束" in pack


def test_timeline_replayer_cooldown_isolation_and_refurb_lifecycle(world):
    """Verify participant-only cooldown ticks, realm ledger isolation, medical_debt >= 0, and refurb limits."""
    replayer = TimelineReplayer(world)
    for ch in (1, 100, 205, 500, 704, 1024):
        s_inc = replayer.advance_to(ch, include_settlement=True)
        s_full = replay_until(world, ch, include_settlement_at_until=True)
        assert s_inc.characters["CHR-LU-CHEN"].balances == s_full.characters["CHR-LU-CHEN"].balances
        assert s_inc.causal_errors == s_full.causal_errors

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
    assert snap_after_other.characters["CHR-LU-CHEN"].sim_card_cooldown == 2
    snap_end = replay_until(test_world, 6)
    err_text = "\n".join(snap_end.causal_errors)
    assert "Ledger isolation error" in err_text
    assert "medical_debt < 0" in err_text
    assert "exceeded max refurb cycles" in err_text


def test_lint_honors_err_severity_and_real_realm_sim_aliases(world, tmp_path):
    """Verify lint elevates severity: err deprecated terms to ERR and catches sim item aliases in real chapters."""
    ch_dir = tmp_path / "manuscript" / "chapters"
    ch_dir.mkdir(parents=True)
    sample = ch_dir / "ch_0999.md"
    sample_item = next(
        it for it in world.items.values() if it.diegetic_alias and len(it.diegetic_alias) >= 3
    )
    sample.write_text(
        f"---\nchapter: 999\nrealm: real\n---\n\n他在荒野掏出了{sample_item.diegetic_alias}，换算1币等于1点。\n",
        encoding="utf-8",
    )
    findings = lint_markdown_files(world, [sample], tmp_path, strict_id_existence=True)
    assert any(f.code == "L1-REAL-REALM-SIM-ITEM" for f in findings)

    err_dep = next((d for d in world.glossary.deprecated_terms if d.severity == "err"), None)
    if err_dep:
        sample2 = ch_dir / "ch_0998.md"
        sample2.write_text("---\nchapter: 998\nrealm: sim\n---\n\n护腕双槽并机\n", encoding="utf-8")
        findings2 = lint_markdown_files(world, [sample2], tmp_path)
        assert any(f.level == "ERR" and f.code.startswith("L1-DEPRECATED") for f in findings2)


def test_anti_drift_gates_catch_residue_bare_ch_and_foreshadow_order(world, tmp_path):
    """Anti-false-green gates must catch legacy macro residue (ERR), bare chapter numbers, and V4.x footnotes."""
    outline_dir = tmp_path / "manuscript" / "outlines"
    outline_dir.mkdir(parents=True)
    sample = outline_dir / "01-test.md"
    sample.write_text(
        "# 试炼测试\n\n"
        "<!-- AUTO-GEN:MASTER-TRIALS-TABLE:START -->\n"
        "旧版第 12–16 章试炼，V4.2 已修正。\n",
        encoding="utf-8",
    )
    diags = lint_markdown_files(world, [sample], tmp_path, strict_anti_drift=False)
    codes = {(d.level, d.code) for d in diags}
    assert ("ERR", "ANTI-DRIFT-RESIDUE") in codes
    assert ("WARN", "ANTI-DRIFT-BARE-CH") in codes
    assert ("WARN", "ANTI-DRIFT-PATCH-NOTE") in codes

    strict_diags = lint_markdown_files(world, [sample], tmp_path, strict_anti_drift=True)
    strict_codes = {(d.level, d.code) for d in strict_diags}
    assert ("ERR", "ANTI-DRIFT-BARE-CH") in strict_codes
    assert ("ERR", "ANTI-DRIFT-PATCH-NOTE") in strict_codes

    # Foreshadowing temporal inversion gate
    bad_world = world.model_copy(deep=True)
    f0 = next(iter(bad_world.foreshadowing.values()))
    f0.planted_event = None
    f0.payoff_event = None
    f0.planted_ch = 500
    f0.target_payoff_ch = 400
    fs_diags = validate_world(bad_world, strict_foreshadow_order=True)
    assert any(d.level == "ERR" and d.code == "FS-TIME-INVERSION" for d in fs_diags)


def test_armory_1to1_mirror_via_reference(world):
    """真实端 TG-37..65 通过 mirror_of 单源引用 items.yaml (IT-121..149) 继承名称与俗名，消除双写与冗余分文件。"""
    ent_dir = ROOT / "canon" / "entities"
    assert not (ent_dir / "weapons.yaml").exists()
    assert not (ent_dir / "gear_weapons.yaml").exists()
    assert not (ent_dir / "scenario_items.yaml").exists()

    raw_gear = yaml.safe_load((ent_dir / "gear.yaml").read_text(encoding="utf-8"))
    mirrored_raw = [g for g in raw_gear if g.get("mirror_of")]
    assert len(mirrored_raw) == 29
    for g in mirrored_raw:
        assert "name" not in g and "diegetic_alias" not in g, f"{g['id']} should inherit name/alias via mirror_of"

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


def test_v4_engine_bugfixes_and_topic_dossier(world, tmp_path):
    """Regression tests for graph.tier fallback, timeline deepcopy, dead-char prose mention, and dossier."""
    cp = build_context_pack(world, 9999, pov=None, root=ROOT)
    assert "未在" in cp and "陆沉" in cp

    replayer = TimelineReplayer(world)
    s1 = replayer.advance_to(1, include_settlement=False)
    s1_coins = s1.characters["CHR-LU-CHEN"].balances["hive_coin"]
    s2 = replayer.advance_to(100, include_settlement=True)
    assert s1.characters["CHR-LU-CHEN"].balances["hive_coin"] == s1_coins
    assert s1.characters["CHR-LU-CHEN"] is not s2.characters["CHR-LU-CHEN"]

    ch_dir = tmp_path / "manuscript" / "chapters"
    ch_dir.mkdir(parents=True)
    (ch_dir / "ch_1020.md").write_text(
        "---\nchapter: 1020\ntitle: 尾声测试\nvolume: 3\nweek: W108\nrealm: real\n"
        "pov: CHR-LU-CHEN\nlocation: LOC-REAL-OUTPOST\ncharacters_present: [CHR-LU-CHEN]\n"
        "status: draft\n---\n\n陆沉想起祁霁留在检修道上的那张回执，沉默了三秒。\n",
        encoding="utf-8",
    )
    issues = audit_chapters(world, tmp_path)
    assert not any("祁霁" in x.message for x in issues), f"Dead-char prose mention should not fail: {issues}"

    dossier = build_topic_dossier(world, ROOT, "RN-011")
    assert "结构化 SSOT 定义" in dossier and "全仓文本命中" in dossier and "runes.yaml" in dossier


def test_tier3_rune_wear_rules_and_dual_realm_isolation(world):
    """Verify Tier-3 runes honor shutdown_floor=0.6, max_refurb_cycles=2, and dual-realm item/gear/rune isolation."""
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
        WorldEvent(
            id="EV-TRIAL-DESTROY",
            title="Trial overclock destruction permanently consumes rune",
            volume=2,
            chapter_start=5,
            chapter_end=6,
            week="W32",
            realm="trial",
            event_type="trial",
            participants=["CHR-LU-CHEN"],
            effects=[
                EventEffect(
                    character_id="CHR-LU-CHEN",
                    rune_changes=[
                        RuneStateDelta(rune_id="RN-011", action="destroy", integrity_after=0.0),
                    ],
                )
            ],
        ),
    ]

    snap = replay_until(test_world, 6)
    err_text = "\n".join(snap.causal_errors)
    assert "IT-001" in err_text
    assert "TG-01" in err_text
    assert "exceeded max refurb cycles (3 > 2)" in err_text
    assert "EV-TRIAL-DESTROY" not in err_text
    inst = snap.characters["CHR-LU-CHEN"].runes["RN-011"][0]
    assert abs(inst.efficiency - 0.72) < 1e-4
    assert inst.status == "destroyed"

    bad_world = world.model_copy(deep=True)
    first_f = next(iter(bad_world.foreshadowing.values()))
    first_f.truth_revealed_event = "EV-DOES-NOT-EXIST"
    fk_errs = [d.message for d in validate_world(bad_world) if d.level == "ERR"]
    assert any("unknown truth_revealed_event EV-DOES-NOT-EXIST" in e for e in fk_errs)


def test_v44_all_builds_sector_alignment_and_thermal_safety(world):
    """Every build's declared archetype sectors must be backed by matching runes, and high-heat element runes must pair with cooling."""
    assert len(world.builds) >= 40
    high_heat_runes = {rid for rid, r in world.runes.items() if r.heat_load == "high"}
    cooling_runes = {rid for rid, r in world.runes.items() if r.is_cooling}
    assert high_heat_runes and cooling_runes

    for b in world.builds.values():
        sim_runes = [x for x in (b.sim_loadout or []) if x.startswith("RN-")]
        real_runes = [x for x in (b.real_loadout or []) if x.startswith("RN-")]
        for label, rlist in (("sim_loadout", sim_runes), ("real_loadout", real_runes)):
            rset = set(rlist)
            if rset & high_heat_runes:
                assert rset & cooling_runes, (
                    f"{b.id} ({b.name}) {label} contains high-heat element runes {sorted(rset & high_heat_runes)} "
                    f"without cooling rune ({sorted(cooling_runes)})"
                )
        channels = {world.runes[r].channel for r in (sim_runes + real_runes) if r in world.runes}
        for sec in RUNE_CHANNELS:
            if sec in (b.archetype or ""):
                assert sec in channels, (
                    f"{b.id} ({b.name}) archetype declares sector '{sec}' but loadouts have only {sorted(channels)}"
                )


def test_ssot_runes_and_chinese_lint_and_foreshadow_radar(world):
    """Core SSOT invariants moved out of sim suite: rune patterns, Chinese ID lint, foreshadow radar."""
    for rid in ("RN-011", "RN-022", "RN-033", "RN-044", "RN-055", "RN-066"):
        assert world.runes[rid].grade == "高等"
        assert world.runes[rid].port_pattern == "均"
    assert ID_REF_RE.findall("“把IT-001递给我”") == ["IT-001"]
    assert ID_REF_RE.findall("他拿出IT-999和BLD-LU-01看了一眼") == ["IT-999", "BLD-LU-01"]
    overdue_ids = {
        a["id"]
        for a in foreshadow_radar(world, max(ev.chapter_end for ev in world.events))
        if a["level"] == "OVERDUE"
    }
    assert "F-SYS-0" in overdue_ids and "F-7-16" not in overdue_ids


def test_rune_computed_fields_and_ssot_derivation(world):
    """Verify runes.yaml stores no redundant tier/io_spec and computes them dynamically."""
    assert len(world.runes) == 69
    raw_runes = yaml.safe_load((ROOT / "canon" / "entities" / "runes.yaml").read_text(encoding="utf-8"))
    assert len(raw_runes) == 69
    for entry in raw_runes:
        assert "tier" not in entry
        assert "io_spec" not in entry
        assert "grade" in entry

    expected_map = {
        "初等": ("R1", "1进1出"),
        "中等": ("R2", "2进2出"),
        "高等": ("R3", "3进0出"),
    }
    for r in world.runes.values():
        exp_tier, exp_io = expected_map[r.grade]
        assert r.tier == exp_tier
        assert r.io_spec == exp_io
        dumped = r.model_dump()
        assert dumped["tier"] == exp_tier
        assert dumped["io_spec"] == exp_io

    with pytest.raises(AttributeError):
        world.runes["RN-011"].tier = "R1"  # type: ignore[misc]

    with pytest.raises(ValidationError):
        Rune(
            id="RN-BAD",
            name="非法构型",
            diegetic_alias="非法构型",
            grade="高等",
            channel="精神",
            port_pattern="邻",
            manufacturing_source="queen_fab",
        )


def test_foreshadowing_event_id_dynamic_resolution_and_integrity(world):
    """Verify foreshadowing event_id dynamic resolution and dangling-reference checks."""
    ev_map = world.events_by_id()
    f_714 = world.foreshadowing["F-7-14"]
    assert f_714.planted_event == "EV-V3-003A"
    assert f_714.payoff_event == "EV-V3-005"
    assert f_714.resolve_planted_ch(ev_map) == ev_map["EV-V3-003A"].chapter_start
    assert f_714.resolve_payoff_ch(ev_map) == ev_map["EV-V3-005"].chapter_end

    shifted_ev_a = ev_map["EV-V3-003A"].model_copy(update={"chapter_start": 850, "chapter_end": 870})
    shifted_ev_b = ev_map["EV-V3-003B"].model_copy(update={"chapter_start": 900, "chapter_end": 940})
    shifted_map = {**ev_map, "EV-V3-003A": shifted_ev_a, "EV-V3-003B": shifted_ev_b}
    assert f_714.resolve_planted_ch(shifted_map) == 850
    assert world.foreshadowing["F-7-13"].resolve_payoff_ch(shifted_map) == 940

    f_702 = world.foreshadowing["F-7-2"]
    assert f_702.planted_event is None
    assert f_702.resolve_planted_ch(ev_map) == 68

    bad_fs = Foreshadowing(
        id="F-BAD-REF",
        title="悬空事件测试",
        evidence_tier="E1",
        planted_event="EV-DOES-NOT-EXIST",
        payoff_event="EV-ALSO-MISSING",
        truth_author_only="test",
    )
    bad_world = world.model_copy(update={"foreshadowing": {**world.foreshadowing, bad_fs.id: bad_fs}})
    errs = [d.message for d in validate_world(bad_world) if d.level == "ERR"]
    assert any("EV-DOES-NOT-EXIST" in e for e in errs)
    assert any("EV-ALSO-MISSING" in e for e in errs)


def test_v43a_all_runes_have_capabilities_and_signature_skills_loaded(world):
    """Verify six-sector capability fields, Element runes, and SK-SIG-01..06."""
    assert len(world.runes) == 69
    for r in world.runes.values():
        assert r.granted_capability.strip(), f"{r.id} missing granted_capability"
        assert r.eci_weight > 0.0, f"{r.id} must have positive eci_weight"

    assert world.runes["RN-056"].heat_load == "high"
    assert world.runes["RN-059"].is_cooling is True
    assert world.runes["RN-CUSTOM-02"].is_cooling is True

    for i in range(1, 7):
        sid = f"SK-SIG-0{i}"
        assert sid in world.skills, f"Missing signature skill {sid}"
        assert world.skills[sid].price_hive_coin == 0


def test_cli_docs_reflect_real_parser():
    """Anti-drift gate: every CLI command documented in README.md and docs/WRITING_GUIDE.md must parse cleanly."""
    parser = build_parser()
    cmd_re = re.compile(r"(?:^|\s|`)(?:beehive|python3 -m tools\.engine\.cli)\s+([^\n`|&]+)")
    doc_paths = [ROOT / "README.md", ROOT / "docs" / "WORKFLOW.md"]
    checked = 0
    for dp in doc_paths:
        text = dp.read_text(encoding="utf-8")
        for m in cmd_re.finditer(text):
            raw_args = m.group(1).strip()
            if not raw_args or raw_args.startswith("#"):
                continue
            tokens = shlex.split(raw_args)
            try:
                parser.parse_args(tokens)
            except SystemExit as exc:
                pytest.fail(f"Broken CLI command in {dp.name}: `{m.group(0).strip()}` (exit {exc.code})")
            checked += 1
    assert checked >= 10, f"Expected >=10 documented CLI commands checked, got {checked}"
