"""Shared pytest fixtures for Beehive World Engine."""

from pathlib import Path
import pytest

from tools.engine.loader import load_world
from tools.engine.models import WorldData

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def world() -> WorldData:
    """Load and validate the real repository WorldData once per test session."""
    return load_world(REPO_ROOT)
