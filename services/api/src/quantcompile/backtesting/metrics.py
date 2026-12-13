"""Statistics for an already marked portfolio, evaluated in the engine's fixed context."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from quantcompile.backtesting.models import YEAR_SECONDS, Execution, Metric, Portfolio


def _risk_metrics(
    rates: Iterable[Decimal], total: Decimal, n: int, policy: Execution, regular: bool
) -> dict[str, Metric]:
    names = ("volatility_annualized", "sharpe", "sortino")
    if not regular or n < 2:
        reason = "irregular_intervals" if not regular else "insufficient_returns"
        return {name: Metric(None, reason) for name in names}

    periods = Decimal(YEAR_SECONDS) / policy.bar_interval_seconds
    scale = periods.sqrt()
    risk_free = (1 + policy.risk_free_rate) ** (1 / periods) - 1
    mean = total / n
    excess = mean - risk_free
    # Keep the two-pass decimal calculation: E[x^2] - E[x]^2 would change rounding.
    squares = negative = Decimal(0)
    for rate in rates:
        delta = rate - mean
        squares += delta * delta
        if rate < risk_free:
            loss = rate - risk_free
            negative += loss * loss
    deviation = (squares / (n - 1)).sqrt()
    downside = (negative / n).sqrt()
    return {
        "volatility_annualized": Metric(deviation * scale),
        "sharpe": Metric(excess * scale / deviation)
        if deviation
        else Metric(None, "zero_variance"),
        "sortino": Metric(excess * scale / downside)
        if downside
        else Metric(None, "zero_downside_deviation"),
    }


@dataclass(slots=True)
class Totals:
    """Continue sums in observation order, not sums of independently rounded batches."""

    start: datetime | None = None
    end: datetime | None = None
    equity: Decimal = Decimal(0)
    drawdown: Decimal | None = None
    fees: Decimal = Decimal(0)
    slippage: Decimal = Decimal(0)
    turnover: Decimal = Decimal(0)
    gains: Decimal = Decimal(0)
    losses: Decimal = Decimal(0)
    rate_sum: Decimal = Decimal(0)
    returns: int = 0
    wins: int = 0
    fills: int = 0
    trades: int = 0

    def add(self, block: Portfolio, warmup_index: int, regular: bool) -> list[Decimal]:
        if 0 <= warmup_index < len(block.points):
            self.start = block.points[warmup_index].timestamp
        self.end = block.points[-1].timestamp
        self.equity = block.points[-1].equity
        peak = max(p.drawdown for p in block.points)
        if self.drawdown is None or peak > self.drawdown:
            self.drawdown = peak
        self.fills += len(block.fills)
        self.trades += len(block.trades)
        for fill in block.fills:
            self.fees += fill.fee
            self.slippage += fill.slippage_cost
            self.turnover += fill.notional
        for trade in block.trades:
            if trade.pnl > 0:
                self.wins += 1
                self.gains += trade.pnl
            elif trade.pnl < 0:
                self.losses += -trade.pnl
        if not regular:
            return []
        rates = [p.period_return for p in block.points if p.period_return is not None]
        self.rate_sum = sum(rates, self.rate_sum)
        self.returns += len(rates)
        return rates

    def finish(
        self, rates: Iterable[Decimal], policy: Execution, regular: bool
    ) -> dict[str, Metric]:
        if self.start is None or self.end is None:
            raise ValueError("No evaluated bars")
        duration = self.end - self.start
        elapsed = duration.days * 86400 + duration.seconds
        growth = self.equity / policy.initial_cash
        no_trades = Metric(None, "no_closed_trades")
        metrics = {
            "total_return": Metric(growth - 1),
            "cagr": Metric(growth ** (Decimal(YEAR_SECONDS) / elapsed) - 1)
            if elapsed >= YEAR_SECONDS
            else Metric(None, "insufficient_duration"),
            "max_drawdown": Metric(self.drawdown),
            "fill_count": Metric(self.fills),
            "trade_count": Metric(self.trades),
            "total_fees": Metric(self.fees),
            "total_slippage_cost": Metric(self.slippage),
            "turnover": Metric(self.turnover / policy.initial_cash),
            "win_rate": Metric(Decimal(self.wins) / self.trades) if self.trades else no_trades,
            "profit_factor": Metric(self.gains / self.losses)
            if self.losses
            else (Metric(None, "no_losing_trades") if self.trades else no_trades),
        }
        metrics.update(_risk_metrics(rates, self.rate_sum, self.returns, policy, regular))
        return metrics
