"""SSOT YAML and Frontmatter Markdown loader for Beehive World Engine."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel
import yaml

from tools.engine.models import (
    Build,
    CharacterDoc,
    DecisionRecord,
    Foreshadowing,
    Gear,
    GlossaryData,
    Item,
    Location,
    NpcPoolEntry,
    Rune,
    Skill,
    Species,
    StoryArtifact,
    TrialDoc,
    TrialTempItem,
    WorldData,
    WorldEvent,
)
from tools.engine.config import COMPILED_NOTES, PROJECT_CONFIG
from tools.engine.paths import canon_dir, narrative_data_dir


FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


def load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_frontmatter_text(text: str) -> tuple[dict[str, Any], str, int]:
    """Parse optional YAML frontmatter from Markdown text.

    Returns ``(meta_dict, body_text, body_start_line_1indexed)``.
    If no frontmatter is present, returns ``({}, text, 1)``.
    """
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text, 1
    meta = yaml.safe_load(m.group(1)) or {}
    prefix = text[: m.start(2)]
    body_start_line = prefix.count("\n") + 1
    return meta, m.group(2), body_start_line


def load_frontmatter_md(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise ValueError(f"Missing YAML frontmatter in {path}")
    meta = yaml.safe_load(m.group(1)) or {}
    return meta, m.group(2).strip()


def _load_list_by_id(path: Path, model_cls: type[BaseModel]) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = load_yaml(path) or []
    result: dict[str, Any] = {}
    for entry in raw:
        obj = model_cls.model_validate(entry)
        obj_id = getattr(obj, "id")
        if obj_id in result:
            raise ValueError(f"Duplicate ID {obj_id} in {path}")
        result[obj_id] = obj
    return result


def load_world(root: Path) -> WorldData:
    w_dir = canon_dir(root)
    n_dir = narrative_data_dir(root)
    decisions = _load_list_by_id(w_dir / "decisions.yaml", DecisionRecord)
    glossary = GlossaryData.model_validate(load_yaml(w_dir / "glossary.yaml") or {})
    constants = load_yaml(w_dir / "constants.yaml") or {}
    project = dict(PROJECT_CONFIG)
    compiled_notes = dict(COMPILED_NOTES)

    locations = _load_list_by_id(w_dir / "locations.yaml", Location)

    ent_dir = w_dir / "entities"
    items: dict[str, Item] = {}
    items_dir = ent_dir / "items"
    if items_dir.exists():
        for yp in sorted(items_dir.glob("*.yaml")):
            for k, v in _load_list_by_id(yp, Item).items():
                if k in items:
                    raise ValueError(f"Duplicate Item ID {k}")
                items[k] = v
    else:
        items = _load_list_by_id(ent_dir / "items.yaml", Item)
    story_artifacts = _load_list_by_id(ent_dir / "artifacts.yaml", StoryArtifact)
    skills = _load_list_by_id(ent_dir / "skills.yaml", Skill)
    runes = _load_list_by_id(ent_dir / "runes.yaml", Rune)
    gear = _load_list_by_id(ent_dir / "gear.yaml", Gear)
    for g in gear.values():
        if g.mirror_of:
            src = items.get(g.mirror_of)
            if src is None:
                raise ValueError(f"Gear {g.id}: mirror_of references unknown item {g.mirror_of}")
            if not g.name:
                g.name = src.name
            if not g.diegetic_alias:
                g.diegetic_alias = src.diegetic_alias
        elif not g.name or not g.diegetic_alias:
            raise ValueError(f"Gear {g.id}: must provide name & diegetic_alias or set mirror_of")
    species = _load_list_by_id(ent_dir / "species.yaml", Species)
    builds = _load_list_by_id(ent_dir / "builds.yaml", Build)

    characters: dict[str, CharacterDoc] = _load_list_by_id(w_dir / "characters.yaml", CharacterDoc)
    for c in characters.values():
        if c.prose_path:
            p = root / c.prose_path
            c.source_path = c.prose_path
            if p.exists():
                c.body_md = p.read_text(encoding="utf-8").strip()

    npcs: dict[str, NpcPoolEntry] = {}
    npcs_dir = w_dir / "npcs"
    if npcs_dir.exists():
        for yp in sorted(npcs_dir.glob("*.yaml")):
            for k, v in _load_list_by_id(yp, NpcPoolEntry).items():
                if k in npcs:
                    raise ValueError(f"Duplicate NPC ID {k}")
                npcs[k] = v

    trial_temp_items = _load_list_by_id(n_dir / "trial_temp_items.yaml", TrialTempItem)
    trials: dict[str, TrialDoc] = _load_list_by_id(n_dir / "trials.yaml", TrialDoc)
    for tr in trials.values():
        if tr.prose_path:
            p = root / tr.prose_path
            tr.source_path = tr.prose_path
            if p.exists():
                tr.body_md = p.read_text(encoding="utf-8").strip()

    events: list[WorldEvent] = []
    events_dir = n_dir / "events"
    if events_dir.exists():
        for yp in sorted(events_dir.glob("*.yaml")):
            raw = load_yaml(yp) or []
            for entry in raw:
                events.append(WorldEvent.model_validate(entry))
    events.sort(key=lambda e: (e.chapter_start, e.chapter_end, e.id))

    foreshadowing = _load_list_by_id(n_dir / "foreshadowing.yaml", Foreshadowing)

    return WorldData(
        decisions=decisions,
        constants=constants,
        project=project,
        compiled_notes=compiled_notes,
        glossary=glossary,
        locations=locations,
        items=items,
        story_artifacts=story_artifacts,
        skills=skills,
        runes=runes,
        trial_temp_items=trial_temp_items,
        gear=gear,
        species=species,
        builds=builds,
        characters=characters,
        npcs=npcs,
        trials=trials,
        events=events,
        foreshadowing=foreshadowing,
    )
