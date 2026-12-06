"""Locations of committed fixture artifacts inside a source checkout."""

from __future__ import annotations

from pathlib import Path
from typing import Final

FIXTURES_ROOT: Final = Path(__file__).resolve().parents[2]
SYNTHETIC_DATASETS_DIR: Final = FIXTURES_ROOT / "datasets" / "synthetic"
PAPERS_DIR: Final = FIXTURES_ROOT / "papers"
SPECIFICATIONS_DIR: Final = FIXTURES_ROOT / "specifications"
