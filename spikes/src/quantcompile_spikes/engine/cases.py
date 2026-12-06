"""Engine case files: hand-calculated golden cases and parity cases shared with the oracle.

A case holds a configuration, bars (inline or a CSV path relative to ``fixtures/``) and signals
(boolean arrays, or lists of bar indices for long series). Golden cases also hold the expected
outcome derived by hand; parity cases have no expectation and are compared across engines.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from quantcompile_spikes.engine.models import Bar, EngineConfig


@dataclass(frozen=True, slots=True)
class EngineCase:
    case_id: str
    description: str
    config: EngineConfig
    bars: tuple[Bar, ...]
    entries: tuple[bool, ...]
    exits: tuple[bool, ...]
    expected: Mapping[str, Any] | None
    tolerance: Decimal


def parse_timestamp(value: str) -> datetime:
    if not value.endswith("Z"):
        raise ValueError(f"timestamp must be UTC with a 'Z' suffix: {value!r}")
    return datetime.fromisoformat(value).astimezone(UTC)


def parse_config(raw: Mapping[str, Any]) -> EngineConfig:
    return EngineConfig(
        initial_cash=Decimal(raw["initial_cash"]),
        fee_bps=Decimal(raw["fee_bps"]),
        slippage_bps=Decimal(raw["slippage_bps"]),
        position_fraction=Decimal(raw["position_fraction"]),
        warmup_bars=int(raw["warmup_bars"]),
        bar_interval=timedelta(seconds=int(raw["bar_interval_seconds"])),
        periods_per_year=int(raw["periods_per_year"]),
        risk_free_rate=Decimal(raw["risk_free_rate"]),
        missing_bar_policy=raw["missing_bar_policy"],
    )


def _bar(row: Mapping[str, str]) -> Bar:
    return Bar(
        timestamp=parse_timestamp(row["timestamp"]),
        open=Decimal(row["open"]),
        high=Decimal(row["high"]),
        low=Decimal(row["low"]),
        close=Decimal(row["close"]),
    )


def load_bars_csv(path: Path) -> tuple[Bar, ...]:
    with path.open(newline="", encoding="utf-8") as handle:
        return tuple(_bar(row) for row in csv.DictReader(handle))


def _signal_array(raw: Mapping[str, Any], name: str, length: int) -> tuple[bool, ...]:
    if name in raw:
        return tuple(raw[name])
    indices = set(raw[f"{name}_bars"])
    return tuple(index in indices for index in range(length))


def parse_case(raw: Mapping[str, Any], fixtures_root: Path) -> EngineCase:
    if "bars" in raw:
        bars = tuple(_bar(row) for row in raw["bars"])
    else:
        bars = load_bars_csv(fixtures_root / raw["bars_csv"])
    signals = raw["signals"]
    if not isinstance(signals, Mapping):
        raise ValueError("signals must be an object")
    return EngineCase(
        case_id=raw["id"],
        description=raw["description"],
        config=parse_config(raw["config"]),
        bars=bars,
        entries=_signal_array(signals, "entry", len(bars)),
        exits=_signal_array(signals, "exit", len(bars)),
        expected=raw.get("expected"),
        tolerance=Decimal(raw.get("tolerance", "0")),
    )


def load_case(path: Path, fixtures_root: Path) -> EngineCase:
    return parse_case(json.loads(path.read_text(encoding="utf-8")), fixtures_root)


def load_cases(directory: Path, fixtures_root: Path) -> list[EngineCase]:
    return [load_case(path, fixtures_root) for path in sorted(directory.glob("*.json"))]
