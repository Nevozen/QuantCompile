"""Statistics for an already marked portfolio, evaluated in the engine's fixed context."""

from __future__ import annotations

from decimal import Decimal

from quantcompile.backtesting.models import YEAR_SECONDS, Execution, Fill, Metric, Point, Trade


def _risk_metrics(points: list[Point], policy: Execution, regular: bool) -> dict[str, Metric]:
    names = ("volatility_annualized", "sharpe", "sortino")
    rates = [point.period_return for point in points if point.period_return is not None]
    if not regular or len(rates) < 2:
        reason = "irregular_intervals" if not regular else "insufficient_returns"
        return {name: Metric(None, reason) for name in names}

    n = len(rates)
    periods = Decimal(YEAR_SECONDS) / policy.bar_interval_seconds
    scale = periods.sqrt()
    risk_free = (1 + policy.risk_free_rate) ** (1 / periods) - 1
    mean = sum(rates, Decimal(0)) / n
    excess = mean - risk_free
    deviation = (sum(((rate - mean) ** 2 for rate in rates), Decimal(0)) / (n - 1)).sqrt()
    downside = (
        sum(((rate - risk_free) ** 2 for rate in rates if rate < risk_free), Decimal(0)) / n
    ).sqrt()
    return {
        "volatility_annualized": Metric(deviation * scale),
        "sharpe": Metric(excess * scale / deviation)
        if deviation
        else Metric(None, "zero_variance"),
        "sortino": Metric(excess * scale / downside)
        if downside
        else Metric(None, "zero_downside_deviation"),
    }


def summarize(
    points: list[Point], fills: list[Fill], trades: list[Trade], policy: Execution, *, regular: bool
) -> dict[str, Metric]:
    start = points[policy.warmup_bars]
    duration = points[-1].timestamp - start.timestamp
    elapsed = duration.days * 86400 + duration.seconds
    growth = points[-1].equity / policy.initial_cash
    wins = [trade.pnl for trade in trades if trade.pnl > 0]
    losses = sum((-trade.pnl for trade in trades if trade.pnl < 0), Decimal(0))
    no_trades = Metric(None, "no_closed_trades")
    metrics = {
        "total_return": Metric(growth - 1),
        "cagr": Metric(growth ** (Decimal(YEAR_SECONDS) / elapsed) - 1)
        if elapsed >= YEAR_SECONDS
        else Metric(None, "insufficient_duration"),
        "max_drawdown": Metric(max(point.drawdown for point in points)),
        "fill_count": Metric(len(fills)),
        "trade_count": Metric(len(trades)),
        "total_fees": Metric(sum((fill.fee for fill in fills), Decimal(0))),
        "total_slippage_cost": Metric(sum((fill.slippage_cost for fill in fills), Decimal(0))),
        "turnover": Metric(sum((f.notional for f in fills), Decimal(0)) / policy.initial_cash),
        "win_rate": Metric(Decimal(len(wins)) / len(trades)) if trades else no_trades,
        "profit_factor": Metric(sum(wins, Decimal(0)) / losses)
        if losses
        else (Metric(None, "no_losing_trades") if trades else no_trades),
    }
    metrics.update(_risk_metrics(points, policy, regular))
    return metrics
