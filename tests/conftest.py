"""Shared pytest fixtures for Beehive World Engine."""

from pathlib import Path
import pytest

from engine.loader import load_world
from engine.models import WorldData

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def world() -> WorldData:
    """Load and validate the real repository WorldData once per test session."""
    return load_world(REPO_ROOT)
