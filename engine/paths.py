"""Centralized repository path layout for Beehive's asset domains.

Domains:
- ``data/``: machine-validated SSOT (YAML + frontmatter character/trial cards)
- ``story/``: human-authored narrative prose (``lore/``, ``outlines/``, ``chapters/``)
- ``docs/``: author workflow & editorial meta-guides (excluded from in-universe lore lint)
- ``compiled/``: auto-generated read-only views (never hand-edited)
- ``engine/`` & ``tests/``: tooling and invariant tests
"""

from __future__ import annotations

from pathlib import Path

DATA_REL = "data"
STORY_REL = "story"
LORE_REL = "story/lore"
OUTLINES_REL = "story/outlines"
CHAPTERS_REL = "story/chapters"
DOCS_REL = "docs"
COMPILED_REL = "compiled"

AUDIT_SCAN_DIRS: tuple[str, ...] = (
    "data/characters",
    "data/entities",
    "data/events",
    "data/trials",
    LORE_REL,
    OUTLINES_REL,
    CHAPTERS_REL,
)


def data_dir(root: Path) -> Path:
    return root / DATA_REL


def story_dir(root: Path) -> Path:
    return root / STORY_REL


def lore_dir(root: Path) -> Path:
    return root / LORE_REL


def outlines_dir(root: Path) -> Path:
    return root / OUTLINES_REL


def chapters_dir(root: Path) -> Path:
    return root / CHAPTERS_REL


def docs_dir(root: Path) -> Path:
    return root / DOCS_REL


def compiled_dir(root: Path) -> Path:
    return root / COMPILED_REL
