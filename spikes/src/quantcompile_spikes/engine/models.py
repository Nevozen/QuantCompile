"""Data model of the S0-D reference simulator (single asset, long-only, next-open fills)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

Side = Literal["buy", "sell"]
MissingBarPolicy = Literal["warn", "stop"]


class EngineError(Exception):
    """A run that cannot be executed as configured, with a stable ``code``."""

    def __init__(self, code: str, message: str, bar: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.bar = bar


@dataclass(frozen=True, slots=True)
class Bar:
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class EngineConfig:
    initial_cash: Decimal
    fee_bps: Decimal
    slippage_bps: Decimal
    position_fraction: Decimal
    warmup_bars: int
    bar_interval: timedelta
    periods_per_year: int
    risk_free_rate: Decimal = Decimal(0)
    missing_bar_policy: MissingBarPolicy = "warn"

    def __post_init__(self) -> None:
        if self.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        if self.fee_bps < 0 or not 0 <= self.slippage_bps < 10_000:
            raise ValueError("fee_bps must be >= 0 and slippage_bps in [0, 10000)")
        if not 0 < self.position_fraction <= 1:
            raise ValueError("position_fraction must be in (0, 1]")
        if self.warmup_bars < 0 or self.periods_per_year < 1:
            raise ValueError("warmup_bars must be >= 0 and periods_per_year >= 1")
        if self.bar_interval <= timedelta(0):
            raise ValueError("bar_interval must be positive")
        if self.risk_free_rate <= -1:
            raise ValueError("risk_free_rate must be greater than -1")


@dataclass(frozen=True, slots=True)
class Fill:
    bar: int
    side: Side
    reference_price: Decimal
    price: Decimal
    quantity: Decimal
    notional: Decimal
    fee: Decimal
    slippage_cost: Decimal


@dataclass(frozen=True, slots=True)
class Trade:
    entry_bar: int
    exit_bar: int
    quantity: Decimal
    cost: Decimal
    proceeds: Decimal

    @property
    def pnl(self) -> Decimal:
        return self.proceeds - self.cost


@dataclass(frozen=True, slots=True)
class Notice:
    code: str
    bar: int


@dataclass(frozen=True, slots=True)
class RunResult:
    fills: tuple[Fill, ...]
    trades: tuple[Trade, ...]
    cash: tuple[Decimal, ...]
    position: tuple[Decimal, ...]
    equity: tuple[Decimal, ...]
    warnings: tuple[Notice, ...]

    @property
    def final_cash(self) -> Decimal:
        return self.cash[-1]

    @property
    def final_quantity(self) -> Decimal:
        return self.position[-1]

    @property
    def final_equity(self) -> Decimal:
        return self.equity[-1]
