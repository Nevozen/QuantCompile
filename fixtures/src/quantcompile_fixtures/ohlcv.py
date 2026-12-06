"""Synthetic OHLCV bars generated with integer arithmetic only.

Prices are whole cents, returns are basis points and randomness comes from SplitMix64,
so the rendered bytes are identical on every platform and Python version. The data is
synthetic and is not derived from any market.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

GENERATOR_NAME: Final = "quantcompile_fixtures.ohlcv"
GENERATOR_VERSION: Final = 1
MANIFEST_VERSION: Final = 1
CSV_COLUMNS: Final = ("timestamp", "open", "high", "low", "close", "volume")

_MASK64: Final = (1 << 64) - 1
_BPS: Final = 10_000


class SplitMix64:
    """SplitMix64 pseudo-random generator with an exact integer specification."""

    def __init__(self, seed: int) -> None:
        if seed < 0:
            raise ValueError("seed must be a non-negative integer")
        self._state = seed & _MASK64

    def next_u64(self) -> int:
        self._state = (self._state + 0x9E3779B97F4A7C15) & _MASK64
        z = self._state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
        return z ^ (z >> 31)

    def integer(self, low: int, high: int) -> int:
        """Return an unbiased integer from the closed interval [low, high]."""
        if high < low:
            raise ValueError(f"empty interval [{low}, {high}]")
        span = high - low + 1
        if span > 1 << 64:
            raise ValueError("interval is wider than 2**64")
        limit = (1 << 64) - (1 << 64) % span
        while True:
            value = self.next_u64()
            if value < limit:
                return low + value % span


@dataclass(frozen=True, slots=True, kw_only=True)
class SyntheticOhlcvConfig:
    """Parameters of the alternating-regime random walk used for daily bars."""

    seed: int
    start: str
    bars: int
    start_price_cents: int
    regime_min_bars: int
    regime_max_bars: int
    drift_bps: int
    noise_bps: int
    gap_bps: int
    wick_bps: int
    volume_min: int
    volume_max: int

    def __post_init__(self) -> None:
        start = parse_utc_timestamp(self.start)
        if (start.hour, start.minute, start.second, start.microsecond) != (0, 0, 0, 0):
            raise ValueError("start must be a UTC midnight timestamp for daily bars")
        if self.seed < 0:
            raise ValueError("seed must be non-negative")
        if self.bars < 1:
            raise ValueError("bars must be positive")
        if self.start_price_cents < 1:
            raise ValueError("start_price_cents must be positive")
        if not 1 <= self.regime_min_bars <= self.regime_max_bars:
            raise ValueError("regime lengths must satisfy 1 <= min <= max")
        if min(self.drift_bps, self.noise_bps, self.gap_bps, self.wick_bps) < 0:
            raise ValueError("basis-point parameters must be non-negative")
        if max(self.gap_bps, self.drift_bps + self.noise_bps, self.wick_bps) >= _BPS:
            raise ValueError("basis-point parameters must stay below 10,000")
        if not 0 <= self.volume_min <= self.volume_max:
            raise ValueError("volume bounds must satisfy 0 <= min <= max")


@dataclass(frozen=True, slots=True)
class Bar:
    timestamp: datetime
    open_cents: int
    high_cents: int
    low_cents: int
    close_cents: int
    volume: int


@dataclass(frozen=True, slots=True, kw_only=True)
class SyntheticDataset:
    """A named, documented synthetic dataset and the configuration that produces it."""

    name: str
    dataset_id: str
    description: str
    symbol: str
    venue: str
    config: SyntheticOhlcvConfig

    @property
    def csv_filename(self) -> str:
        return f"{self.name}.csv"

    @property
    def manifest_filename(self) -> str:
        return f"{self.name}.manifest.json"


@dataclass(frozen=True, slots=True)
class RenderedDataset:
    csv: bytes
    manifest: bytes


def parse_utc_timestamp(value: str) -> datetime:
    """Parse an ISO 8601 timestamp that must carry an explicit ``Z`` (UTC) suffix."""
    if not value.endswith("Z"):
        raise ValueError(f"timestamp must end with 'Z' (UTC): {value!r}")
    return datetime.fromisoformat(value).astimezone(UTC)


def format_utc_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_cents(cents: int) -> str:
    if cents < 0:
        raise ValueError("prices must be non-negative")
    return f"{cents // 100}.{cents % 100:02d}"


def _scale(price_cents: int, bps: int) -> int:
    """Return ``price * (1 + bps / 10_000)`` rounded half up to whole cents, at least one cent."""
    return max(1, (price_cents * (_BPS + bps) + _BPS // 2) // _BPS)


def _portion(price_cents: int, bps: int) -> int:
    return (price_cents * bps + _BPS // 2) // _BPS


def generate_bars(config: SyntheticOhlcvConfig) -> list[Bar]:
    """Generate daily bars whose trend direction alternates between random-length regimes."""
    rng = SplitMix64(config.seed)
    first_timestamp = parse_utc_timestamp(config.start)
    bars: list[Bar] = []
    previous_close = config.start_price_cents
    direction = -1
    regime_remaining = 0
    for index in range(config.bars):
        if regime_remaining == 0:
            direction = -direction
            regime_remaining = rng.integer(config.regime_min_bars, config.regime_max_bars)
        open_cents = _scale(previous_close, rng.integer(-config.gap_bps, config.gap_bps))
        bar_return = direction * config.drift_bps + rng.integer(-config.noise_bps, config.noise_bps)
        close_cents = _scale(open_cents, bar_return)
        body_high = max(open_cents, close_cents)
        body_low = min(open_cents, close_cents)
        high_cents = body_high + _portion(body_high, rng.integer(0, config.wick_bps))
        low_cents = max(1, body_low - _portion(body_low, rng.integer(0, config.wick_bps)))
        volume = rng.integer(config.volume_min, config.volume_max)
        bars.append(
            Bar(
                timestamp=first_timestamp + timedelta(days=index),
                open_cents=open_cents,
                high_cents=high_cents,
                low_cents=low_cents,
                close_cents=close_cents,
                volume=volume,
            )
        )
        previous_close = close_cents
        regime_remaining -= 1
    return bars


def render_csv(bars: Sequence[Bar]) -> bytes:
    lines = [",".join(CSV_COLUMNS)]
    lines.extend(
        ",".join(
            (
                format_utc_timestamp(bar.timestamp),
                format_cents(bar.open_cents),
                format_cents(bar.high_cents),
                format_cents(bar.low_cents),
                format_cents(bar.close_cents),
                str(bar.volume),
            )
        )
        for bar in bars
    )
    return ("\n".join(lines) + "\n").encode("ascii")


def render_dataset(dataset: SyntheticDataset) -> RenderedDataset:
    """Render the CSV bytes and the JSON manifest that documents their provenance."""
    bars = generate_bars(dataset.config)
    csv_bytes = render_csv(bars)
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "dataset_id": dataset.dataset_id,
        "description": dataset.description,
        "synthetic": True,
        "provenance": "Generated by QuantCompile fixture code; not derived from any market data.",
        "license": "MIT (QuantCompile repository license)",
        "symbol": dataset.symbol,
        "venue": dataset.venue,
        "timeframe": "1d",
        "timezone": "UTC",
        "timestamp_convention": "bar_open",
        "calendar": "continuous_24x7",
        "columns": list(CSV_COLUMNS),
        "price_decimals": 2,
        "volume_unit": "integer base-asset units",
        "rows": len(bars),
        "first_timestamp": format_utc_timestamp(bars[0].timestamp),
        "last_timestamp": format_utc_timestamp(bars[-1].timestamp),
        "file": dataset.csv_filename,
        "bytes": len(csv_bytes),
        "sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "generator": {
            "name": GENERATOR_NAME,
            "version": GENERATOR_VERSION,
            "prng": "SplitMix64",
            "parameters": asdict(dataset.config),
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    return RenderedDataset(csv=csv_bytes, manifest=manifest_bytes)
