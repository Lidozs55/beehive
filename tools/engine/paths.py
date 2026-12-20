"""Centralized repository path layout for Beehive's 4 clean domains.

Domains:
- ``manuscript/``: 100% human-authored prose (``chapters/``, ``outlines/``, ``worldbuilding/``, ``characters/``, ``trials/``)
- ``canon/``: Pure YAML Single Source of Truth (``constants.yaml``, ``glossary.yaml``, ``characters.yaml``, ``locations.yaml``, ``entities/``, ``npcs/``, ``narrative/``)
- ``docs/``: Process, craft & governance docs (``WRITING_CRAFT.md``, ``WORKFLOW.md``, ``decisions.yaml``, ``BACKLOG.md``)
- ``tools/``: All Python tooling consolidated under one roof (``tools/engine/`` + standalone ``tools/rune_board_sim/``)
- ``dist/``: gitignored on-demand read-only views built mechanically by ``beehive build``
"""

from __future__ import annotations

from pathlib import Path

CANON_REL = "canon"
CANON_NARRATIVE_REL = "canon/narrative"
DOCS_REL = "docs"

MANUSCRIPT_REL = "manuscript"
WORLDBUILDING_REL = "manuscript/worldbuilding"
OUTLINES_REL = "manuscript/outlines"
CHARACTERS_STORY_REL = "manuscript/characters"
TRIALS_STORY_REL = "manuscript/trials"
CHAPTERS_REL = "manuscript/chapters"
WRITING_CRAFT_REL = "docs/WRITING_CRAFT.md"
WORKFLOW_REL = "docs/WORKFLOW.md"
DIST_REL = "dist"

AUDIT_SCAN_DIRS: tuple[str, ...] = (
    "canon/entities",
    "canon/npcs",
    "canon/narrative/events",
    WORLDBUILDING_REL,
    OUTLINES_REL,
    CHARACTERS_STORY_REL,
    TRIALS_STORY_REL,
    CHAPTERS_REL,
)

# Narrative files checked for bare chapter numbers & version patch footnotes (exempts chapters/ & chapter beat sheets)
NARRATIVE_ANTI_DRIFT_PATHS: tuple[str, ...] = (
    OUTLINES_REL,
    TRIALS_STORY_REL,
    CHARACTERS_STORY_REL,
    WRITING_CRAFT_REL,
)


def canon_dir(root: Path) -> Path:
    return root / CANON_REL


def narrative_data_dir(root: Path) -> Path:
    return root / CANON_NARRATIVE_REL


def docs_dir(root: Path) -> Path:
    return root / DOCS_REL


def manuscript_dir(root: Path) -> Path:
    return root / MANUSCRIPT_REL


def worldbuilding_dir(root: Path) -> Path:
    return root / WORLDBUILDING_REL


def outlines_dir(root: Path) -> Path:
    return root / OUTLINES_REL


def story_characters_dir(root: Path) -> Path:
    return root / CHARACTERS_STORY_REL


def story_trials_dir(root: Path) -> Path:
    return root / TRIALS_STORY_REL


def chapters_dir(root: Path) -> Path:
    return root / CHAPTERS_REL


def writing_craft_path(root: Path) -> Path:
    return root / WRITING_CRAFT_REL


def workflow_path(root: Path) -> Path:
    return root / WORKFLOW_REL


def dist_dir(root: Path) -> Path:
    return root / DIST_REL
