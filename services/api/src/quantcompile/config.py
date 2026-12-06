"""Runtime settings and the location of user data."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

APP_DIR_NAME: Final = "QuantCompile"
DATA_DIR_ENV: Final = "QUANTCOMPILE_DATA_DIR"
DEFAULT_PORT: Final = 8765
MIB: Final = 1024 * 1024


def default_data_dir(
    env: Mapping[str, str] = os.environ, platform: str = sys.platform, home: Path | None = None
) -> Path:
    """Per-user application-data directory, outside installation and source directories."""
    if override := env.get(DATA_DIR_ENV):
        return Path(override)
    home = home or Path.home()
    if platform == "win32":
        base = env.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(base) / APP_DIR_NAME
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_DIR_NAME
    base = env.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    return Path(base) / APP_DIR_NAME.lower()


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    job_workers: int = 2
    max_pdf_bytes: int = 50 * MIB
    max_pdf_pages: int = 1_000
    extraction_timeout_seconds: float = 120.0
    extraction_memory_bytes: int = 1024 * MIB
    extraction_output_bytes: int = 64 * MIB

    @property
    def database_path(self) -> Path:
        return self.data_dir / "quantcompile.sqlite3"

    @property
    def artifacts_dir(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def scratch_dir(self) -> Path:
        return self.data_dir / "scratch"
