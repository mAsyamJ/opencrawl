"""Pytest configuration and fixtures."""

import json
import os
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def drips_raw_fixture(fixtures_dir: Path) -> dict:
    with open(fixtures_dir / "drips_raw.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def normalized_fixture(fixtures_dir: Path) -> dict:
    with open(fixtures_dir / "normalized.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def candidates_fixture(fixtures_dir: Path) -> dict:
    with open(fixtures_dir / "candidates.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def tmp_storage(tmp_path: Path) -> Path:
    """Temporary storage directory for pipeline tests."""
    os.environ["CRAWLEE_STORAGE_DIR"] = str(tmp_path)
    return tmp_path
