from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from quantcompile_fixtures.catalog import SYN_USD_1D, SYNTHETIC_DATASETS, SYNTHETIC_PAPERS
from quantcompile_fixtures.cli import find_stale_fixtures, main, write_fixtures
from quantcompile_fixtures.ohlcv import (
    CSV_COLUMNS,
    SplitMix64,
    format_cents,
    format_utc_timestamp,
    generate_bars,
    parse_utc_timestamp,
    render_csv,
    render_dataset,
)
from quantcompile_fixtures.paths import FIXTURES_ROOT, SYNTHETIC_DATASETS_DIR

COMMITTED_CSV = SYNTHETIC_DATASETS_DIR / SYN_USD_1D.csv_filename
COMMITTED_MANIFEST = SYNTHETIC_DATASETS_DIR / SYN_USD_1D.manifest_filename
PRICE_COLUMNS = ("open", "high", "low", "close")


def test_splitmix64_matches_published_reference_sequence() -> None:
    rng = SplitMix64(1234567)
    assert [rng.next_u64() for _ in range(5)] == [
        6457827717110365317,
        3203168211198807973,
        9817491932198370423,
        4593380528125082431,
        16408922859458223821,
    ]


def test_integer_draws_cover_the_closed_interval() -> None:
    rng = SplitMix64(7)
    assert {rng.integer(-3, 3) for _ in range(2_000)} == set(range(-3, 4))


def test_integer_rejects_an_empty_interval() -> None:
    with pytest.raises(ValueError, match="empty interval"):
        SplitMix64(0).integer(2, 1)


def test_negative_seed_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        SplitMix64(-1)


def test_rendering_is_deterministic() -> None:
    assert render_dataset(SYN_USD_1D) == render_dataset(SYN_USD_1D)


def test_seed_changes_the_generated_prices() -> None:
    reseeded = replace(SYN_USD_1D.config, seed=SYN_USD_1D.config.seed + 1)
    assert render_csv(generate_bars(reseeded)) != render_csv(generate_bars(SYN_USD_1D.config))


def test_committed_fixtures_match_the_generator() -> None:
    assert find_stale_fixtures(FIXTURES_ROOT) == []


def test_manifest_describes_the_committed_csv() -> None:
    csv_bytes = COMMITTED_CSV.read_bytes()
    manifest = json.loads(COMMITTED_MANIFEST.read_text(encoding="utf-8"))
    assert manifest["sha256"] == hashlib.sha256(csv_bytes).hexdigest()
    assert manifest["bytes"] == len(csv_bytes)
    assert manifest["rows"] == SYN_USD_1D.config.bars
    assert manifest["synthetic"] is True
    assert manifest["timezone"] == "UTC"
    assert manifest["timestamp_convention"] == "bar_open"
    assert manifest["columns"] == list(CSV_COLUMNS)
    assert manifest["generator"]["parameters"]["seed"] == SYN_USD_1D.config.seed


def _committed_rows() -> list[dict[str, str]]:
    with COMMITTED_CSV.open(newline="", encoding="ascii") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames or ()) == CSV_COLUMNS
        return list(reader)


def test_committed_bars_satisfy_ohlcv_invariants() -> None:
    rows = _committed_rows()
    assert len(rows) == 731
    timestamps = [parse_utc_timestamp(row["timestamp"]) for row in rows]
    assert timestamps[0] == datetime(2020, 1, 1, tzinfo=UTC)
    assert timestamps[-1] == datetime(2021, 12, 31, tzinfo=UTC)
    assert all(later - earlier == timedelta(days=1) for earlier, later in pairwise(timestamps))
    for row in rows:
        assert all(len(row[column].split(".")[1]) == 2 for column in PRICE_COLUMNS)
        open_, high, low, close = (Decimal(row[column]) for column in PRICE_COLUMNS)
        assert Decimal(0) < low <= min(open_, close) <= max(open_, close) <= high
        assert int(row["volume"]) > 0


def test_fixture_produces_repeated_moving_average_crossovers() -> None:
    closes = [bar.close_cents for bar in generate_bars(SYN_USD_1D.config)]
    fast, slow = 20, 50
    fast_above_slow = [
        sum(closes[end - fast : end]) * slow > sum(closes[end - slow : end]) * fast
        for end in range(slow, len(closes) + 1)
    ]
    crossings = sum(previous != current for previous, current in pairwise(fast_above_slow))
    assert crossings >= 6


def test_write_then_check_round_trip(tmp_path: Path) -> None:
    written = write_fixtures(tmp_path)
    dataset_dir = tmp_path / "datasets" / "synthetic"
    assert {
        dataset_dir / SYN_USD_1D.csv_filename,
        dataset_dir / SYN_USD_1D.manifest_filename,
    } <= set(written)
    assert find_stale_fixtures(tmp_path) == []

    target = dataset_dir / SYN_USD_1D.csv_filename
    target.write_bytes(target.read_bytes().replace(b"\n", b"\r\n"))
    assert find_stale_fixtures(tmp_path) == [target]


def test_missing_fixtures_are_reported(tmp_path: Path) -> None:
    expected = 2 * (len(SYNTHETIC_DATASETS) + len(SYNTHETIC_PAPERS))
    assert len(find_stale_fixtures(tmp_path)) == expected


def test_cli_check_accepts_the_committed_fixtures(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check"]) == 0
    assert "match the generator" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("start", "2020-01-01T00:00:00", "must end with 'Z'"),
        ("start", "2020-01-01T12:00:00Z", "UTC midnight"),
        ("seed", -1, "seed must be non-negative"),
        ("bars", 0, "bars must be positive"),
        ("start_price_cents", 0, "start_price_cents must be positive"),
        ("regime_min_bars", 0, "regime lengths"),
        ("regime_max_bars", 10, "regime lengths"),
        ("noise_bps", -1, "must be non-negative"),
        ("noise_bps", 9_990, "below 10,000"),
        ("volume_max", 10, "volume bounds"),
    ],
)
def test_invalid_configuration_is_rejected(field: str, value: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(SYN_USD_1D.config, **{field: value})


def test_formatting_helpers() -> None:
    assert format_cents(5) == "0.05"
    assert format_cents(12_345) == "123.45"
    assert format_utc_timestamp(datetime(2020, 1, 2, 3, 4, 5, tzinfo=UTC)) == "2020-01-02T03:04:05Z"
    with pytest.raises(ValueError, match="non-negative"):
        format_cents(-1)
    with pytest.raises(ValueError, match="timezone-aware"):
        format_utc_timestamp(datetime(2020, 1, 1))
