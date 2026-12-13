"""Execution inputs and computed artifacts. All monetary quantities use decimals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

ENGINE = "quantcompile-spot-v1"
ACCOUNTING = Context(prec=34, rounding=ROUND_HALF_EVEN)
YEAR_SECONDS = 365 * 86400
RateBps = Annotated[Decimal, Field(ge=0, lt=10000, max_digits=16, decimal_places=12)]


class Execution(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    initial_cash: Decimal = Field(gt=0, max_digits=32, decimal_places=12)
    fee_bps: RateBps
    slippage_bps: RateBps
    position_fraction: Decimal = Field(gt=0, le=1, max_digits=19, decimal_places=18)
    warmup_bars: int = Field(ge=0, strict=True)
    bar_interval_seconds: int = Field(gt=0, le=604800, strict=True)
    risk_free_rate: Decimal = Field(ge=0, le=1, max_digits=13, decimal_places=12)
    missing_bar_policy: Literal["warn", "stop"]


@dataclass(frozen=True, slots=True)
class Fill:
    bar: int
    timestamp: datetime
    side: Literal["buy", "sell"]
    quantity: Decimal
    price: Decimal
    notional: Decimal
    fee: Decimal
    slippage_cost: Decimal


@dataclass(frozen=True, slots=True)
class Trade:
    entry_bar: int
    exit_bar: int
    pnl: Decimal


@dataclass(frozen=True, slots=True)
class Point:
    timestamp: datetime
    cash: Decimal
    position: Decimal
    equity: Decimal
    drawdown: Decimal
    period_return: Decimal | None
    entry: bool
    exit: bool


@dataclass(frozen=True, slots=True)
class Notice:
    code: str
    bar: int


@dataclass(frozen=True, slots=True)
class Metric:
    value: Decimal | int | None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class Portfolio:
    points: list[Point]
    fills: list[Fill]
    trades: list[Trade]
    warnings: list[Notice]
    metrics: dict[str, Metric]


@dataclass(frozen=True, slots=True)
class Results:
    strategy: Portfolio
    benchmark: Portfolio
    excess_total_return: Decimal


RESULTS = TypeAdapter(Results)
