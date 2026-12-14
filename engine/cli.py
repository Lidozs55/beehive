"""Unified CLI for Beehive World Engine: validate, compile, lint, and multi-source queries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from engine.compiler import compile_docs, sync_outlines_from_trials
from engine.economy import evaluate_macro_steady_state
from engine.graph import (
    build_context_pack,
    character_dossier,
    foreshadow_radar,
    trace_entity,
)
from engine.lint import lint_markdown_files
from engine.schema import load_world
from engine.timeline import replay_until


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
    synced_outlines = sync_outlines_from_trials(world, root)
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
            st = snap.characters[args.char]
            print(
                json.dumps(
                    {
                        "chapter": args.ch,
                        "character_id": st.character_id,
                        "name": st.name,
                        "phase": st.phase,
                        "status": st.status,
                        "balances": st.balances,
                        "inventory": st.inventory,
                        "skills": sorted(st.skills),
                        "gear": st.gear,
                        "runes": {
                            k: [
                                {"instance": inst.instance_no, "status": inst.status, "integrity": inst.integrity}
                                for inst in v
                            ]
                            for k, v in st.runes.items()
                        },
                        "phase_mod8": st.phase_mod8,
                        "sim_card_cooldown": st.sim_card_cooldown,
                        "real_card_cooldown": st.real_card_cooldown,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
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


def cmd_audit_sync(args: argparse.Namespace) -> int:
    import re
    import tempfile
    import yaml

    root = _repo_root()
    world = load_world(root)
    issues: list[str] = []

    # 1. Check deprecated/removed IDs & drifted terms with ASCII boundary lookarounds (works inside Chinese prose!)
    forbidden_patterns = [
        (r"(?<![A-Za-z0-9_-])ART-01(?![A-Za-z0-9_-])", "removed artifact ART-01"),
        (r"(?<![A-Za-z0-9_-])IT-11[3-9](?![A-Za-z0-9_-])", "removed shop item IT-113~119"),
        (r"(?<![A-Za-z0-9_-])IT-120(?![A-Za-z0-9_-])", "removed shop item IT-120"),
        (r"六通道快换插槽护腕", "drifted TG-07 wristband wording (use 七区蜂巢符文板)"),
        (r"护腕双槽并机", "drifted dual-slot wristband wording"),
        (r"三符共鸣基座原型|三槽共鸣基座", "removed ART-01 resonance base wording"),
    ]
    for folder in ("data/characters", "data/entities", "data/events", "data/trials", "data/lore", "outlines", "chapters"):
        p_dir = root / folder
        if not p_dir.exists():
            continue
        for f in sorted(p_dir.rglob("*")):
            if not f.is_file() or f.suffix not in (".md", ".yaml", ".yml"):
                continue
            is_yaml = f.suffix in (".yaml", ".yml")
            for idx, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if is_yaml and line.lstrip().startswith("#"):
                    continue
                for pat, label in forbidden_patterns:
                    if re.search(pat, line):
                        issues.append(f"[DRIFT] {f.relative_to(root)}:{idx}: {label}")

    # 2. Check Stage 4 chapters/ frontmatter sync (including NPCs, TTIs, StoryArtifacts)
    ch_dir = root / "chapters"
    known_chars = set(world.characters.keys()) | set(world.npcs.keys())
    known_locs = set(world.locations.keys())
    known_fs = set(world.foreshadowing.keys())
    known_items = (
        set(world.items.keys())
        | set(world.gear.keys())
        | set(world.runes.keys())
        | set(world.trial_temp_items.keys())
        | set(world.story_artifacts.keys())
    )
    if ch_dir.exists():
        for cf in sorted(ch_dir.glob("ch_*.md")):
            raw = cf.read_text(encoding="utf-8")
            if not raw.startswith("---"):
                issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: missing YAML frontmatter")
                continue
            parts = raw.split("---", 2)
            if len(parts) < 3:
                issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: unclosed YAML frontmatter")
                continue
            fm = yaml.safe_load(parts[1]) or {}
            pov = fm.get("pov")
            if pov and pov not in known_chars:
                issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: unknown pov {pov}")
            loc = fm.get("location")
            if loc and loc not in known_locs:
                issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: unknown location {loc}")
            for cid in fm.get("characters_present", []) or []:
                if cid not in known_chars:
                    issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: unknown character {cid}")
            for fid in fm.get("foreshadowing_touched", []) or []:
                if fid not in known_fs:
                    issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: unknown foreshadowing {fid}")
            for iid in fm.get("items_used", []) or []:
                if iid not in known_items:
                    issues.append(f"[CHAPTER-FM] {cf.relative_to(root)}: unknown item/gear/rune {iid}")

    # 3. Verify compiled docs/ are 100% fresh via temp compile diff
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_docs = Path(tmpdir) / "docs"
        compile_docs(world, Path(tmpdir))
        real_docs = root / "docs"
        for gen_file in sorted(tmp_docs.rglob("*.md")):
            rel = gen_file.relative_to(tmp_docs)
            target = real_docs / rel
            if not target.exists():
                issues.append(f"[DOCS-SYNC] missing compiled file docs/{rel}")
            elif target.read_text(encoding="utf-8") != gen_file.read_text(encoding="utf-8"):
                issues.append(f"[DOCS-SYNC] stale compiled file docs/{rel} (run `beehive compile`)")

    # 4. Verify auto-generated trial blocks in outlines/ are 100% in sync with data/trials/
    stale_outlines = sync_outlines_from_trials(world, root, check_only=True)
    for op in stale_outlines:
        issues.append(f"[OUTLINE-SYNC] stale auto-generated trial block in {op.relative_to(root)} (run `beehive compile`)")

    if issues:
        print(f"AUDIT-SYNC FAILED ({len(issues)} issues):")
        for item in issues:
            print(f"  - {item}")
        return 1
    print("AUDIT-SYNC PASSED: 0 cross-source drift issues across data/, outlines/, chapters/, and docs/.")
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
    q_fs.add_argument("--at-ch", type=int, required=True)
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

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
