from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from quantcompile.config import Settings
from quantcompile.workspace import Workspace


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", job_workers=1)


@pytest.fixture
def workspace(settings: Settings) -> Iterator[Workspace]:
    opened = Workspace.open(settings)
    try:
        yield opened
    finally:
        opened.close()
