"""Unified CLI for Beehive World Engine: validate, compile, lint, and multi-source queries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile

from engine.compiler import compile_docs, sync_inline_refs, sync_outlines_from_trials
from engine.economy import evaluate_macro_steady_state
from engine.graph import (
    build_context_pack,
    character_dossier,
    foreshadow_radar,
    foreshadow_sweep,
    trace_entity,
)
from engine.lint import lint_markdown_files, scan_deprecated_terms
from engine.schema import ChapterDoc, WorldData, load_frontmatter_md, load_world
from engine.timeline import TimelineReplayer, replay_until


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def cmd_validate(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    errors = world.validate_references()

    latest_ch = max((ev.chapter_end for ev in world.events), default=0)
    snap = replay_until(world, latest_ch)
    errors.extend(snap.causal_errors)

    macro = evaluate_macro_steady_state(world.constants)
    if not macro.healthy:
        errors.append(f"Macro steady-state check failed: {macro}")

    if errors:
        print("VALIDATION FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print(
        f"VALIDATION PASSED: {len(world.decisions)} ADRs, "
        f"{len(world.characters)} core chars, {len(world.trials)} trials, "
        f"{len(world.events)} events, {len(world.all_entity_ids())} entities. "
        f"Macro power margin: +{macro.power_margin_gw} GW."
    )
    return 0


def cmd_compile(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    written = compile_docs(world, root)
    try:
        synced_outlines = sync_outlines_from_trials(world, root)
    except ValueError as exc:
        print(f"COMPILE FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"COMPILED {len(written)} docs:")
    for p in written:
        print(f"  - {p.relative_to(root)}")
    if synced_outlines:
        print(f"SYNCED {len(synced_outlines)} outlines from data/trials/:")
        for p in synced_outlines:
            print(f"  - {p.relative_to(root)}")
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    targets: list[Path] = []
    for raw in args.paths:
        p = (root / raw) if not Path(raw).is_absolute() else Path(raw)
        if p.is_dir():
            targets.extend(sorted(p.rglob("*.md")))
        else:
            targets.append(p)

    findings = lint_markdown_files(
        world, targets, root, strict_id_existence=args.strict_ids
    )
    errs = [f for f in findings if f.level == "ERR"]
    for f in findings:
        print(f"[{f.level}] {f.path}:{f.line} {f.rule} — {f.message}")

    print(f"LINT SUMMARY: {len(errs)} errors, {len(findings) - len(errs)} warnings.")
    return 1 if errs else 0


def cmd_query(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)

    if args.query_type == "snapshot":
        snap = replay_until(world, args.ch)
        if args.char:
            st = snap.characters.get(args.char)
            if st is None:
                print(f"ERROR: unknown character ID `{args.char}`", file=sys.stderr)
                return 1
            print(json.dumps(st.to_dict(chapter=args.ch), ensure_ascii=False, indent=2))
        else:
            print(
                json.dumps(
                    {cid: s.balances for cid, s in snap.characters.items()},
                    ensure_ascii=False,
                    indent=2,
                )
            )
    elif args.query_type == "trace":
        print(json.dumps(trace_entity(world, args.id), ensure_ascii=False, indent=2))
    elif args.query_type == "char":
        print(json.dumps(character_dossier(world, args.id), ensure_ascii=False, indent=2))
    elif args.query_type == "foreshadow":
        if args.sweep:
            print(json.dumps(foreshadow_sweep(world), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(foreshadow_radar(world, args.at_ch), ensure_ascii=False, indent=2))
    elif args.query_type == "context-pack":
        print(build_context_pack(world, args.ch, root=root, pov=args.pov))
    return 0


def cmd_simulate_board(args: argparse.Namespace) -> int:
    from engine.rune_board import HoneycombBoard, demo_triple_resonance_layout, simulate_board

    board = HoneycombBoard(side_len=args.side_len)
    placements = demo_triple_resonance_layout(group=args.group, board=board)
    res = simulate_board(placements, board)
    payload = {
        "side_len": board.side_len,
        "total_cells": board.total_cells,
        "per_zone_cells": len(board.center_cells),
        "group": args.group.upper(),
        "valid": res.valid,
        "errors": res.errors,
        "placed_count": len(placements),
        "activated_count": len(res.activated),
        "unpowered_count": len(res.unpowered),
        "terminal_boosted_count": len(res.terminal_boosted),
        "central_intakes_used": res.central_intakes_used,
        "resonances": res.resonances,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if res.valid and res.resonances else 1


def _audit_chapters(world: WorldData, root: Path) -> list[str]:
    """Validate Stage 4 chapters/ frontmatter, liveness, dual-realm isolation, and item ownership."""
    ch_dir = root / "chapters"
    if not ch_dir.exists():
        return []

    issues: list[str] = []
    known_chars = world.all_character_ids()
    known_locs = set(world.locations.keys())
    known_fs = set(world.foreshadowing.keys())
    known_items = (
        set(world.items.keys())
        | set(world.gear.keys())
        | set(world.runes.keys())
        | set(world.trial_temp_items.keys())
        | set(world.story_artifacts.keys())
        | set(world.skills.keys())
    )

    parsed: list[ChapterDoc] = []
    for cf in sorted(ch_dir.glob("ch_*.md")):
        try:
            fm, body = load_frontmatter_md(cf)
            parsed.append(ChapterDoc(**fm, body_md=body, source_path=cf.relative_to(root).as_posix()))
        except Exception as exc:
            issues.append(f"[CHAPTER-FM] {cf.relative_to(root).as_posix()}: {exc}")

    parsed.sort(key=lambda c: c.chapter)
    replayer = TimelineReplayer(world)
    for cdoc in parsed:
        if cdoc.pov and cdoc.pov not in known_chars:
            issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown pov {cdoc.pov}")
        if cdoc.location and cdoc.location not in known_locs:
            issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown location {cdoc.location}")
        elif cdoc.location:
            loc_obj = world.locations[cdoc.location]
            if cdoc.realm == "real" and loc_obj.realm != "real":
                issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: real-realm chapter uses non-real location {cdoc.location}")
            elif cdoc.realm in ("sim", "trial") and loc_obj.realm == "real":
                issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: {cdoc.realm}-realm chapter uses real location {cdoc.location}")

        # Entry snapshot (ch, 0) checks character liveness; settlement snapshot (ch, 1) allows same-chapter acquisitions.
        snap_entry = replayer.advance_to(cdoc.chapter, include_settlement=False)
        if cdoc.pov and cdoc.pov in snap_entry.characters and snap_entry.characters[cdoc.pov].status == "dead":
            issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: dead pov {cdoc.pov} at ch {cdoc.chapter}")
        for cid in cdoc.characters_present:
            if cid not in known_chars:
                issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown character {cid}")
            elif cid in snap_entry.characters and snap_entry.characters[cid].status == "dead":
                issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: dead character {cid} present at ch {cdoc.chapter}")

        for fid in cdoc.all_foreshadowing_ids():
            if fid not in known_fs:
                issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown foreshadowing {fid}")

        scene_chars = {c for c in ([cdoc.pov] + list(cdoc.characters_present)) if c and c in snap_entry.characters}
        held_items: set[str] = set()
        for cid in scene_chars:
            held_items.update(snap_entry.characters[cid].held_entity_ids())
            held_items.update(snap_entry.characters[cid].skills)
        snap_settle = replayer.advance_to(cdoc.chapter, include_settlement=True)
        for cid in scene_chars:
            held_items.update(snap_settle.characters[cid].held_entity_ids())
            held_items.update(snap_settle.characters[cid].skills)

        for iid in cdoc.items_used:
            if iid not in known_items:
                issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown item/gear/rune {iid}")
            elif cdoc.realm == "real" and iid.startswith(("IT-", "TTI-", "SK-")):
                issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: sim-only entity {iid} used in real-realm chapter")
            elif cdoc.realm in ("sim", "trial") and iid.startswith("TG-"):
                issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: real gear {iid} used in {cdoc.realm}-realm chapter")
            elif iid not in held_items:
                issues.append(f"[CHAPTER-CAUSAL] {cdoc.source_path}: {iid} not held by any present/pov character at ch {cdoc.chapter}")
    return issues


def cmd_audit_sync(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    issues: list[str] = []

    # 1. Check SSOT blocking deprecated terms via shared lint helper
    scan_paths: list[Path] = []
    for folder in ("data/characters", "data/entities", "data/events", "data/trials", "data/lore", "outlines", "chapters"):
        p_dir = root / folder
        if p_dir.exists():
            scan_paths.extend(
                sorted(f for f in p_dir.rglob("*") if f.is_file() and f.suffix in (".md", ".yaml", ".yml"))
            )
    for finding in scan_deprecated_terms(world, scan_paths, root, err_only=True):
        issues.append(f"[DRIFT] {finding.path}:{finding.line}: {finding.message}")

    # 2. Check Stage 4 chapters/ frontmatter & causal sync
    issues.extend(_audit_chapters(world, root))

    # 3. Verify compiled docs/ are 100% fresh via temp compile diff
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_docs = Path(tmpdir) / "docs"
        compile_docs(world, Path(tmpdir))
        real_docs = root / "docs"
        for gen_file in sorted(tmp_docs.rglob("*.md")):
            rel = gen_file.relative_to(tmp_docs)
            target = real_docs / rel
            if not target.exists():
                issues.append(f"[DOCS-SYNC] missing compiled file docs/{rel.as_posix()}")
            elif target.read_text(encoding="utf-8") != gen_file.read_text(encoding="utf-8"):
                issues.append(f"[DOCS-SYNC] stale compiled file docs/{rel.as_posix()} (run `beehive compile`)")

    # 4. Inline SSOT ref macro check (stale or unresolved)
    stale_refs, ref_errors = sync_inline_refs(world, root, check_only=True)
    for err in ref_errors:
        issues.append(f"[INLINE-REF] {err}")
    for sp in stale_refs:
        issues.append(f"[INLINE-REF-STALE] {sp.relative_to(root).as_posix()} (run `beehive compile`)")

    # 5. Verify auto-generated trial blocks in outlines/ are 100% in sync with data/trials/
    stale_ref_set = set(stale_refs)
    stale_outlines = [op for op in sync_outlines_from_trials(world, root, check_only=True) if op not in stale_ref_set]
    for op in stale_outlines:
        issues.append(f"[OUTLINE-SYNC] stale auto-generated trial block in {op.relative_to(root).as_posix()} (run `beehive compile`)")

    # 6. SSOT required_in_events locations must be referenced by at least one event
    used_locs = {ev.location_id for ev in world.events if ev.location_id}
    for loc in world.locations.values():
        if loc.required_in_events and loc.id not in used_locs:
            issues.append(f"[UNREFERENCED-LOC] required location {loc.id} ({loc.name}) is not bound to any event")

    if issues:
        print(f"AUDIT-SYNC FAILED ({len(issues)} issues):")
        for item in issues:
            print(f"  - {item}")
        return 1
    print("AUDIT-SYNC PASSED: 0 cross-source drift issues across data/, outlines/, chapters/, and docs/.")
    return 0


def cmd_pacing(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    vol_ranges = world.volume_ranges()
    total_ch = vol_ranges[3][1]

    ch_map: dict[int, list[str]] = {c: [] for c in range(1, total_ch + 1)}
    for ev in world.events:
        for c in range(max(1, ev.chapter_start), min(total_ch, ev.chapter_end) + 1):
            ch_map[c].append(ev.event_type)

    overlaps = [c for c, types in ch_map.items() if len(types) > 1]
    report: dict[str, object] = {"total_chapters": total_ch, "overlap_chapters": len(overlaps), "volumes": {}}
    for vol_num, (start, end) in vol_ranges.items():
        counts: dict[str, int] = {}
        gaps: list[int] = []
        longest_non_action = 0
        cur_non_action = 0
        for c in range(start, end + 1):
            types = ch_map[c]
            if not types:
                gaps.append(c)
                cur_non_action += 1
            else:
                t = types[0]
                counts[t] = counts.get(t, 0) + 1
                if t in ("trial", "mission"):
                    cur_non_action = 0
                else:
                    cur_non_action += 1
            if cur_non_action > longest_non_action:
                longest_non_action = cur_non_action
        span = end - start + 1
        report["volumes"][f"vol{vol_num}"] = {
            "range": f"{start}-{end}",
            "chapters": span,
            "coverage_pct": round((span - len(gaps)) / span * 100, 1),
            "gap_count": len(gaps),
            "by_type": counts,
            "longest_non_action_span": longest_non_action,
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if overlaps else 0


def cmd_chapter_new(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    ch = args.ch
    out_path = root / "chapters" / f"ch_{ch:04d}.md"
    if out_path.exists() and not args.force:
        print(f"ERROR: {out_path.relative_to(root)} already exists (pass --force to overwrite).")
        return 1

    active_events = [ev for ev in world.events if ev.chapter_start <= ch <= ev.chapter_end]
    vol = world.volume_for_chapter(ch)

    ev = active_events[0] if active_events else None
    week = ev.week if ev else ""
    realm = ev.realm if ev else "sim"
    loc = ev.location_id if (ev and ev.location_id) else ("LOC-SIM-TAIHU" if vol == 1 else "")
    chars = list(ev.participants) if ev else ["CHR-LU-CHEN"]
    radar = list(dict.fromkeys(a["id"] for a in foreshadow_radar(world, ch) if a["level"] in ("DUE_SOON", "OVERDUE")))
    title = args.title or (f"{ev.title}（第 {ch} 章）" if ev else f"第 {ch} 章草稿")

    content = (
        "---\n"
        f"chapter: {ch}\n"
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        f"volume: {vol}\n"
        f"week: {week}\n"
        f"realm: {realm}\n"
        f"pov: {args.pov}\n"
        f"location: {loc}\n"
        f"characters_present: [{', '.join(chars)}]\n"
        f"foreshadowing_touched: [{', '.join(radar)}]\n"
        "items_used: []\n"
        'summary: ""\n'
        'cliffhanger: ""\n'
        "status: template\n"
        "---\n\n"
        f"<!-- 运行 `beehive query context-pack --ch {ch} --pov {args.pov}` 获取本章写作简报 -->\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    print(f"CREATED {out_path.relative_to(root)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="beehive", description="Beehive World Engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate schema, foreign keys, replay causality, and macro steady state")
    p_val.set_defaults(func=cmd_validate)

    p_comp = sub.add_parser("compile", help="Compile data/ into read-only docs/ and sync layered trial blocks to outlines/")
    p_comp.set_defaults(func=cmd_compile)

    p_lint = sub.add_parser("lint", help="Lint Markdown files against glossary, diegetic rules, and IDs")
    p_lint.add_argument("paths", nargs="+", help="Markdown files or directories to lint")
    p_lint.add_argument("--strict-ids", action="store_true", help="Fail on unregistered entity IDs")
    p_lint.set_defaults(func=cmd_lint)

    p_q = sub.add_parser("query", help="Multi-source graph queries & Stage 4 context-pack")
    q_sub = p_q.add_subparsers(dest="query_type", required=True)

    q_snap = q_sub.add_parser("snapshot", help="Replay state snapshot at chapter")
    q_snap.add_argument("--ch", type=int, required=True)
    q_snap.add_argument("--char", type=str, default=None)
    q_snap.set_defaults(func=cmd_query)

    q_tr = q_sub.add_parser("trace", help="Trace entity across all events & builds")
    q_tr.add_argument("--id", type=str, required=True)
    q_tr.set_defaults(func=cmd_query)

    q_ch = q_sub.add_parser("char", help="Aggregate full character dossier")
    q_ch.add_argument("--id", type=str, required=True)
    q_ch.set_defaults(func=cmd_query)

    q_fs = q_sub.add_parser("foreshadow", help="Foreshadowing SLA radar")
    q_fs.add_argument("--at-ch", type=int, default=1)
    q_fs.add_argument("--sweep", action="store_true", help="Sweep key chapters for full-book SLA radar")
    q_fs.set_defaults(func=cmd_query)

    q_cp = q_sub.add_parser("context-pack", help="Generate Spoiler-Free Chapter Writing Brief")
    q_cp.add_argument("--ch", type=int, required=True)
    q_cp.add_argument("--pov", type=str, default=None, help="Filter character beliefs to POV character ID")
    q_cp.set_defaults(func=cmd_query)

    p_sim = sub.add_parser("simulate-board", help="Simulate L=3 7-zone honeycomb rune board triple resonance")
    p_sim.add_argument("--group", choices=["A", "B", "a", "b"], default="A")
    p_sim.add_argument("--side-len", type=int, default=3)
    p_sim.set_defaults(func=cmd_simulate_board)

    p_sync = sub.add_parser("audit-sync", help="Cross-source SSOT sync check across data/, outlines/, chapters/, docs/")
    p_sync.set_defaults(func=cmd_audit_sync)

    p_pace = sub.add_parser("pacing", help="Report per-volume chapter coverage, event-type pacing shares, and non-action spans")
    p_pace.set_defaults(func=cmd_pacing)

    p_ch = sub.add_parser("chapter", help="Stage 4 chapter drafting scaffold")
    ch_sub = p_ch.add_subparsers(dest="chapter_cmd", required=True)
    ch_new = ch_sub.add_parser("new", help="Scaffold chapters/ch_NNNN.md prefilled from SSOT events")
    ch_new.add_argument("--ch", type=int, required=True)
    ch_new.add_argument("--pov", type=str, default="CHR-LU-CHEN")
    ch_new.add_argument("--title", type=str, default="")
    ch_new.add_argument("--force", action="store_true")
    ch_new.set_defaults(func=cmd_chapter_new)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
