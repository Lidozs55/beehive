"""Project defaults and compiler display templates loader (backed by canon/project.yaml)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from tools.engine.paths import canon_dir


def load_project_config(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load project defaults and compiled note templates from canon/project.yaml."""
    cfg_path = canon_dir(root) / "project.yaml"
    if not cfg_path.exists():
        return {}, {}
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return dict(data.get("project") or {}), dict(data.get("compiled_notes") or {})
