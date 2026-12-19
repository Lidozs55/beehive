"""Orthogonal 5-command CLI for Beehive World Engine: check, build, query, chapter, sim."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from engine.chapters import audit_chapters
from engine.compiler import build_docs
from engine.graph import (
    build_context_pack,
    build_topic_dossier,
    character_dossier,
    foreshadow_radar,
    foreshadow_sweep,
    trace_entity,
)
from engine.lint import lint_markdown_files, scan_deprecated_terms
from engine.loader import load_world
from engine.models import WorldData
from engine.paths import AUDIT_SCAN_DIRS, WRITING_GUIDE_REL, chapters_dir
from engine.timeline import replay_until
from engine.validators import Diagnostic, evaluate_macro_steady_state, validate_world


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _collect_check_files(root: Path, raw_paths: list[str] | None) -> tuple[list[Path], list[Path]]:
    """Return (md_files, yaml_files) to lint."""
    md_files: list[Path] = []
    yaml_files: list[Path] = []
    if raw_paths:
        for raw in raw_paths:
            p = (root / raw) if not Path(raw).is_absolute() else Path(raw)
            if p.is_dir():
                md_files.extend(sorted(p.rglob("*.md")))
                yaml_files.extend(sorted(p.rglob("*.yaml")))
                yaml_files.extend(sorted(p.rglob("*.yml")))
            elif p.is_file():
                if p.suffix == ".md":
                    md_files.append(p)
                elif p.suffix in (".yaml", ".yml"):
                    yaml_files.append(p)
    else:
        for folder in AUDIT_SCAN_DIRS:
            p_dir = root / folder
            if p_dir.exists():
                md_files.extend(sorted(p_dir.rglob("*.md")))
                yaml_files.extend(sorted(p_dir.rglob("*.yaml")))
                yaml_files.extend(sorted(p_dir.rglob("*.yml")))
        wg = root / WRITING_GUIDE_REL
        if wg.exists() and wg not in md_files:
            md_files.append(wg)
    return sorted(set(md_files)), sorted(set(yaml_files))


def cmd_check(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    diags: list[Diagnostic] = []

    # 1. Schema FK, ADR, steady-state, required locations, foreshadowing monotonicity
    diags.extend(validate_world(world, strict_foreshadow_order=args.strict_drift))

    # 2. Full timeline causal replay
    latest_ch = max((ev.chapter_end for ev in world.events), default=0)
    snap = replay_until(world, latest_ch)
    for err_msg in snap.causal_errors:
        diags.append(Diagnostic("ERR", "TIMELINE-CAUSAL", err_msg, "data/narrative/events/"))

    # 3. Stage 4 chapters frontmatter & causal audit
    diags.extend(audit_chapters(world, root))

    # 4. Markdown & YAML lint (deprecated terms, diegetic rules, anti-drift gates, optional --strict-ids)
    md_files, yaml_files = _collect_check_files(root, args.paths)
    diags.extend(scan_deprecated_terms(world, yaml_files, root, err_only=True))
    diags.extend(
        lint_markdown_files(
            world,
            md_files,
            root,
            strict_id_existence=args.strict_ids,
            strict_anti_drift=args.strict_drift,
        )
    )

    errs = [d for d in diags if d.level == "ERR"]
    warns = [d for d in diags if d.level == "WARN"]

    for d in errs:
        print(d.format_line(), file=sys.stderr)
    if args.show_warnings:
        for d in warns:
            print(d.format_line())

    macro = evaluate_macro_steady_state(world.constants)
    if errs:
        print(f"CHECK FAILED: {len(errs)} errors, {len(warns)} warnings.", file=sys.stderr)
        return 1

    print(
        f"CHECK PASSED: {len(world.decisions)} ADRs, {len(world.characters)} core chars, "
        f"{len(world.trials)} trials, {len(world.events)} events, {len(world.all_entity_ids())} entities. "
        f"Power margin: +{macro.power_margin_gw} GW. ({len(warns)} warnings; pass --show-warnings to inspect)"
    )
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    written = build_docs(world, root)
    print(f"BUILT {len(written)} read-only views into dist/:")
    for p in written:
        print(f"  - {p.relative_to(root).as_posix()}")
    return 0


def _compute_pacing(world: WorldData) -> tuple[dict[str, object], bool]:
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
                cur_non_action = 0 if t in ("trial", "mission") else cur_non_action + 1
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
    return report, bool(overlaps)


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
            print(json.dumps({cid: s.balances for cid, s in snap.characters.items()}, ensure_ascii=False, indent=2))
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
    elif args.query_type == "dossier":
        print(build_topic_dossier(world, root, args.topic))
    elif args.query_type == "pacing":
        report, has_overlaps = _compute_pacing(world)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if has_overlaps else 0
    return 0


def cmd_chapter_new(args: argparse.Namespace) -> int:
    root = _repo_root()
    world = load_world(root)
    ch = args.ch
    pov = args.pov or world.protagonist_id()
    out_path = chapters_dir(root) / f"ch_{ch:04d}.md"
    if out_path.exists() and not args.force:
        print(f"ERROR: {out_path.relative_to(root)} already exists (pass --force to overwrite).", file=sys.stderr)
        return 1

    active_events = [ev for ev in world.events if ev.chapter_start <= ch <= ev.chapter_end]
    vol = world.volume_for_chapter(ch)
    ev = active_events[0] if active_events else None
    week = ev.week if ev else ""
    realm = ev.realm if ev else "sim"
    loc = ev.location_id if (ev and ev.location_id) else world.default_location_for_volume(vol)
    chars = list(ev.participants) if ev else [pov]
    radar = list(dict.fromkeys(a["id"] for a in foreshadow_radar(world, ch) if a["level"] in ("DUE_SOON", "OVERDUE")))
    title = args.title or (f"{ev.title}（第 {ch} 章）" if ev else f"第 {ch} 章草稿")

    content = (
        "---\n"
        f"chapter: {ch}\n"
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        f"volume: {vol}\n"
        f"week: {week}\n"
        f"realm: {realm}\n"
        f"pov: {pov}\n"
        f"location: {loc}\n"
        f"characters_present: [{', '.join(chars)}]\n"
        f"foreshadowing_touched: [{', '.join(radar)}]\n"
        "items_used: []\n"
        'summary: ""\n'
        'cliffhanger: ""\n'
        "status: template\n"
        "---\n\n"
        f"<!-- 运行 `beehive query context-pack --ch {ch} --pov {pov}` 获取本章写作简报 -->\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    print(f"CREATED {out_path.relative_to(root)}")
    return 0


def cmd_sim_board(args: argparse.Namespace) -> int:
    from tools.rune_board_sim.rune_board import HoneycombBoard, demo_triple_resonance_layout, simulate_board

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
        "eci": res.eci,
        "granted_capabilities": res.granted_capabilities,
        "thermal_warnings": res.thermal_warnings,
        "active_sector_counts": res.active_sector_counts,
        "multi_sector_notes": res.multi_sector_notes,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if res.valid and res.resonances else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="beehive", description="Beehive World Engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_chk = sub.add_parser("check", help="Unified read-only gate: schema, causality, chapters, lint & anti-drift")
    p_chk.add_argument("--strict-ids", action="store_true", help="Fail on unregistered entity IDs")
    p_chk.add_argument("--strict-drift", action="store_true", help="Promote anti-drift & foreshadowing order warnings to errors")
    p_chk.add_argument("--show-warnings", action="store_true", help="Print all WARN diagnostics")
    p_chk.add_argument("--paths", nargs="+", default=None, help="Optional subset of Markdown/YAML paths to lint")
    p_chk.set_defaults(func=cmd_check)

    p_bld = sub.add_parser("build", help="Render read-only views and assembled reader outlines into gitignored dist/")
    p_bld.set_defaults(func=cmd_build)

    p_q = sub.add_parser("query", help="Multi-source graph queries, pacing report & Stage 4 context-pack")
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

    q_dos = q_sub.add_parser("dossier", help="Aggregate all cross-repo evidence for an ID or keyword")
    q_dos.add_argument("--topic", type=str, required=True, help="Entity ID, character name, ADR, or keyword")
    q_dos.set_defaults(func=cmd_query)

    q_pace = q_sub.add_parser("pacing", help="Report per-volume chapter coverage and non-action spans")
    q_pace.set_defaults(func=cmd_query)

    p_ch = sub.add_parser("chapter", help="Stage 4 chapter drafting scaffold")
    ch_sub = p_ch.add_subparsers(dest="chapter_cmd", required=True)
    ch_new = ch_sub.add_parser("new", help="Scaffold story/chapters/ch_NNNN.md prefilled from SSOT events")
    ch_new.add_argument("--ch", type=int, required=True)
    ch_new.add_argument("--pov", type=str, default=None)
    ch_new.add_argument("--title", type=str, default="")
    ch_new.add_argument("--force", action="store_true")
    ch_new.set_defaults(func=cmd_chapter_new)

    p_sim = sub.add_parser("sim", help="Optional physics & topology simulators")
    sim_sub = p_sim.add_subparsers(dest="sim_cmd", required=True)
    sim_b = sim_sub.add_parser("board", help="Simulate L=3 7-zone honeycomb rune board triple resonance")
    sim_b.add_argument("--group", choices=["A", "B", "a", "b"], default="A")
    sim_b.add_argument("--side-len", type=int, default=3)
    sim_b.set_defaults(func=cmd_sim_board)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
