"""S0-D reference simulator: an independent, exact implementation of the MVP execution model.

Semantics (PLAN.md §4.6):

- A signal is evaluated on a completed bar and fills at the next bar's open.
- Buy price is open x (1 + slippage); sell price is open x (1 - slippage).
- A buy commits ``position_fraction`` of available cash including the proportional fee:
  notional = budget / (1 + fee rate) and fee = budget - notional, so cash never goes negative.
- Long-only, unlevered, no pyramiding. Redundant entries and exits while flat are ignored and
  reported; simultaneous entry and exit signals reject the run, as do signals during warm-up.
- Equity is marked to market at every close. An open position at the end is reported, not sold.
- When the bar after a signal is not exactly one interval later, the order is not filled and the
  run warns or stops according to ``missing_bar_policy``.

All arithmetic uses :mod:`decimal` with a fixed context, so results are exact where the inputs
allow and identical on every platform.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)
from typing import Final

from quantcompile_spikes.engine.models import (
    Bar,
    EngineConfig,
    EngineError,
    Fill,
    Notice,
    RunResult,
    Side,
    Trade,
)

DECIMAL_CONTEXT: Final = Context(
    prec=34, rounding=ROUND_HALF_EVEN, traps=[InvalidOperation, DivisionByZero, Overflow]
)
_BPS: Final = Decimal(10_000)
_ZERO: Final = Decimal(0)


def _validate(
    bars: Sequence[Bar], entries: Sequence[bool], exits: Sequence[bool], config: EngineConfig
) -> None:
    if not bars:
        raise EngineError("invalid_bars", "at least one bar is required")
    if len(entries) != len(bars) or len(exits) != len(bars):
        raise EngineError("misaligned_signals", "signals need exactly one value per bar")
    for index, bar in enumerate(bars):
        if bar.timestamp.tzinfo is None:
            raise EngineError("invalid_bars", "timestamps must be timezone-aware", index)
        if index and bar.timestamp <= bars[index - 1].timestamp:
            raise EngineError("invalid_bars", "timestamps must increase strictly", index)
        body_low, body_high = sorted((bar.open, bar.close))
        if bar.low <= 0 or not bar.low <= body_low <= body_high <= bar.high:
            raise EngineError("invalid_bars", "prices must be positive and inside the range", index)
    for index, (entry, exit_) in enumerate(zip(entries, exits, strict=True)):
        if type(entry) is not bool or type(exit_) is not bool:
            raise EngineError("invalid_signals", "signals must be booleans", index)
        if (entry or exit_) and index < config.warmup_bars:
            raise EngineError("signal_during_warmup", "no signal is allowed in warm-up", index)
        if entry and exit_:
            raise EngineError("conflicting_signals", "entry and exit on the same bar", index)


def _buy(index: int, bar: Bar, cash: Decimal, config: EngineConfig) -> Fill:
    fee_rate = config.fee_bps / _BPS
    price = bar.open * (1 + config.slippage_bps / _BPS)
    budget = cash * config.position_fraction
    notional = budget / (1 + fee_rate)
    quantity = notional / price
    return Fill(
        bar=index,
        side="buy",
        reference_price=bar.open,
        price=price,
        quantity=quantity,
        notional=notional,
        fee=budget - notional,
        slippage_cost=quantity * (price - bar.open),
    )


def _sell(index: int, bar: Bar, quantity: Decimal, config: EngineConfig) -> Fill:
    price = bar.open * (1 - config.slippage_bps / _BPS)
    notional = quantity * price
    return Fill(
        bar=index,
        side="sell",
        reference_price=bar.open,
        price=price,
        quantity=quantity,
        notional=notional,
        fee=notional * config.fee_bps / _BPS,
        slippage_cost=quantity * (bar.open - price),
    )


def simulate(
    bars: Sequence[Bar], entries: Sequence[bool], exits: Sequence[bool], config: EngineConfig
) -> RunResult:
    with localcontext(DECIMAL_CONTEXT):
        _validate(bars, entries, exits, config)
        cash = config.initial_cash
        quantity = _ZERO
        entry_fill: Fill | None = None
        pending: Side | None = None
        fills: list[Fill] = []
        trades: list[Trade] = []
        warnings: list[Notice] = []
        cash_series: list[Decimal] = []
        position_series: list[Decimal] = []
        equity_series: list[Decimal] = []
        last = len(bars) - 1

        for index, bar in enumerate(bars):
            if pending is not None:
                if bar.timestamp - bars[index - 1].timestamp != config.bar_interval:
                    if config.missing_bar_policy == "stop":
                        message = "the bar needed to fill a pending order is missing"
                        raise EngineError("missing_bar", message, index)
                    warnings.append(Notice("missing_bar", index))
                elif pending == "buy":
                    entry_fill = _buy(index, bar, cash, config)
                    fills.append(entry_fill)
                    cash -= entry_fill.notional + entry_fill.fee
                    quantity = entry_fill.quantity
                else:
                    if entry_fill is None:
                        raise AssertionError("a sell requires an open entry")
                    exit_fill = _sell(index, bar, quantity, config)
                    fills.append(exit_fill)
                    cash += exit_fill.notional - exit_fill.fee
                    trades.append(
                        Trade(
                            entry_bar=entry_fill.bar,
                            exit_bar=index,
                            quantity=quantity,
                            cost=entry_fill.notional + entry_fill.fee,
                            proceeds=exit_fill.notional - exit_fill.fee,
                        )
                    )
                    quantity = _ZERO
                    entry_fill = None
                pending = None

            cash_series.append(cash)
            position_series.append(quantity)
            equity_series.append(cash + quantity * bar.close)

            wanted: Side | None = "buy" if entries[index] else "sell" if exits[index] else None
            if wanted == "buy" and quantity > 0:
                warnings.append(Notice("redundant_entry_ignored", index))
            elif wanted == "sell" and quantity == 0:
                warnings.append(Notice("exit_while_flat_ignored", index))
            elif wanted is not None and index == last:
                warnings.append(Notice("unfilled_signal_at_end", index))
            else:
                pending = wanted

        if quantity > 0:
            warnings.append(Notice("open_position_at_end", last))
        return RunResult(
            fills=tuple(fills),
            trades=tuple(trades),
            cash=tuple(cash_series),
            position=tuple(position_series),
            equity=tuple(equity_series),
            warnings=tuple(warnings),
        )
