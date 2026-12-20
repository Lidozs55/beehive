"""Stage 4 chapter frontmatter, causal timeline, body-vs-frontmatter, and foreshadowing audit."""

from __future__ import annotations

from pathlib import Path
import re

from tools.engine.loader import load_frontmatter_md
from tools.engine.models import ChapterDoc, ENTITY_ID_RE, WorldData
from tools.engine.paths import chapters_dir
from tools.engine.timeline import TimelineReplayer
from tools.engine.validators import Diagnostic, check_realm_entity_compat

HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def _strip_comments(text: str) -> str:
    return HTML_COMMENT_RE.sub("", text)


def audit_chapters(world: WorldData, root: Path) -> list[Diagnostic]:
    """Validate Stage 4 manuscript/chapters/ frontmatter, liveness, dual-realm isolation, body refs, and foreshadowing."""
    ch_dir = chapters_dir(root)
    if not ch_dir.exists():
        return []

    diags: list[Diagnostic] = []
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
        rel = cf.relative_to(root).as_posix()
        try:
            fm, body = load_frontmatter_md(cf)
            parsed.append(ChapterDoc(**fm, body_md=body, source_path=rel))
        except Exception as exc:
            diags.append(Diagnostic("ERR", "CHAPTER-FM", str(exc), rel))

    parsed.sort(key=lambda c: c.chapter)
    replayer = TimelineReplayer(world)
    planted_seen: dict[str, int] = {}
    paid_off_seen: dict[str, int] = {}

    for cdoc in parsed:
        src = cdoc.source_path
        if cdoc.pov and cdoc.pov not in known_chars:
            diags.append(Diagnostic("ERR", "CHAPTER-FM", f"unknown pov {cdoc.pov}", src))
        if cdoc.location and cdoc.location not in known_locs:
            diags.append(Diagnostic("ERR", "CHAPTER-FM", f"unknown location {cdoc.location}", src))
        elif cdoc.location:
            loc_obj = world.locations[cdoc.location]
            if cdoc.realm == "real" and loc_obj.realm != "real":
                diags.append(Diagnostic("ERR", "CHAPTER-CAUSAL", f"real-realm chapter uses non-real location {cdoc.location}", src))
            elif cdoc.realm in ("sim", "trial") and loc_obj.realm == "real":
                diags.append(Diagnostic("ERR", "CHAPTER-CAUSAL", f"{cdoc.realm}-realm chapter uses real location {cdoc.location}", src))

        snap_entry = replayer.advance_to(cdoc.chapter, include_settlement=False)
        if cdoc.pov and cdoc.pov in snap_entry.characters and snap_entry.characters[cdoc.pov].status == "dead":
            diags.append(Diagnostic("ERR", "CHAPTER-CAUSAL", f"dead pov {cdoc.pov} at ch {cdoc.chapter}", src))
        for cid in cdoc.characters_present:
            if cid not in known_chars:
                diags.append(Diagnostic("ERR", "CHAPTER-FM", f"unknown character {cid}", src))
            elif cid in snap_entry.characters and snap_entry.characters[cid].status == "dead":
                diags.append(Diagnostic("ERR", "CHAPTER-CAUSAL", f"dead character {cid} present at ch {cdoc.chapter}", src))

        for fid in cdoc.all_foreshadowing_ids():
            if fid not in known_fs:
                diags.append(Diagnostic("ERR", "CHAPTER-FM", f"unknown foreshadowing {fid}", src))

        if cdoc.foreshadowing_ops:
            for fid in cdoc.foreshadowing_ops.plant:
                if fid in paid_off_seen:
                    diags.append(Diagnostic("ERR", "CHAPTER-FS", f"{fid} planted at ch {cdoc.chapter} after payoff at ch {paid_off_seen[fid]}", src))
                planted_seen.setdefault(fid, cdoc.chapter)
            for fid in cdoc.foreshadowing_ops.payoff:
                if fid in paid_off_seen:
                    diags.append(Diagnostic("ERR", "CHAPTER-FS", f"duplicate payoff of {fid} (already paid off at ch {paid_off_seen[fid]})", src))
                if fid in known_fs:
                    fs_obj = world.foreshadowing[fid]
                    if fs_obj.planted_ch is not None and cdoc.chapter < fs_obj.planted_ch:
                        diags.append(Diagnostic("ERR", "CHAPTER-FS", f"{fid} paid off at ch {cdoc.chapter} before planted_ch {fs_obj.planted_ch}", src))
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
                diags.append(Diagnostic("ERR", "CHAPTER-FM", f"unknown item/gear/rune {iid}", src))
                continue
            realm_err = check_realm_entity_compat(cdoc.realm, iid, world)
            if realm_err:
                diags.append(Diagnostic("ERR", "CHAPTER-CAUSAL", realm_err, src))
            elif iid not in held_items:
                diags.append(Diagnostic("ERR", "CHAPTER-CAUSAL", f"{iid} not held by any present/pov character at ch {cdoc.chapter}", src))

        prose = _strip_comments(cdoc.body_md).strip()
        if prose and cdoc.status != "template":
            for m in ENTITY_ID_RE.finditer(prose):
                ref_id = m.group(0)
                if ref_id.startswith(("IT-", "SK-", "RN-", "TG-")) and ref_id not in cdoc.items_used:
                    diags.append(Diagnostic("ERR", "CHAPTER-BODY", f"prose contains raw ID {ref_id} not declared in items_used", src))

    return diags
