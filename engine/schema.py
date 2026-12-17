"""Pydantic v2 schema definitions and SSOT loader for Beehive World Engine."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal
import re

import yaml

from engine.paths import data_dir as get_data_dir
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Helpers: Strict YAML & Frontmatter Markdown parsers
# ---------------------------------------------------------------------------

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
VOLUME_LAYER_RE = re.compile(
    r"<!--\s*layer:volume:start\s*-->\s*\n(.*?)\n\s*<!--\s*layer:volume:end\s*-->",
    re.DOTALL,
)

ENTITY_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(IT-\d{3,}|SK-SIG-\d{2,}|SK-\d{3,}|RN-CUSTOM-\d{2,}|RN-\d{3,}|TG-\d{2,}|SP-\d{2,}|BLD-[A-Z0-9-]+|TTI-\d{3,}|ART-\d{2,}|CHR-[A-Z0-9-]+|LOC-[A-Z0-9-]+|F-[A-Z0-9-]+|EV-[A-Z0-9-]+)(?![A-Za-z0-9_-])"
)
PURCHASABLE_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(IT-\d{3,}|SK-\d{3,}|RN-CUSTOM-\d{2,}|RN-\d{3,}|TG-\d{2,})(?![A-Za-z0-9_-])"
)
TG_REF_RE = re.compile(r"(?<![A-Za-z0-9_-])(TG-\d{2,})(?![A-Za-z0-9_-])")


class StrictModel(BaseModel):
    """Base model forbidding unregistered/misspelled fields so YAML data is never silently dropped."""

    model_config = ConfigDict(extra="forbid")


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

class DecisionRecord(StrictModel):
    id: str
    title: str
    status: Literal["locked", "provisional", "deprecated"]
    scope: Literal["global", "sim", "real", "trial", "meta"] = "global"
    date: str
    decision: str = ""
    rationale: str
    rejected_alternatives: list[str] = Field(default_factory=list)
    impacts: list[str] = Field(default_factory=list)


class DeprecatedTerm(StrictModel):
    pattern: str
    reason: str
    replacement: str
    adr_id: str | None = None
    severity: Literal["warn", "err"] = "warn"


class GlossaryData(StrictModel):
    terms: dict[str, str] = Field(default_factory=dict)
    diegetic_rules: list[str] = Field(default_factory=list)
    deprecated_terms: list[DeprecatedTerm] = Field(default_factory=list)


class Location(StrictModel):
    id: str
    name: str
    realm: Literal["sim", "real", "trial"]
    zone: str | None = None
    gravity_g: float = 1.0
    transit_notes: str = ""
    paper_policy: str = ""
    mining_cap_kg: float | None = None
    notes: str = ""
    required_in_events: bool = False


# ---------------------------------------------------------------------------
# Entities Catalog (IT / SK / RN / TG / SP / BLD / TrialTempItem / StoryArtifact)
# ---------------------------------------------------------------------------

class Item(StrictModel):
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


class StoryArtifact(StrictModel):
    """Non-purchasable plot-critical hardware/relics; strictly segregated from shops."""

    id: str
    name: str
    diegetic_alias: str
    realm: Literal["real", "sim", "dual"]
    origin: str
    summary: str = ""
    rationale: str = ""


class Skill(StrictModel):
    id: str
    name: str
    diegetic_hint: str
    tier: Literal["R0", "R1", "R2", "R3"]
    channel: str = "人本"
    price_hive_coin: int
    unlock_rule: str = ""
    limitations: str = ""
    rationale: str = ""


_GRADE_TO_TIER: dict[str, Literal["R1", "R2", "R3"]] = {
    "初等": "R1",
    "中等": "R2",
    "高等": "R3",
}
_GRADE_TO_IO_SPEC: dict[str, Literal["1进1出", "2进2出", "3进0出"]] = {
    "初等": "1进1出",
    "中等": "2进2出",
    "高等": "3进0出",
}
_GRADE_ALLOWED_PATTERNS: dict[str, tuple[str, ...]] = {
    "初等": ("邻", "间", "对"),
    "中等": ("邻", "间", "对"),
    "高等": ("连", "均", "偏"),
}


class CoherentRelayBonus(StrictModel):
    power_gain_ratio: float = Field(ge=1.15, le=1.35)
    cooldown_reduction_ratio: float = Field(ge=0.10, le=0.30)
    phase_jitter_suppression: float = Field(ge=0.20, le=0.50)
    downstream_synergy: str


class Rune(StrictModel):
    id: str
    name: str
    diegetic_alias: str
    grade: Literal["初等", "中等", "高等"]
    channel: Literal["精神", "坚韧", "繁育", "心灵", "力量", "元素"]
    sub_role: str | None = None
    port_pattern: Literal["邻", "间", "对", "连", "均", "偏"]
    manufacturing_source: Literal["queen_fab", "ape_relic", "hybrid", "protagonist_custom"]
    is_unique_singleton: bool = False
    craftable_or_modifiable_by_protagonist: bool = False
    parent_rune_id: str | None = None
    price_new_ep: int | None = None
    price_refurb_ep: int | None = None
    price_black_raw_ep: int | None = None
    integrity_floor_overclock: float = 0.75
    coherent_relay_bonus: CoherentRelayBonus | None = None
    granted_capability: str = ""
    heat_load: Literal["low", "medium", "high"] = "low"
    is_cooling: bool = False
    eci_weight: float = Field(default=1.0, ge=0.0, le=50.0)
    summary: str = ""
    rationale: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def tier(self) -> Literal["R1", "R2", "R3"]:
        return _GRADE_TO_TIER[self.grade]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def io_spec(self) -> Literal["1进1出", "2进2出", "3进0出"]:
        return _GRADE_TO_IO_SPEC[self.grade]

    @model_validator(mode="after")
    def validate_port_pattern(self) -> "Rune":
        exp_pats = _GRADE_ALLOWED_PATTERNS[self.grade]
        if self.port_pattern not in exp_pats:
            raise ValueError(f"{self.id}: {self.grade}符文端口构型须为 {'/'.join(exp_pats)}，当前为 {self.port_pattern}")
        if self.coherent_relay_bonus is not None and self.grade != "中等":
            raise ValueError(f"{self.id}: 仅中等符文允许配置 coherent_relay_bonus，当前品阶为 {self.grade}")
        return self

    @field_validator("is_unique_singleton")
    @classmethod
    def no_singleton_runes(cls, v: bool) -> bool:
        if v:
            raise ValueError("ADR-001 violation: Runes must not be unique singletons.")
        return v


class TrialTempItem(StrictModel):
    id: str
    name: str
    trial_id: str
    tier: Literal["R0", "R1"] = "R0"
    consumable: bool = True
    summary: str = ""


class Gear(StrictModel):
    id: str
    name: str = ""
    diegetic_alias: str = ""
    mirror_of: str | None = None
    category: str
    price_ep: int
    summary: str = ""


class Species(StrictModel):
    id: str
    name: str
    diegetic_alias: str
    zone: str
    threat_tier: str
    crystal_yield_kg: str = ""
    summary: str = ""


class Build(StrictModel):
    id: str
    name: str
    archetype: str
    core_entities: list[str] = Field(default_factory=list)
    sim_loadout: list[str] = Field(default_factory=list)
    real_loadout: list[str] = Field(default_factory=list)
    realm_note: str = ""
    counters: list[str] = Field(default_factory=list)
    summary: str = ""


# ---------------------------------------------------------------------------
# Characters (Frontmatter MD for core/rivals + YAML for minor NPC pools)
# ---------------------------------------------------------------------------

class CharacterDoc(StrictModel):
    id: str
    tier: Literal["core", "key", "ally", "faction", "rival"] = "key"
    name: str
    role: str
    faction: str
    initial_phase: int = 0
    initial_phase_mod8: int | None = None
    paper_policy: str = ""
    forbidden_speech_patterns: list[str] = Field(default_factory=list)
    forbidden_keywords: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    source_path: str = ""
    body_md: str = ""


class NpcPoolEntry(StrictModel):
    id: str
    name: str
    role: str
    debut_trial: str
    fate: str = ""
    hooks: str = ""


# ---------------------------------------------------------------------------
# Trials (Frontmatter MD with layered master / volume / detail sync)
# ---------------------------------------------------------------------------

class TrialDoc(StrictModel):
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
    slot_label: str = ""
    roster_summary: str = ""
    master_summary: str = ""
    source_path: str = ""
    body_md: str = ""

    def extract_volume_layer(self) -> str:
        """Extract the `<!-- layer:volume:start --> ... <!-- layer:volume:end -->` block for volume outline sync."""
        m = VOLUME_LAYER_RE.search(self.body_md)
        return m.group(1).strip() if m else ""


# ---------------------------------------------------------------------------
# Unified Event Sourcing + Ledger Stream
# ---------------------------------------------------------------------------

class CurrencyDelta(StrictModel):
    currency: Literal["credit", "hive_coin", "energy_point", "medical_debt"]
    amount: int
    reason: str = ""


class RuneStateDelta(StrictModel):
    rune_id: str
    action: Literal["acquire", "modify", "overclock", "repair", "destroy"]
    instance_no: int | None = None
    refurb_channel: Literal["official", "black"] | None = None
    integrity_after: float | None = None
    notes: str = ""


class EventEffect(StrictModel):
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


class WorldEvent(StrictModel):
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
    brief_start: str = ""
    summary: str = ""

    @model_validator(mode="after")
    def validate_chapter_order(self) -> "WorldEvent":
        if self.chapter_end < self.chapter_start:
            raise ValueError(f"Event {self.id}: chapter_end < chapter_start")
        return self


# ---------------------------------------------------------------------------
# Foreshadowing with Spoiler-Free Horizon
# ---------------------------------------------------------------------------

class CharacterBelief(StrictModel):
    character_id: str
    from_ch: int
    to_ch: int
    belief: str

    @model_validator(mode="after")
    def validate_range(self) -> "CharacterBelief":
        if self.to_ch < self.from_ch:
            raise ValueError(f"CharacterBelief {self.character_id}: to_ch ({self.to_ch}) < from_ch ({self.from_ch})")
        return self


class Foreshadowing(StrictModel):
    id: str
    title: str
    evidence_tier: Literal["E0", "E1", "E2"]
    planted_ch: int | None = None
    planted_event: str | None = None
    last_reinforced_ch: int | None = None
    reinforced_chs: list[int] = Field(default_factory=list)
    reinforced_events: list[str] = Field(default_factory=list)
    target_payoff_ch: int | None = None
    payoff_event: str | None = None
    truth_revealed_ch: int | None = None
    truth_revealed_event: str | None = None
    resolved_ch: int | None = None
    resolved_event: str | None = None
    truth_author_only: str
    character_beliefs: list[CharacterBelief] = Field(default_factory=list)
    status: Literal["open", "partial", "resolved", "intentionally_open"] = "open"

    @model_validator(mode="after")
    def validate_planted_anchor(self) -> "Foreshadowing":
        if self.planted_ch is None and not self.planted_event:
            raise ValueError(f"Foreshadowing {self.id}: must specify planted_ch or planted_event")
        return self

    def resolve_planted_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int:
        """Resolve planted chapter, preferring referenced planted_event.chapter_start."""
        if self.planted_event and events_by_id and self.planted_event in events_by_id:
            return events_by_id[self.planted_event].chapter_start
        if self.planted_ch is not None:
            return self.planted_ch
        raise ValueError(f"Foreshadowing {self.id}: unable to resolve planted_ch (planted_event={self.planted_event})")

    def resolve_payoff_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int | None:
        """Resolve target payoff chapter, preferring referenced payoff_event.chapter_end."""
        if self.payoff_event and events_by_id and self.payoff_event in events_by_id:
            return events_by_id[self.payoff_event].chapter_end
        return self.target_payoff_ch

    def resolve_truth_revealed_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int | None:
        """Resolve truth-revealed chapter, preferring referenced truth_revealed_event.chapter_end."""
        if self.truth_revealed_event and events_by_id and self.truth_revealed_event in events_by_id:
            return events_by_id[self.truth_revealed_event].chapter_end
        return self.truth_revealed_ch

    def resolve_resolved_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int | None:
        """Resolve resolved chapter, preferring referenced resolved_event.chapter_end."""
        if self.resolved_event and events_by_id and self.resolved_event in events_by_id:
            return events_by_id[self.resolved_event].chapter_end
        return self.resolved_ch

    def resolve_reinforced_chs(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> list[int]:
        """Resolve all reinforcement chapters from both explicit chapters and reinforced_events."""
        chs: list[int] = list(self.reinforced_chs)
        if self.last_reinforced_ch is not None:
            chs.append(self.last_reinforced_ch)
        if events_by_id:
            for eid in self.reinforced_events:
                if eid in events_by_id:
                    chs.append(events_by_id[eid].chapter_end)
        return sorted(set(chs))

    def last_touch_at(self, at_ch: int, events_by_id: Mapping[str, WorldEvent] | None = None) -> int:
        """Return the latest reinforcement chapter <= at_ch (or planted_ch)."""
        candidates = [self.resolve_planted_ch(events_by_id)]
        for ch in self.resolve_reinforced_chs(events_by_id):
            if ch <= at_ch:
                candidates.append(ch)
        return max(candidates)


# ---------------------------------------------------------------------------
# Aggregated SSOT World Container + Referential Integrity Validator
# ---------------------------------------------------------------------------

class ForeshadowingOps(StrictModel):
    plant: list[str] = Field(default_factory=list)
    reinforce: list[str] = Field(default_factory=list)
    payoff: list[str] = Field(default_factory=list)


class ChapterDoc(StrictModel):
    chapter: int
    title: str
    volume: Literal[1, 2, 3] = 1
    week: str = ""
    realm: Literal["sim", "real", "trial"] = "sim"
    pov: str = "CHR-LU-CHEN"
    location: str = ""
    characters_present: list[str] = Field(default_factory=list)
    foreshadowing_touched: list[str] = Field(default_factory=list)
    foreshadowing_ops: ForeshadowingOps | None = None
    items_used: list[str] = Field(default_factory=list)
    summary: str = ""
    cliffhanger: str = ""
    status: Literal["template", "draft", "revised", "final"] = "template"
    body_md: str = ""
    source_path: str = ""

    def all_foreshadowing_ids(self) -> list[str]:
        ids = list(self.foreshadowing_touched)
        if self.foreshadowing_ops:
            ids.extend(self.foreshadowing_ops.plant)
            ids.extend(self.foreshadowing_ops.reinforce)
            ids.extend(self.foreshadowing_ops.payoff)
        return list(dict.fromkeys(ids))


class WorldData(StrictModel):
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

    def events_by_id(self) -> dict[str, WorldEvent]:
        return {ev.id: ev for ev in self.events}

    def volume_ranges(self) -> dict[int, tuple[int, int]]:
        """Return {1: (1, v1_end), 2: (v1_end+1, v2_end), 3: (v2_end+1, total_ch)} from constants.yaml."""
        tl = self.constants.get("timeline", {})
        total_ch = int(tl.get("total_chapters", 1024))
        vc = tl.get("volume_chapters", {})
        v1_end = int(vc.get("vol1", 250))
        v2_end = v1_end + int(vc.get("vol2", 454))
        return {1: (1, v1_end), 2: (v1_end + 1, v2_end), 3: (v2_end + 1, total_ch)}

    def volume_for_chapter(self, ch: int) -> int:
        for vol, (lo, hi) in self.volume_ranges().items():
            if lo <= ch <= hi:
                return vol
        return 3

    @model_validator(mode="after")
    def hydrate_foreshadowing_chapters(self) -> "WorldData":
        """Populate fallback chapter fields from referenced Event IDs on load for seamless attribute access."""
        ev_map = self.events_by_id()
        for f in self.foreshadowing.values():
            if f.planted_event and f.planted_event in ev_map:
                f.planted_ch = ev_map[f.planted_event].chapter_start
            if f.payoff_event and f.payoff_event in ev_map:
                f.target_payoff_ch = ev_map[f.payoff_event].chapter_end
            if f.truth_revealed_event and f.truth_revealed_event in ev_map:
                f.truth_revealed_ch = ev_map[f.truth_revealed_event].chapter_end
            if f.resolved_event and f.resolved_event in ev_map:
                f.resolved_ch = ev_map[f.resolved_event].chapter_end
        return self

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

    def all_known_ids(self) -> set[str]:
        return (
            self.all_entity_ids()
            | self.all_character_ids()
            | set(self.locations.keys())
            | set(self.foreshadowing.keys())
            | {ev.id for ev in self.events}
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
            if it.real_world_equivalent:
                for m in TG_REF_RE.finditer(it.real_world_equivalent):
                    tg_id = m.group(1)
                    if tg_id not in self.gear:
                        errors.append(f"Item {it.id} real_world_equivalent references unknown gear {tg_id}")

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
            for eid in b.core_entities + b.sim_loadout + b.real_loadout:
                if eid not in ent_ids:
                    errors.append(f"Build {b.id} references unknown entity {eid}")
            # Real-world loadout must NEVER contain simulated items (IT-*) or skills (SK-*)
            for eid in b.real_loadout:
                if eid in self.items or eid in self.skills:
                    errors.append(
                        f"Build {b.id} real_loadout illegally contains simulated-only entity {eid}"
                    )

        seen_event_ids: set[str] = set()
        mounted_trials: set[str] = set()

        for ev in self.events:
            if ev.id in seen_event_ids:
                errors.append(f"Duplicate event id: {ev.id}")
            seen_event_ids.add(ev.id)
            if ev.trial_id:
                if ev.trial_id not in self.trials:
                    errors.append(f"Event {ev.id} references unknown trial_id {ev.trial_id}")
                else:
                    mounted_trials.add(ev.trial_id)
                    tr = self.trials[ev.trial_id]
                    if (ev.chapter_start, ev.chapter_end) != (tr.chapter_start, tr.chapter_end):
                        errors.append(
                            f"Event {ev.id} chapter range ({ev.chapter_start}-{ev.chapter_end}) "
                            f"does not match trial {tr.id} ({tr.chapter_start}-{tr.chapter_end})"
                        )
            if ev.location_id and ev.location_id not in self.locations:
                errors.append(f"Event {ev.id} references unknown location_id {ev.location_id}")
            for pid in ev.participants:
                if pid not in char_ids:
                    errors.append(f"Event {ev.id} references unknown participant {pid}")
            for fid in ev.foreshadowing_refs:
                if fid not in self.foreshadowing:
                    errors.append(f"Event {ev.id} references unknown foreshadowing {fid}")
            participant_set = set(ev.participants)
            for eff in ev.entry_effects + ev.effects:
                if eff.character_id not in char_ids:
                    errors.append(f"Event {ev.id} effect references unknown character {eff.character_id}")
                elif participant_set and eff.character_id not in participant_set:
                    errors.append(f"Event {ev.id} effect targets non-participant {eff.character_id}")
                for iid in eff.add_items + eff.remove_items:
                    if (
                        iid not in self.items
                        and iid not in self.trial_temp_items
                        and iid not in self.story_artifacts
                    ):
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

                # Check purchase-to-inventory reconciliation: if a negative currency reason mentions buying an entity ID,
                # verify that entity was actually added/acquired in the same effect.
                acquired_ids = (
                    set(eff.add_items)
                    | set(eff.add_skills)
                    | set(eff.add_gear)
                    | {rc.rune_id for rc in eff.rune_changes if rc.action == "acquire"}
                )
                for cd in eff.currencies:
                    if cd.amount < 0 and any(kw in cd.reason for kw in ("购入", "首购", "合购", "自造", "买断")):
                        for m in PURCHASABLE_ID_RE.finditer(cd.reason):
                            mentioned = m.group(1)
                            if mentioned not in acquired_ids:
                                errors.append(
                                    f"Ledger mismatch at {ev.id} ({eff.character_id}): paid {cd.amount} {cd.currency} "
                                    f"for {mentioned} ('{cd.reason}') without acquiring it"
                                )

        for tid in sorted(set(self.trials.keys()) - mounted_trials):
            errors.append(f"Trial {tid} is not mounted by any WorldEvent.trial_id")

        for f in self.foreshadowing.values():
            if f.planted_event and f.planted_event not in seen_event_ids:
                errors.append(f"Foreshadowing {f.id} references unknown planted_event {f.planted_event}")
            for reid in f.reinforced_events:
                if reid not in seen_event_ids:
                    errors.append(f"Foreshadowing {f.id} references unknown reinforced_event {reid}")
            if f.payoff_event and f.payoff_event not in seen_event_ids:
                errors.append(f"Foreshadowing {f.id} references unknown payoff_event {f.payoff_event}")
            if f.truth_revealed_event and f.truth_revealed_event not in seen_event_ids:
                errors.append(f"Foreshadowing {f.id} references unknown truth_revealed_event {f.truth_revealed_event}")
            if f.resolved_event and f.resolved_event not in seen_event_ids:
                errors.append(f"Foreshadowing {f.id} references unknown resolved_event {f.resolved_event}")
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


def _load_merged_list_by_id(paths: list[Path], model_cls: type[Any]) -> dict[str, Any]:
    """Load and merge entity lists across split domain YAML files, rejecting cross-file duplicate IDs."""
    merged: dict[str, Any] = {}
    for path in paths:
        for obj_id, obj in _load_list_by_id(path, model_cls).items():
            if obj_id in merged:
                raise ValueError(f"Duplicate ID {obj_id} across split entity files ({path})")
            merged[obj_id] = obj
    return merged


def load_world(root: Path) -> WorldData:
    data_dir = get_data_dir(root)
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
