"""Stage 4 chapter frontmatter, causal timeline, body-vs-frontmatter, and foreshadowing audit."""

from __future__ import annotations

import re
from pathlib import Path

from .paths import chapters_dir
from .schema import ChapterDoc, ENTITY_ID_RE, WorldData, load_frontmatter_md
from .timeline import TimelineReplayer

HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def _strip_comments(text: str) -> str:
    return HTML_COMMENT_RE.sub("", text)


def audit_chapters(world: WorldData, root: Path) -> list[str]:
    """Validate Stage 4 story/chapters/ frontmatter, liveness, dual-realm isolation, body refs, and foreshadowing."""
    ch_dir = chapters_dir(root)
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
    planted_seen: dict[str, int] = {}
    paid_off_seen: dict[str, int] = {}

    for cdoc in parsed:
        if cdoc.pov and cdoc.pov not in known_chars:
            issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown pov {cdoc.pov}")
        if cdoc.location and cdoc.location not in known_locs:
            issues.append(f"[CHAPTER-FM] {cdoc.source_path}: unknown location {cdoc.location}")
        elif cdoc.location:
            loc_obj = world.locations[cdoc.location]
            if cdoc.realm == "real" and loc_obj.realm != "real":
                issues.append(
                    f"[CHAPTER-CAUSAL] {cdoc.source_path}: real-realm chapter uses non-real location {cdoc.location}"
                )
            elif cdoc.realm in ("sim", "trial") and loc_obj.realm == "real":
                issues.append(
                    f"[CHAPTER-CAUSAL] {cdoc.source_path}: {cdoc.realm}-realm chapter uses real location {cdoc.location}"
                )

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

        # Foreshadowing lifecycle checks on structured ops
        if cdoc.foreshadowing_ops:
            for fid in cdoc.foreshadowing_ops.plant:
                if fid in paid_off_seen:
                    issues.append(
                        f"[CHAPTER-FS] {cdoc.source_path}: {fid} planted at ch {cdoc.chapter} after payoff at ch {paid_off_seen[fid]}"
                    )
                planted_seen.setdefault(fid, cdoc.chapter)
            for fid in cdoc.foreshadowing_ops.payoff:
                if fid in paid_off_seen:
                    issues.append(
                        f"[CHAPTER-FS] {cdoc.source_path}: duplicate payoff of {fid} (already paid off at ch {paid_off_seen[fid]})"
                    )
                if fid in known_fs:
                    fs_obj = world.foreshadowing[fid]
                    if fs_obj.planted_ch is not None and cdoc.chapter < fs_obj.planted_ch:
                        issues.append(
                            f"[CHAPTER-FS] {cdoc.source_path}: {fid} paid off at ch {cdoc.chapter} before planted_ch {fs_obj.planted_ch}"
                        )
                paid_off_seen[fid] = cdoc.chapter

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
                issues.append(
                    f"[CHAPTER-CAUSAL] {cdoc.source_path}: real gear {iid} used in {cdoc.realm}-realm chapter"
                )
            elif iid not in held_items:
                issues.append(
                    f"[CHAPTER-CAUSAL] {cdoc.source_path}: {iid} not held by any present/pov character at ch {cdoc.chapter}"
                )

        # Lightweight body-vs-frontmatter cross-check (ignore template HTML comments)
        prose = _strip_comments(cdoc.body_md).strip()
        if prose and cdoc.status != "template":
            for cid, cstate in snap_entry.characters.items():
                if cstate.status == "dead" and cid in world.characters:
                    cname = world.characters[cid].name
                    if cname and len(cname) >= 2 and cname in prose and cid not in cdoc.characters_present:
                        issues.append(
                            f"[CHAPTER-BODY] {cdoc.source_path}: prose mentions dead character {cname} ({cid}) at ch {cdoc.chapter}"
                        )
            for m in ENTITY_ID_RE.finditer(prose):
                ref_id = m.group(0)
                if ref_id.startswith(("IT-", "SK-", "RN-", "TG-")) and ref_id not in cdoc.items_used:
                    issues.append(
                        f"[CHAPTER-BODY] {cdoc.source_path}: prose contains raw ID {ref_id} not declared in items_used"
                    )

    return issues
