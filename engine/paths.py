"""Centralized repository path layout for Beehive's asset domains.

Domains:
- ``data/``: 100% structured YAML SSOT (zero long-form Markdown prose)
- ``story/``: 100% human-authored Markdown (``lore/``, ``outlines/``, ``characters/``, ``trials/``, ``chapters/``, ``WRITING_GUIDE.md``)
- ``dist/``: gitignored on-demand read-only views built by ``beehive build``
- ``engine/`` & ``tests/``: lean tooling, anti-drift gates, and invariant tests (optional ``engine/sim/``)
"""

from __future__ import annotations

from pathlib import Path

DATA_REL = "data"
STORY_REL = "story"
LORE_REL = "story/lore"
OUTLINES_REL = "story/outlines"
CHARACTERS_STORY_REL = "story/characters"
TRIALS_STORY_REL = "story/trials"
CHAPTERS_REL = "story/chapters"
WRITING_GUIDE_REL = "story/WRITING_GUIDE.md"
DIST_REL = "dist"

AUDIT_SCAN_DIRS: tuple[str, ...] = (
    "data/entities",
    "data/events",
    "data/npcs",
    LORE_REL,
    OUTLINES_REL,
    CHARACTERS_STORY_REL,
    TRIALS_STORY_REL,
    CHAPTERS_REL,
)

# Narrative files checked for bare chapter numbers & version patch footnotes (exempts chapters/ prose)
NARRATIVE_ANTI_DRIFT_PATHS: tuple[str, ...] = (
    OUTLINES_REL,
    TRIALS_STORY_REL,
    CHARACTERS_STORY_REL,
    WRITING_GUIDE_REL,
)


def data_dir(root: Path) -> Path:
    return root / DATA_REL


def story_dir(root: Path) -> Path:
    return root / STORY_REL


def lore_dir(root: Path) -> Path:
    return root / LORE_REL


def outlines_dir(root: Path) -> Path:
    return root / OUTLINES_REL


def story_characters_dir(root: Path) -> Path:
    return root / CHARACTERS_STORY_REL


def story_trials_dir(root: Path) -> Path:
    return root / TRIALS_STORY_REL


def chapters_dir(root: Path) -> Path:
    return root / CHAPTERS_REL


def writing_guide_path(root: Path) -> Path:
    return root / WRITING_GUIDE_REL


def dist_dir(root: Path) -> Path:
    return root / DIST_REL
