"""Registry of the synthetic fixtures committed under ``fixtures/``."""

from __future__ import annotations

from typing import Final

from quantcompile_fixtures.ohlcv import SyntheticDataset, SyntheticOhlcvConfig
from quantcompile_fixtures.paper import Block, SyntheticPaper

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

SMA_CROSSOVER_PAPER: Final = SyntheticPaper(
    name="synthetic-sma-crossover",
    paper_id="synthetic/sma-crossover-paper/v1",
    title="Two Moving Averages on a Synthetic Daily Series",
    author="QuantCompile Fixtures",
    subject="Synthetic research fixture for paper-to-strategy tooling; not a real study",
    header="QuantCompile synthetic research fixture - not a real study",
    first_page_label=12,
    pages=(
        (
            Block("title", "Two Moving Averages on a Synthetic Daily Series"),
            Block("subtitle", "A reproducibility fixture for paper-to-strategy tooling"),
            Block("byline", "QuantCompile Fixtures - December 2026"),
            Block(
                "notice",
                "This document is synthetic. It was written to test paper ingestion, evidence "
                "linking and strategy specification. It is not a real study and reports no "
                "empirical results.",
            ),
            Block("heading", "Abstract"),
            Block(
                "body",
                "We describe a long-only trend-following rule that compares a 20-day and a 50-day "
                "simple moving average of daily closing prices. The rule is stated precisely "
                "enough to implement. Transaction costs, slippage and initial capital are "
                "deliberately left unspecified so that tools must report them as missing inputs "
                "rather than inventing values.",
            ),
            Block("heading", "1 Introduction"),
            Block(
                "body",
                "Moving-average crossover rules are among the simplest trend-following methods. A "
                "rule of this kind buys when a short-window average of prices rises above a "
                "long-window average and sells when it falls back below. The sections that follow "
                "define the data, the averages, the trading rules and the evaluation protocol.",
            ),
        ),
        (
            Block("heading", "2 Data"),
            Block(
                "body",
                "The rule is applied to daily bars of a fictitious asset, SYN/USD, from 1 January "
                "2020 to 31 December 2021. Each bar has open, high, low, close and volume fields. "
                "Timestamps are in UTC and mark the start of each bar, and the series trades on "
                "every calendar day.",
                anchor="data",
            ),
            Block("heading", "3 Method"),
            Block("subheading", "3.1 Moving averages"),
            Block(
                "body",
                "For a window of n days, the simple moving average of closing prices C at day t is",
            ),
            Block(
                "equation",
                "SMA(n, t) = (C(t) + C(t-1) + ... + C(t-n+1)) / n        (1)",
                anchor="sma_definition",
            ),
            Block(
                "body",
                "The fast average uses n = 20 days and the slow average uses n = 50 days.",
                anchor="windows",
            ),
            Block("subheading", "3.2 Trading rules"),
            Block(
                "body",
                "Entry: when SMA(20, t) is strictly above SMA(50, t) on day t after being below or "
                "equal to it on day t-1, the strategy buys at the open of day t+1.",
                anchor="entry_rule",
            ),
            Block(
                "body",
                "Exit: when SMA(20, t) is strictly below SMA(50, t) on day t after being above or "
                "equal to it on day t-1, the strategy sells its entire position at the open of "
                "day t+1.",
                anchor="exit_rule",
            ),
            Block(
                "body",
                "The strategy is either fully invested or flat. It never sells short, never uses "
                "leverage and never adds to an open position. Signals are computed only after the "
                "daily bar has closed.",
                anchor="position_rule",
            ),
        ),
        (
            Block("heading", "4 Evaluation protocol"),
            Block(
                "body",
                "The rule is developed on calendar year 2020. Calendar year 2021 is held out and "
                "evaluated once, after the rule is frozen. The benchmark is a buy-and-hold "
                "position in SYN/USD over the same period.",
                anchor="protocol",
            ),
            Block("heading", "5 Details not specified"),
            Block(
                "body",
                "This document does not state transaction costs, slippage, initial capital or how "
                "trades are filled when a bar is missing. It reports no performance figures.",
                anchor="unspecified",
            ),
            Block("heading", "References"),
            Block("body", "None. The asset, data and rule are synthetic."),
        ),
    ),
)

SYNTHETIC_PAPERS: Final[tuple[SyntheticPaper, ...]] = (SMA_CROSSOVER_PAPER,)
