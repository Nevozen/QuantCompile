"""Registry of the synthetic datasets committed under ``fixtures/datasets/synthetic``."""

from __future__ import annotations

from typing import Final

from quantcompile_fixtures.ohlcv import SyntheticDataset, SyntheticOhlcvConfig

SYN_USD_1D: Final = SyntheticDataset(
    name="syn-usd-1d",
    dataset_id="synthetic/syn-usd-1d/v1",
    description=(
        "Two years of synthetic daily bars with alternating up and down trend regimes, "
        "intended for strategy, engine and validation tests."
    ),
    symbol="SYN/USD",
    venue="synthetic",
    config=SyntheticOhlcvConfig(
        seed=20_200_101,
        start="2020-01-01T00:00:00Z",
        bars=731,
        start_price_cents=10_000,
        regime_min_bars=40,
        regime_max_bars=120,
        drift_bps=25,
        noise_bps=150,
        gap_bps=20,
        wick_bps=80,
        volume_min=1_000,
        volume_max=9_000,
    ),
)

SYNTHETIC_DATASETS: Final[tuple[SyntheticDataset, ...]] = (SYN_USD_1D,)
