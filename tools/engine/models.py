"""Pure Pydantic v2 data models and shared ID patterns for Beehive World Engine."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal
import re

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator


ENTITY_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_-])("
    r"IT-\d{3,}|SK-SIG-\d{2,}|SK-\d{3,}|RN-CUSTOM-\d{2,}|RN-\d{3,}|"
    r"TG-\d{2,}|SP-\d{2,}|BLD-[A-Z0-9-]+|TTI-\d{3,}|ART-\d{2,}|"
    r"CHR-[A-Z0-9-]+|LOC-[A-Z0-9-]+|F-[A-Z0-9-]+|EV-[A-Z0-9-]+"
    r")(?![A-Za-z0-9_-])"
)
PURCHASABLE_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(IT-\d{3,}|SK-\d{3,}|RN-CUSTOM-\d{2,}|RN-\d{3,}|TG-\d{2,})(?![A-Za-z0-9_-])"
)
TG_REF_RE = re.compile(r"(?<![A-Za-z0-9_-])(TG-\d{2,})(?![A-Za-z0-9_-])")

RUNE_CHANNELS: tuple[str, ...] = ("精神", "坚韧", "繁育", "心灵", "力量", "元素")

_SUMMARY_SECTION_RE = re.compile(r"^##\s*核心摘要\s*\n(.*?)(?=\n##\s|\Z)", re.DOTALL | re.MULTILINE)


class StrictModel(BaseModel):
    """Base model forbidding unregistered/misspelled fields so YAML data is never silently dropped."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# ADR, Glossary & Locations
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
    harvest_cap_kg: float | None = None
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
    shop_shelf: Literal["动能", "热能", "道具", "其他", "场景衍生"]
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
    physiology: str = ""
    sensory_cues: str = ""
    weaknesses: str = ""
    counters: str = ""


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
# Characters & Trials (YAML metadata in canon/, prose in bible/)
# ---------------------------------------------------------------------------

class CharacterDoc(StrictModel):
    id: str
    tier: Literal["core", "key", "ally", "faction", "rival"] = "key"
    name: str
    role: str
    faction: str
    initial_phase: int = 0
    paper_policy: str = ""
    forbidden_speech_patterns: list[str] = Field(default_factory=list)
    forbidden_keywords: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    prose_path: str = ""
    source_path: str = ""
    body_md: str = ""


class NpcPoolEntry(StrictModel):
    id: str
    name: str
    role: str
    debut_trial: str
    fate: str = ""
    hooks: str = ""


class TrialDoc(StrictModel):
    id: str
    name: str
    volume: Literal[1, 2, 3]
    phase: int
    week: str = ""
    event_id: str = ""
    chapter_start: int = 0
    chapter_end: int = 0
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
    prose_path: str = ""
    source_path: str = ""
    body_md: str = ""

    def extract_summary_block(self) -> str:
        """Extract the `## 核心摘要` section from bible/trials/*.md for reader-view assembly."""
        m = _SUMMARY_SECTION_RE.search(self.body_md)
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


class WorldEvent(StrictModel):
    card_teams: list[list[str]] = Field(default_factory=list)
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
        seen = set()
        for team in self.card_teams:
            if self.event_type not in ("trial", "mission") or not 2 <= len(team) <= 6:
                raise ValueError("Team card requires a task and 2–6 members")
            for member in team:
                if member in seen or member not in self.participants:
                    raise ValueError(f"Invalid card member {member} at {self.id}")
                seen.add(member)
        if self.chapter_end < self.chapter_start:
            raise ValueError(f"Event {self.id}: chapter_end < chapter_start")
        return self


# ---------------------------------------------------------------------------
# Foreshadowing & Stage 4 Chapters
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
        if self.planted_event and events_by_id and self.planted_event in events_by_id:
            return events_by_id[self.planted_event].chapter_start
        if self.planted_ch is not None:
            return self.planted_ch
        raise ValueError(f"Foreshadowing {self.id}: unable to resolve planted_ch (planted_event={self.planted_event})")

    def resolve_payoff_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int | None:
        if self.payoff_event and events_by_id and self.payoff_event in events_by_id:
            return events_by_id[self.payoff_event].chapter_end
        return self.target_payoff_ch

    def resolve_truth_revealed_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int | None:
        if self.truth_revealed_event and events_by_id and self.truth_revealed_event in events_by_id:
            return events_by_id[self.truth_revealed_event].chapter_end
        return self.truth_revealed_ch

    def resolve_resolved_ch(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> int | None:
        if self.resolved_event and events_by_id and self.resolved_event in events_by_id:
            return events_by_id[self.resolved_event].chapter_end
        return self.resolved_ch

    def resolve_reinforced_chs(self, events_by_id: Mapping[str, WorldEvent] | None = None) -> list[int]:
        chs: list[int] = list(self.reinforced_chs)
        if self.last_reinforced_ch is not None:
            chs.append(self.last_reinforced_ch)
        if events_by_id:
            for eid in self.reinforced_events:
                if eid in events_by_id:
                    chs.append(events_by_id[eid].chapter_end)
        return sorted(set(chs))

    def last_touch_at(self, at_ch: int, events_by_id: Mapping[str, WorldEvent] | None = None) -> int:
        candidates = [self.resolve_planted_ch(events_by_id)]
        for ch in self.resolve_reinforced_chs(events_by_id):
            if ch <= at_ch:
                candidates.append(ch)
        return max(candidates)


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
    pov: str = ""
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


# ---------------------------------------------------------------------------
# Aggregated World Container
# ---------------------------------------------------------------------------

class WorldData(StrictModel):
    decisions: dict[str, DecisionRecord]
    constants: dict[str, Any]
    project: dict[str, Any] = Field(default_factory=dict)
    compiled_notes: dict[str, Any] = Field(default_factory=dict)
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

    def protagonist_id(self) -> str:
        proj = self.project or self.constants.get("project", {})
        return str(proj.get("protagonist_id", "CHR-LU-CHEN"))

    def default_location_for_volume(self, vol: int) -> str:
        proj = self.project or self.constants.get("project", {})
        locs = proj.get("default_locations_by_volume", {})
        return str(locs.get(vol, locs.get(str(vol), "")))

    def volume_ranges(self) -> dict[int, tuple[int, int]]:
        tl = self.constants.get("timeline", {})
        total_ch = int(tl.get("total_chapters", 1024))
        vc = tl.get("volume_chapters", {})
        v1_end = int(vc.get("vol1", 240))
        v2_end = v1_end + int(vc.get("vol2", 514))
        return {1: (1, v1_end), 2: (v1_end + 1, v2_end), 3: (v2_end + 1, total_ch)}

    def volume_for_chapter(self, ch: int) -> int:
        for vol, (lo, hi) in self.volume_ranges().items():
            if lo <= ch <= hi:
                return vol
        return 3

    @model_validator(mode="after")
    def hydrate_event_bound_chapters(self) -> "WorldData":
        """Single-owner chapter hydration: trials and foreshadowing derive chapter bounds from events."""
        ev_map = self.events_by_id()
        for tr in self.trials.values():
            if tr.event_id and tr.event_id in ev_map:
                ev = ev_map[tr.event_id]
                tr.chapter_start = ev.chapter_start
                tr.chapter_end = ev.chapter_end
                tr.week = ev.week
                tr.participants = list(ev.participants)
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
