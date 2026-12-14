"""Unified CLI for Beehive World Engine: validate, compile, lint, and multi-source queries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from engine.compiler import compile_docs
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
    print(f"COMPILED {len(written)} docs:")
    for p in written:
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
                            k: {"status": v.status, "integrity": v.integrity}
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
        print(build_context_pack(world, args.ch, root=root))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="beehive", description="Beehive World Engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate schema, foreign keys, replay causality, and macro steady state")
    p_val.set_defaults(func=cmd_validate)

    p_comp = sub.add_parser("compile", help="Compile data/ into read-only docs/")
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
    q_cp.set_defaults(func=cmd_query)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
