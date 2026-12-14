"""Pydantic v2 schema definitions and SSOT loader for Beehive World Engine."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal
import re

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Helpers: Strict YAML & Frontmatter Markdown parsers
# ---------------------------------------------------------------------------

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


def load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_frontmatter_md(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise ValueError(f"Missing YAML frontmatter in {path}")
    meta = yaml.safe_load(m.group(1)) or {}
    body = m.group(2).strip()
    return meta, body


# ---------------------------------------------------------------------------
# ADR & Constants & Glossary & Locations
# ---------------------------------------------------------------------------

class DecisionRecord(BaseModel):
    id: str
    title: str
    status: Literal["locked", "provisional", "deprecated"]
    scope: Literal["global", "sim", "real", "trial", "meta"] = "global"
    date: str
    rationale: str
    rejected_alternatives: list[str] = Field(default_factory=list)
    impacts: list[str] = Field(default_factory=list)


class DeprecatedTerm(BaseModel):
    pattern: str
    reason: str
    replacement: str
    adr_id: str | None = None


class GlossaryData(BaseModel):
    terms: dict[str, str] = Field(default_factory=dict)
    diegetic_rules: list[str] = Field(default_factory=list)
    deprecated_terms: list[DeprecatedTerm] = Field(default_factory=list)


class Location(BaseModel):
    id: str
    name: str
    realm: Literal["sim", "real", "trial"]
    zone: str | None = None
    gravity_g: float = 1.0
    transit_notes: str = ""
    paper_policy: str = ""
    mining_cap_kg: float | None = None
    notes: str = ""


# ---------------------------------------------------------------------------
# Entities Catalog (IT / SK / RN / TG / SP / BLD / TrialTempItem / StoryArtifact)
# ---------------------------------------------------------------------------

class Item(BaseModel):
    id: str
    name: str
    diegetic_alias: str
    tier: Literal["R0", "R1", "R2", "R3"]
    category: str
    price_hive_coin: int
    consumable: bool = False
    unlock_rule: str = ""
    real_world_equivalent: str | None = None
    summary: str = ""
    rationale: str = ""

    @field_validator("name")
    @classmethod
    def no_singleton_shop_item(cls, v: str) -> str:
        if "孤本" in v:
            raise ValueError(
                f"ADR-001/ADR-011 violation: shop item '{v}' cannot be a unique singleton ('孤本')."
            )
        return v


class StoryArtifact(BaseModel):
    """Non-purchasable plot-critical hardware/relics; strictly segregated from shops."""

    id: str
    name: str
    diegetic_alias: str
    realm: Literal["real", "sim", "dual"]
    origin: str
    summary: str = ""
    rationale: str = ""


class Skill(BaseModel):
    id: str
    name: str
    diegetic_hint: str
    tier: Literal["R0", "R1", "R2", "R3"]
    channel: str = "人本"
    price_hive_coin: int
    unlock_rule: str = ""
    limitations: str = ""
    rationale: str = ""


class Rune(BaseModel):
    id: str
    name: str
    diegetic_alias: str
    grade: Literal["初等", "中等", "高等"]
    tier: Literal["R1", "R2", "R3"]
    channel: Literal["精神", "坚韧", "繁育", "心灵", "力量", "元素"]
    sub_role: str | None = None
    io_spec: Literal["1进1出", "2进2出", "3进0出"]
    port_pattern: Literal["邻", "间", "对", "连", "均", "偏"]
    manufacturing_source: Literal["queen_fab", "ape_relic", "hybrid", "protagonist_custom"]
    is_unique_singleton: bool = False
    craftable_or_modifiable_by_protagonist: bool = False
    parent_rune_id: str | None = None
    price_new_ep: int | None = None
    price_refurb_ep: int | None = None
    price_black_raw_ep: int | None = None
    integrity_floor_overclock: float = 0.75
    summary: str = ""
    rationale: str = ""

    @model_validator(mode="after")
    def validate_port_pattern_and_tier(self) -> "Rune":
        expected = {
            "初等": ("R1", "1进1出", ("邻", "间", "对")),
            "中等": ("R2", "2进2出", ("邻", "间", "对")),
            "高等": ("R3", "3进0出", ("连", "均", "偏")),
        }[self.grade]
        exp_tier, exp_io, exp_pats = expected
        if self.tier != exp_tier:
            raise ValueError(f"{self.id}: {self.grade}符文须对应 {exp_tier}，当前为 {self.tier}")
        if self.io_spec != exp_io:
            raise ValueError(f"{self.id}: {self.grade}符文须对应 {exp_io}，当前为 {self.io_spec}")
        if self.port_pattern not in exp_pats:
            raise ValueError(f"{self.id}: {self.grade}符文端口构型须为 {'/'.join(exp_pats)}，当前为 {self.port_pattern}")
        return self

    @field_validator("is_unique_singleton")
    @classmethod
    def no_singleton_runes(cls, v: bool) -> bool:
        if v:
            raise ValueError("ADR-001 violation: Runes must not be unique singletons.")
        return v


class TrialTempItem(BaseModel):
    id: str
    name: str
    trial_id: str
    tier: Literal["R0", "R1"] = "R0"
    consumable: bool = True
    summary: str = ""


class Gear(BaseModel):
    id: str
    name: str
    diegetic_alias: str
    category: str
    price_ep: int
    summary: str = ""


class Species(BaseModel):
    id: str
    name: str
    diegetic_alias: str
    zone: str
    threat_tier: str
    crystal_yield_kg: str = ""
    summary: str = ""


class Build(BaseModel):
    id: str
    name: str
    archetype: str
    core_entities: list[str] = Field(default_factory=list)
    counters: list[str] = Field(default_factory=list)
    summary: str = ""


# ---------------------------------------------------------------------------
# Characters (Frontmatter MD for core/rivals + YAML for minor NPC pools)
# ---------------------------------------------------------------------------

class CharacterDoc(BaseModel):
    id: str
    name: str
    role: str
    faction: str
    initial_phase: int = 0
    initial_phase_mod8: int | None = None
    paper_policy: str = ""
    forbidden_speech_patterns: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    source_path: str = ""
    body_md: str = ""


class NpcPoolEntry(BaseModel):
    id: str
    name: str
    role: str
    debut_trial: str
    fate: str = ""
    hooks: str = ""


# ---------------------------------------------------------------------------
# Trials (Frontmatter MD)
# ---------------------------------------------------------------------------

class TrialDoc(BaseModel):
    id: str
    name: str
    volume: Literal[1, 2, 3]
    phase: int
    week: str
    chapter_start: int
    chapter_end: int
    team_structure: str
    total_participants: int
    rounds_or_duration: str
    difficulty_factor: float = 1.0
    temp_items: list[str] = Field(default_factory=list)
    participants: list[str] = Field(default_factory=list)
    deprecated_names: list[str] = Field(default_factory=list)
    source_path: str = ""
    body_md: str = ""


# ---------------------------------------------------------------------------
# Unified Event Sourcing + Ledger Stream
# ---------------------------------------------------------------------------

class CurrencyDelta(BaseModel):
    currency: Literal["credit", "hive_coin", "energy_point", "medical_debt"]
    amount: int
    reason: str = ""


class RuneStateDelta(BaseModel):
    rune_id: str
    action: Literal["acquire", "rebind", "modify", "overclock", "repair", "destroy"]
    integrity_after: float | None = None
    notes: str = ""


class EventEffect(BaseModel):
    character_id: str
    currencies: list[CurrencyDelta] = Field(default_factory=list)
    add_items: list[str] = Field(default_factory=list)
    remove_items: list[str] = Field(default_factory=list)
    add_skills: list[str] = Field(default_factory=list)
    add_gear: list[str] = Field(default_factory=list)
    remove_gear: list[str] = Field(default_factory=list)
    rune_changes: list[RuneStateDelta] = Field(default_factory=list)
    set_phase: int | None = None
    set_status: Literal["active", "injured", "retired", "dead", "independent"] | None = None
    team_card_used: Literal["sim", "real"] | None = None
    phase_align_week: int | None = None


class WorldEvent(BaseModel):
    id: str
    title: str
    volume: Literal[1, 2, 3]
    chapter_start: int
    chapter_end: int
    week: str
    realm: Literal["sim", "real", "trial"]
    event_type: Literal["trial", "mission", "rest", "shop", "craft", "plot", "hearing"]
    trial_id: str | None = None
    location_id: str | None = None
    participants: list[str] = Field(default_factory=list)
    entry_effects: list[EventEffect] = Field(default_factory=list)
    effects: list[EventEffect] = Field(default_factory=list)
    foreshadowing_refs: list[str] = Field(default_factory=list)
    summary: str = ""

    @model_validator(mode="after")
    def validate_chapter_order(self) -> "WorldEvent":
        if self.chapter_end < self.chapter_start:
            raise ValueError(f"Event {self.id}: chapter_end < chapter_start")
        return self


# ---------------------------------------------------------------------------
# Foreshadowing with Spoiler-Free Horizon
# ---------------------------------------------------------------------------

class CharacterBelief(BaseModel):
    character_id: str
    from_ch: int
    to_ch: int
    belief: str


class Foreshadowing(BaseModel):
    id: str
    title: str
    evidence_tier: Literal["E0", "E1", "E2"]
    planted_ch: int
    last_reinforced_ch: int | None = None
    reinforced_chs: list[int] = Field(default_factory=list)
    target_payoff_ch: int | None = None
    truth_revealed_ch: int | None = None
    resolved_ch: int | None = None
    truth_author_only: str
    character_beliefs: list[CharacterBelief] = Field(default_factory=list)
    status: Literal["open", "partial", "resolved", "intentionally_open"] = "open"

    def last_touch_at(self, at_ch: int) -> int:
        """Return the latest reinforcement chapter <= at_ch (or planted_ch)."""
        candidates = [self.planted_ch]
        for ch in self.reinforced_chs:
            if ch <= at_ch:
                candidates.append(ch)
        if self.last_reinforced_ch is not None and self.last_reinforced_ch <= at_ch:
            candidates.append(self.last_reinforced_ch)
        return max(candidates)


# ---------------------------------------------------------------------------
# Aggregated SSOT World Container + Referential Integrity Validator
# ---------------------------------------------------------------------------

class WorldData(BaseModel):
    decisions: dict[str, DecisionRecord]
    constants: dict[str, Any]
    glossary: GlossaryData
    locations: dict[str, Location]
    items: dict[str, Item]
    story_artifacts: dict[str, StoryArtifact] = Field(default_factory=dict)
    skills: dict[str, Skill]
    runes: dict[str, Rune]
    trial_temp_items: dict[str, TrialTempItem]
    gear: dict[str, Gear]
    species: dict[str, Species]
    builds: dict[str, Build]
    characters: dict[str, CharacterDoc]
    npcs: dict[str, NpcPoolEntry]
    trials: dict[str, TrialDoc]
    events: list[WorldEvent]
    foreshadowing: dict[str, Foreshadowing]

    def all_character_ids(self) -> set[str]:
        return set(self.characters.keys()) | set(self.npcs.keys())

    def all_entity_ids(self) -> set[str]:
        return (
            set(self.items.keys())
            | set(self.story_artifacts.keys())
            | set(self.skills.keys())
            | set(self.runes.keys())
            | set(self.trial_temp_items.keys())
            | set(self.gear.keys())
            | set(self.species.keys())
            | set(self.builds.keys())
        )

    def validate_references(self) -> list[str]:
        errors: list[str] = []
        char_ids = self.all_character_ids()
        ent_ids = self.all_entity_ids()

        econ = self.constants.get("economy", {})
        if "energy_to_hive_rate" in econ or "monthly_energy_to_hive_cap" in econ:
            errors.append("ADR-003 violation: cross-ledger energy_to_hive rate found in constants.yaml")

        for it in self.items.values():
            if "Phase 3" in it.unlock_rule:
                errors.append(
                    f"ADR-011 violation: shop item {it.id} ({it.name}) references Phase 3/story relic unlock_rule"
                )

        for r in self.runes.values():
            if r.parent_rune_id and r.parent_rune_id not in self.runes:
                errors.append(f"Rune {r.id} references unknown parent_rune_id {r.parent_rune_id}")

        for ti in self.trial_temp_items.values():
            if ti.trial_id not in self.trials:
                errors.append(f"TrialTempItem {ti.id} references unknown trial_id {ti.trial_id}")

        for t in self.trials.values():
            for pid in t.participants:
                if pid not in char_ids:
                    errors.append(f"Trial {t.id} references unknown participant {pid}")
            for tid in t.temp_items:
                if tid not in self.trial_temp_items:
                    errors.append(f"Trial {t.id} references unknown temp_item {tid}")

        for c in self.characters.values():
            for did in c.decisions:
                if did not in self.decisions:
                    errors.append(f"Character {c.id} references unknown decision {did}")

        for b in self.builds.values():
            for eid in b.core_entities:
                if eid not in ent_ids:
                    errors.append(f"Build {b.id} references unknown entity {eid}")

        seen_event_ids: set[str] = set()
        for ev in self.events:
            if ev.id in seen_event_ids:
                errors.append(f"Duplicate event id: {ev.id}")
            seen_event_ids.add(ev.id)
            if ev.trial_id and ev.trial_id not in self.trials:
                errors.append(f"Event {ev.id} references unknown trial_id {ev.trial_id}")
            if ev.location_id and ev.location_id not in self.locations:
                errors.append(f"Event {ev.id} references unknown location_id {ev.location_id}")
            for pid in ev.participants:
                if pid not in char_ids:
                    errors.append(f"Event {ev.id} references unknown participant {pid}")
            for fid in ev.foreshadowing_refs:
                if fid not in self.foreshadowing:
                    errors.append(f"Event {ev.id} references unknown foreshadowing {fid}")
            for eff in ev.entry_effects + ev.effects:
                if eff.character_id not in char_ids:
                    errors.append(f"Event {ev.id} effect references unknown character {eff.character_id}")
                for iid in eff.add_items + eff.remove_items:
                    if iid not in self.items and iid not in self.trial_temp_items:
                        errors.append(f"Event {ev.id} references unknown item {iid}")
                for sid in eff.add_skills:
                    if sid not in self.skills:
                        errors.append(f"Event {ev.id} references unknown skill {sid}")
                for gid in eff.add_gear + eff.remove_gear:
                    if gid not in self.gear:
                        errors.append(f"Event {ev.id} references unknown gear {gid}")
                for rc in eff.rune_changes:
                    if rc.rune_id not in self.runes:
                        errors.append(f"Event {ev.id} references unknown rune {rc.rune_id}")

        for f in self.foreshadowing.values():
            for cb in f.character_beliefs:
                if cb.character_id not in char_ids:
                    errors.append(f"Foreshadowing {f.id} belief references unknown character {cb.character_id}")

        return errors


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
    data_dir = root / "data"
    decisions = _load_list_by_id(data_dir / "decisions.yaml", DecisionRecord)
    constants = load_yaml(data_dir / "constants.yaml") or {}
    glossary = GlossaryData.model_validate(load_yaml(data_dir / "glossary.yaml") or {})
    locations = _load_list_by_id(data_dir / "locations.yaml", Location)

    ent_dir = data_dir / "entities"
    items = _load_list_by_id(ent_dir / "items.yaml", Item)
    story_artifacts = _load_list_by_id(ent_dir / "story_artifacts.yaml", StoryArtifact)
    skills = _load_list_by_id(ent_dir / "skills.yaml", Skill)
    runes = _load_list_by_id(ent_dir / "runes.yaml", Rune)
    trial_temp_items = _load_list_by_id(ent_dir / "trial_temp_items.yaml", TrialTempItem)
    gear = _load_list_by_id(ent_dir / "gear.yaml", Gear)
    species = _load_list_by_id(ent_dir / "species.yaml", Species)
    builds = _load_list_by_id(ent_dir / "builds.yaml", Build)

    characters: dict[str, CharacterDoc] = {}
    char_dir = data_dir / "characters"
    if char_dir.exists():
        for md_path in sorted(char_dir.rglob("*.md")):
            meta, body = load_frontmatter_md(md_path)
            meta["source_path"] = str(md_path.relative_to(root))
            meta["body_md"] = body
            obj = CharacterDoc.model_validate(meta)
            if obj.id in characters:
                raise ValueError(f"Duplicate character ID {obj.id}")
            characters[obj.id] = obj

    npcs: dict[str, NpcPoolEntry] = {}
    pools_dir = char_dir / "pools"
    if pools_dir.exists():
        for yp in sorted(pools_dir.glob("*.yaml")):
            for k, v in _load_list_by_id(yp, NpcPoolEntry).items():
                if k in npcs:
                    raise ValueError(f"Duplicate NPC ID {k}")
                npcs[k] = v

    trials: dict[str, TrialDoc] = {}
    trials_dir = data_dir / "trials"
    if trials_dir.exists():
        for md_path in sorted(trials_dir.glob("*.md")):
            meta, body = load_frontmatter_md(md_path)
            meta["source_path"] = str(md_path.relative_to(root))
            meta["body_md"] = body
            obj = TrialDoc.model_validate(meta)
            if obj.id in trials:
                raise ValueError(f"Duplicate trial ID {obj.id}")
            trials[obj.id] = obj

    events: list[WorldEvent] = []
    events_dir = data_dir / "events"
    if events_dir.exists():
        for yp in sorted(events_dir.glob("*.yaml")):
            raw = load_yaml(yp) or []
            for entry in raw:
                events.append(WorldEvent.model_validate(entry))
    events.sort(key=lambda e: (e.chapter_start, e.chapter_end, e.id))

    foreshadowing = _load_list_by_id(data_dir / "foreshadowing.yaml", Foreshadowing)

    return WorldData(
        decisions=decisions,
        constants=constants,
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
