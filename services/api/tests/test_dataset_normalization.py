from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest

from quantcompile.datasets.models import Columns, DatasetImport
from quantcompile.datasets.normalize import normalize
from quantcompile.errors import InvalidRequestError
from quantcompile_fixtures.paths import SYNTHETIC_DATASETS_DIR

HEADER = "timestamp,open,high,low,close,volume\n"


@pytest.fixture
def options() -> DatasetImport:
    return DatasetImport(
        symbol="SYN/USD",
        venue="synthetic",
        source="fixture",
        license="MIT",
        timezone="UTC",
        timestamp_convention="bar_open",
        timeframe="1d",
        columns=Columns.model_validate({key: key for key in HEADER.strip().split(",")}),
    )


def test_fixture_has_stable_parquet_bytes(options: DatasetImport, tmp_path: Path) -> None:
    output = tmp_path / "bars.parquet"
    data = (SYNTHETIC_DATASETS_DIR / "syn-usd-1d.csv").read_text(encoding="utf-8")
    report = normalize(StringIO(data), options, output)
    assert report.rows == 731
    assert report.missing_bars == 0
    assert report.last_timestamp == datetime(2021, 12, 31, tzinfo=UTC)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    assert digest == "c9dbbf97949e6b055d2418e0caa52d2adad6ba8a9867f0d7fcd49c65498e14b7"
    header, *rows = data.splitlines()
    normalize(StringIO("\n".join([header, *reversed(rows)])), options, output)
    assert hashlib.sha256(output.read_bytes()).hexdigest() == digest


def test_map_sort_convert_and_report_without_filling(
    options: DatasetImport, tmp_path: Path
) -> None:
    options.timezone = "Asia/Jakarta"
    options.timestamp_convention = "bar_close"
    options.columns.timestamp = "local, time"
    options.columns.volume = "qty"
    data = StringIO(
        'extra,qty,"local, time",close,low,open,high\n'
        "x,1,2024-01-05 07:00,2,1,2,3\n"
        "y,0,2024-01-02T07:00:00+07:00,2,1,1.000000000000000001,3\n"
    )
    output = tmp_path / "bars.parquet"
    report = normalize(data, options, output)
    assert report.rows == 2
    assert report.missing_bars == 2
    assert report.gaps[0].first_missing == datetime(2024, 1, 2, tzinfo=UTC)
    assert report.preview[0].open == "1.000000000000000001"
    with pq.ParquetFile(output) as parquet:
        rows = parquet.read().to_pylist()
    assert [row["timestamp"] for row in rows] == [
        datetime(2024, 1, day, tzinfo=UTC) for day in (1, 4)
    ]
    assert rows[0]["open"] == Decimal("1.000000000000000001")
    assert rows[0]["volume"] == 0


@pytest.mark.parametrize(
    ("data", "code"),
    [
        ("", "empty_dataset"),
        ("2024-01-01,1,2,1,1", "invalid_row"),
        ("2024-01-01,1,2,1,1,-1", "negative_volume"),
        ("2024-01-01,NaN,2,1,1,0", "invalid_number"),
        ("2024-01-01,1,2,1,1,Infinity", "invalid_number"),
        ("2024-01-01,1,2,1,1,0.0000000000000000001", "invalid_number"),
        ("2024-01-01,1,2,1,3,0", "invalid_ohlc"),
        ("2024-01-01,1,2,0,1,0", "invalid_ohlc"),
        ("2024-01-01T00:00+01:00,1,2,1,1,0", "invalid_timestamp"),
        ("2024-02-31,1,2,1,1,0", "invalid_timestamp"),
        ("2024-01-01,1,2,1,1,0\n2024-01-01T00:00Z,1,2,1,1,0", "duplicate_timestamp"),
        ("2024-01-01,1,2,1,1,0\n2024-01-02T01:00Z,1,2,1,1,0", "off_interval"),
    ],
)
def test_no_repair(data: str, code: str, options: DatasetImport, tmp_path: Path) -> None:
    output = tmp_path / "bars.parquet"
    with pytest.raises(InvalidRequestError) as error:
        normalize(StringIO(HEADER + data), options, output)
    assert error.value.code == code
    assert not output.exists()


def test_dst_requires_unambiguous_instants(options: DatasetImport, tmp_path: Path) -> None:
    options.timezone = "America/New_York"
    options.timeframe = "1h"
    output = tmp_path / "bars.parquet"
    for local in ("2024-03-10T02:30", "2024-11-03T01:30"):
        with pytest.raises(InvalidRequestError, match="ambiguous or nonexistent"):
            normalize(StringIO(HEADER + local + ",1,1,1,1,0"), options, output)
    rows = "2024-11-03T01:30-04:00,1,1,1,1,0\n2024-11-03T01:30-05:00,1,1,1,1,0"
    report = normalize(StringIO(HEADER + rows), options, output)
    assert report.rows == 2
    assert report.missing_bars == 0
