"""Realistic column types and scale without depending on proprietary files."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from quantcompile.datasets.models import MAX_BYTES, MAX_PARQUET_BYTES, Columns, DatasetImport
from quantcompile.datasets.parquet import GROUP_ROWS, normalize_parquet
from quantcompile.datasets.reader import read_bars, read_timeline
from quantcompile.errors import InvalidRequestError
from quantcompile.workspace import Workspace

OPTIONS = DatasetImport(
    symbol="TEST",
    venue="spot",
    timeframe="1m",
    timezone="UTC",
    timestamp_convention="bar_open",
    source="generated",
    license="private",
    columns=Columns(
        timestamp="time", open="open", high="high", low="low", close="close", volume="volume"
    ),
)


def _bars(minutes: list[int], **overrides: Any) -> Any:
    n = len(minutes)
    return pa.table(
        {
            "time": pa.array([i * 60_000 for i in minutes], pa.timestamp("ms", "UTC")),
            "trades": pa.array([3] * n, pa.uint64()),
            "volume": [4_567_890_000.0] * n,
            "low": [0.01] * n,
            "close": [1.17] * n,
            "high": [1.25] * n,
            "open": [0.29] * n,
            **overrides,
        }
    )


def test_projected_large_upload_and_verified_inclusive_window(
    client: TestClient, workspace: Workspace
) -> None:
    n = 200_000
    minutes = [i if i < GROUP_ROWS else i + 3 for i in range(n)]
    out = pa.BufferOutputStream()
    pq.write_table(_bars(minutes), out, compression="NONE", use_dictionary=False)
    source = out.getvalue().to_pybytes()
    assert MAX_BYTES < len(source) <= MAX_PARQUET_BYTES
    project = client.post("/api/v1/projects", json={"name": "Minute data"}).json()
    url = f"/api/v1/projects/{project['id']}/datasets"
    response = client.post(
        url,
        files={"file": ("market.parquet", source)},
        data={"declaration": OPTIONS.model_dump_json()},
    )
    assert response.status_code == 201, response.text
    version, report = response.json()["version"], response.json()["report"]
    assert version["declaration"]["source_format"] == "parquet"
    assert version["csv_sha256"] == hashlib.sha256(source).hexdigest()
    assert workspace.artifacts.verify(version["csv_sha256"])
    assert report["rows"] == n
    assert report["missing_bars"] == 3
    assert len(report["gaps"]) == 1
    assert len(report["preview"]) == 5
    assert report["preview"][0]["open"] == "0.29"
    assert len(response.content) < 4096
    assert client.get(f"{url}/{version['id']}").json() == response.json()
    digest = version["parquet_sha256"]
    normalized = workspace.artifacts.path(digest)
    assert normalized.stat().st_size < len(source) // 4
    start = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(minutes=GROUP_ROWS - 2)
    end = start + timedelta(minutes=6)
    window = read_bars(normalized, digest, start, end)
    assert [bar.timestamp - start for bar in window] == [timedelta(minutes=i) for i in (0, 1, 5, 6)]
    assert window[0].close == Decimal("1.17")
    assert window[0].volume == 4_567_890_000
    split = read_timeline(normalized, digest, start, end, window[2].timestamp)
    assert split == (4, 2, window[1].timestamp)
    assert not list(workspace.settings.scratch_dir.iterdir())
    # Damage outside the query must not be hidden by row-group pruning.
    with normalized.open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(InvalidRequestError, match="hash"):
        read_bars(normalized, digest, start, end)


def test_scale_fallback_is_lossless_across_batches(tmp_path: Path) -> None:
    n = GROUP_ROWS + 1
    source, output = tmp_path / "source.parquet", tmp_path / "out.parquet"
    value = Decimal("1.000000000000000001")
    table = _bars(
        list(range(1, n + 1)),
        close=[1.17] * (n - 1) + [1.123456789012345],
        volume=[Decimal(10)] * (n - 1) + [value],
    )
    opts = OPTIONS.model_copy(update={"timestamp_convention": "bar_close"})
    hashes = set()
    for size in (1000, n):
        pq.write_table(table, source, row_group_size=size)
        report = normalize_parquet(source, opts, output)
        assert report.first_timestamp == datetime(1970, 1, 1, tzinfo=UTC)
        digest = hashlib.sha256(output.read_bytes()).hexdigest()
        hashes.add(digest)
        [last] = read_bars(output, digest, report.last_timestamp, report.last_timestamp)
        assert last.close == Decimal("1.123456789012345")
        assert last.volume == value
    assert len(hashes) == 1


@pytest.mark.parametrize(
    ("columns", "code"),
    [
        ({"open": [float("nan")]}, "invalid_number"),
        ({"open": [float("inf")]}, "invalid_number"),
        ({"volume": [1e-19]}, "invalid_number"),
        ({"low": [0]}, "invalid_ohlc"),
        ({"volume": [-1]}, "negative_volume"),
        ({"close": [1.26]}, "invalid_ohlc"),
        ({"open": [None]}, "invalid_parquet"),
        ({"time": ["not a timestamp"]}, "invalid_timestamp"),
        ({"time": pa.array([1], pa.timestamp("ns", "UTC"))}, "invalid_parquet"),
    ],
)
def test_invalid_values_are_not_rounded_or_repaired(
    tmp_path: Path, columns: dict[str, Any], code: str
) -> None:
    source = tmp_path / "input"
    pq.write_table(_bars([0], **columns), source)
    with pytest.raises(InvalidRequestError) as error:
        normalize_parquet(source, OPTIONS, tmp_path / "output")
    assert error.value.code == code


@pytest.mark.parametrize(
    ("minutes", "code"),
    [([1, 1], "duplicate_timestamp"), ([1, 0], "unsorted"), ([1, 2], "off_interval")],
)
def test_chronology_is_validated(tmp_path: Path, minutes: list[int], code: str) -> None:
    source = tmp_path / "input"
    pq.write_table(_bars(minutes), source, row_group_size=1)
    options = OPTIONS.model_copy(update={"timeframe": "5m"})
    with pytest.raises(InvalidRequestError) as error:
        normalize_parquet(source, options, tmp_path / "output")
    assert error.value.code == code


def test_rejected_parquet_is_not_published(client: TestClient, workspace: Workspace) -> None:
    project = client.post("/api/v1/projects", json={"name": "Rejected"}).json()
    url = f"/api/v1/projects/{project['id']}/datasets"
    response = client.post(
        url,
        files={"file": ("market.parquet", b"PAR1invalid")},
        data={"declaration": OPTIONS.model_dump_json()},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parquet"
    assert client.get(url).json()["items"] == []
    assert not list(workspace.artifacts.digests())
    assert not list(workspace.settings.scratch_dir.iterdir())
    headers = {"Content-Length": str(MAX_PARQUET_BYTES + 2 * 1024**2)}
    assert client.post(url, headers=headers, files={"file": ("x", b"x")}).status_code == 413
    headers["Content-Length"] = str(MAX_PARQUET_BYTES)
    assert client.post("/api/v1/projects", headers=headers).status_code == 413
