"""Deterministic spot execution. Prices are never read ahead of the current bar."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, DecimalException, localcontext

from quantcompile.backtesting.metrics import summarize
from quantcompile.backtesting.models import (
    ACCOUNTING,
    Execution,
    Fill,
    Notice,
    Point,
    Portfolio,
    Results,
    Trade,
)
from quantcompile.datasets.models import Bar
from quantcompile.errors import InvalidRequestError
from quantcompile.strategies.signals import Signal


def _reject(code: str, index: int) -> InvalidRequestError:
    return InvalidRequestError(code, f"{code.replace('_', ' ')} at bar {index}.", {"bar": index})


def _validate(bar: Bar, signal: Signal, index: int, policy: Execution) -> None:
    if bar.timestamp.utcoffset() != timedelta(0):
        raise _reject("not_utc", index)
    if (
        not all(isinstance(number, Decimal) and number.is_finite() for number in bar[1:])
        or not 0 < bar.low <= bar.open <= bar.high
        or not bar.low <= bar.close <= bar.high
        or bar.volume < 0
    ):
        raise _reject("invalid_bar", index)
    if not isinstance(signal.entry, bool) or not isinstance(signal.exit, bool):
        raise _reject("invalid_signal", index)
    if signal.entry and signal.exit:
        raise _reject("conflicting_signals", index)
    if index < policy.warmup_bars and (signal.entry or signal.exit):
        raise _reject("signal_during_warmup", index)


@dataclass(slots=True)
class _Account:
    cash: Decimal
    units: Decimal = Decimal(0)
    entry_bar: int = -1
    basis: Decimal = Decimal(0)

    def buy(self, index: int, bar: Bar, policy: Execution, benchmark: bool) -> Fill:
        # Reserve fees from the budget instead of subtracting two rounded amounts from cash.
        self.basis = self.cash if benchmark else self.cash * policy.position_fraction
        self.cash -= self.basis
        price = bar.open * (1 + policy.slippage_bps / 10000)
        notional = self.basis / (1 + policy.fee_bps / 10000)
        self.units = notional / price
        self.entry_bar = index
        return Fill(
            index,
            bar.timestamp,
            "buy",
            self.units,
            price,
            notional,
            notional * policy.fee_bps / 10000,
            self.units * (price - bar.open),
        )

    def sell(self, index: int, bar: Bar, policy: Execution) -> tuple[Fill, Trade]:
        price = bar.open * (1 - policy.slippage_bps / 10000)
        notional = self.units * price
        fee = notional * policy.fee_bps / 10000
        fill = Fill(
            index,
            bar.timestamp,
            "sell",
            self.units,
            price,
            notional,
            fee,
            self.units * (bar.open - price),
        )
        self.cash += notional - fee
        self.units = Decimal(0)
        return fill, Trade(self.entry_bar, index, notional - fee - self.basis)


def _portfolio(
    bars: Sequence[Bar],
    signals: Sequence[Signal] | None,
    policy: Execution,
    checkpoint: Callable[[], None] | None,
) -> Portfolio:
    benchmark = signals is None
    account = _Account(policy.initial_cash)
    interval = timedelta(seconds=policy.bar_interval_seconds)
    points: list[Point] = []
    trades: list[Trade] = []
    fills: list[Fill] = []
    warnings: list[Notice] = []
    pending = False
    regular = True
    peak = policy.initial_cash
    for i, bar in enumerate(bars):
        if checkpoint and i % 512 == 0:
            checkpoint()
        if signals is not None:
            _validate(bar, signals[i], i, policy)
        if i:
            elapsed = bar.timestamp - bars[i - 1].timestamp
            if elapsed < interval or elapsed % interval:
                raise _reject("invalid_interval", i)
            if elapsed > interval:
                if policy.missing_bar_policy == "stop":
                    raise _reject("missing_bar", i)
                warnings.append(Notice("missing_bar", i))
                pending = False
                if i > policy.warmup_bars:
                    regular = False

        # A pending order is from the preceding close. No other action can change holdings.
        if pending:
            if account.units:
                sale, trade = account.sell(i, bar, policy)
                fills.append(sale)
                trades.append(trade)
            else:
                fills.append(account.buy(i, bar, policy, benchmark))
        pending = False
        signal = (
            signals[i]
            if signals is not None
            else Signal(i >= policy.warmup_bars and not account.units, False)
        )
        equity = account.cash + account.units * bar.close
        if equity <= 0 or equity.adjusted() not in range(-300, 301):
            raise _reject("equity_out_of_range", i)
        peak = max(peak, equity)
        points.append(
            Point(
                bar.timestamp,
                account.cash,
                account.units,
                equity,
                (peak - equity) / peak,
                equity / points[-1].equity - 1 if i > policy.warmup_bars else None,
                signal.entry,
                signal.exit,
            )
        )
        if signal.entry or signal.exit:
            if signal.entry and account.units:
                warnings.append(Notice("redundant_entry_ignored", i))
            elif signal.exit and not account.units:
                warnings.append(Notice("exit_while_flat_ignored", i))
            elif i == len(bars) - 1:
                warnings.append(Notice("unfilled_signal_at_end", i))
            else:
                pending = True
    if account.units:
        warnings.append(Notice("open_position_at_end", len(bars) - 1))
    return Portfolio(
        points, fills, trades, warnings, summarize(points, fills, trades, policy, regular=regular)
    )


def evaluate(
    bars: Sequence[Bar],
    signals: Sequence[Signal],
    policy: Execution,
    checkpoint: Callable[[], None] | None = None,
) -> Results:
    """Compare a signal stream with full-cash buy and hold on the same evaluation window."""
    if not bars or len(bars) <= policy.warmup_bars:
        raise InvalidRequestError("insufficient_data", "No bars remain after warm-up.")
    if len(bars) != len(signals):
        raise InvalidRequestError("misaligned_signals", "Expected one signal pair per bar.")
    try:
        with localcontext(ACCOUNTING):
            strategy = _portfolio(bars, signals, policy, checkpoint)
            benchmark = _portfolio(bars, None, policy, checkpoint)
            relative = (
                strategy.points[-1].equity - benchmark.points[-1].equity
            ) / policy.initial_cash
            return Results(strategy, benchmark, relative)
    except DecimalException as exc:
        raise InvalidRequestError("invalid_arithmetic", "Inputs exceed numeric limits.") from exc
