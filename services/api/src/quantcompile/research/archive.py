"""A fixed set of stored members. No extraction, filesystem names or compression from a client."""

from __future__ import annotations

import hashlib
import io
import stat
from importlib.resources import files
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from pydantic import BaseModel, ConfigDict, Field

from quantcompile.backtesting.plans import RunManifest
from quantcompile.config import MIB
from quantcompile.datasets.models import DatasetImport
from quantcompile.errors import InvalidRequestError
from quantcompile.privacy import require_shareable
from quantcompile_contracts.specification import canonical_json, parse_specification

ROOT = "research-package/"
FORMAT = "quantcompile-research-v1"
MAX_PACKAGE = 160 * MIB
LIMITS = {
    "README.md": MIB,
    "LICENSE.txt": MIB,
    "report.md": 4 * MIB,
    "manifest.json": MIB,
    "specification.json": 2 * MIB,
    "strategy.py": MIB,
    "run-config.json": 2 * MIB,
    "environment.lock": MIB,
    "dataset-manifest.json": MIB,
    "metrics.json": MIB,
    "validation.json": 2 * MIB,
    "equity.parquet": 64 * MIB,
    "trades.csv": 32 * MIB,
    "fills.csv": 48 * MIB,
    "dataset.csv": 32 * MIB,
}


class ExportOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    results_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    include_dataset: bool = False
    redistribution_confirmed: bool = False


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def can_include(declaration: DatasetImport, csv_sha256: str) -> bool:
    # The v1 package carries only normalized CSV, not a potentially multi-million-row source.
    if declaration.source_format == "parquet":
        return False
    license_name = declaration.license.strip().casefold()
    if license_name in {"public domain", "cc0", "cc0-1.0"}:
        return True
    sample = files("quantcompile.sample").joinpath("syn-usd-1d.csv")
    return license_name == "mit" and csv_sha256 == digest(sample.read_bytes())


def _names(include: bool) -> set[str]:
    return set(LIMITS) if include else set(LIMITS) - {"dataset.csv"}


def pack(members: dict[str, bytes], manifest: RunManifest) -> bytes:
    members = {
        **members,
        "manifest.json": canonical_json(
            {
                "format": FORMAT,
                # Local page indexes aren't package members. Bind the canonical result instead.
                "run": manifest.model_copy(
                    update={"approved_by": "withheld", "storage": None}
                ).model_dump(mode="json"),
                "files": {name: digest(data) for name, data in members.items()},
            }
        ),
    }
    if set(members) != _names("dataset.csv" in members):
        raise ValueError("Unexpected export layout")
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
        for name, data in sorted(members.items()):
            if len(data) > LIMITS[name] or buffer.tell() + len(data) + 4096 > MAX_PACKAGE:
                raise InvalidRequestError("package_too_large", "Export a smaller backtest window.")
            if name not in {"equity.parquet", "dataset.csv", "trades.csv", "fills.csv"}:
                require_shareable(data.decode())
            info = ZipInfo(ROOT + name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def unpack(raw: bytes) -> tuple[RunManifest, dict[str, bytes]]:
    """Run inside the bounded verifier. Only return data keyed by known, flat names."""
    if len(raw) > MAX_PACKAGE:
        raise ValueError
    members: dict[str, bytes] = {}
    with ZipFile(io.BytesIO(raw)) as archive:
        for info in archive.infolist():
            name = info.filename.removeprefix(ROOT)
            if (
                info.orig_filename != ROOT + name
                or name not in LIMITS
                or name in members
                or not stat.S_ISREG(info.external_attr >> 16)
                or info.flag_bits != 0
                or info.compress_type != ZIP_STORED
                or info.compress_size != info.file_size
                or info.file_size > LIMITS[name]
            ):
                raise ValueError("Invalid package member")
            members[name] = archive.read(info)
    if set(members) != _names("dataset.csv" in members):
        raise ValueError
    index = parse_specification(members.pop("manifest.json").decode())
    if (
        not isinstance(index, dict)
        or set(index) != {"format", "files", "run"}
        or index["format"] != FORMAT
        or index["files"] != {name: digest(data) for name, data in members.items()}
    ):
        raise ValueError
    return RunManifest.model_validate(index["run"]), members
