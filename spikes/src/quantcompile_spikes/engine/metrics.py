"""S0-D metric definitions (PLAN.md §4.7).

Statistics use the equity series from the first bar after warm-up. Undefined statistics are
returned as ``None`` with a reason and never as a placeholder number. Conventions:

- returns are simple close-to-close equity returns;
- volatility and Sharpe use the sample standard deviation (n - 1);
- Sortino divides the mean excess return by the root mean square of negative excess returns;
- annualization multiplies by sqrt(periods_per_year); the per-period risk-free rate is
  (1 + annual rate) ** (1 / periods_per_year) - 1;
- CAGR is undefined for samples shorter than one year of periods;
- maximum drawdown is a positive fraction of the running peak;
- a closed trade with zero P&L is neither a win nor a loss.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext
from itertools import pairwise

from quantcompile_spikes.engine.models import EngineConfig, RunResult
from quantcompile_spikes.engine.simulator import DECIMAL_CONTEXT


@dataclass(frozen=True, slots=True)
class Metric:
    value: Decimal | int | None
    reason: str | None = None


def _mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def _sample_stdev(values: Sequence[Decimal]) -> Decimal:
    mean = _mean(values)
    return (sum(((v - mean) ** 2 for v in values), Decimal(0)) / (len(values) - 1)).sqrt()


def _max_drawdown(equity: Sequence[Decimal]) -> Metric:
    if not equity:
        return Metric(None, "no_equity")
    peak = equity[0]
    worst = Decimal(0)
    for value in equity:
        peak = max(peak, value)
        worst = max(worst, (peak - value) / peak)
    return Metric(worst)


def _ratio(excess: Sequence[Decimal], denominator: Decimal, reason: str, scale: Decimal) -> Metric:
    if denominator == 0:
        return Metric(None, reason)
    return Metric(_mean(excess) / denominator * scale)


def compute_metrics(result: RunResult, config: EngineConfig) -> dict[str, Metric]:
    with localcontext(DECIMAL_CONTEXT):
        equity = result.equity[config.warmup_bars :]
        returns = [later / earlier - 1 for earlier, later in pairwise(equity)]
        periods = Decimal(config.periods_per_year)
        scale = periods.sqrt()
        per_period_rf = (1 + config.risk_free_rate) ** (1 / periods) - 1
        excess = [value - per_period_rf for value in returns]
        trades = result.trades
        gross_win = sum((t.pnl for t in trades if t.pnl > 0), Decimal(0))
        gross_loss = -sum((t.pnl for t in trades if t.pnl < 0), Decimal(0))

        metrics: dict[str, Metric] = {
            "total_return": Metric(result.final_equity / config.initial_cash - 1),
            "max_drawdown": _max_drawdown(equity),
            "trade_count": Metric(len(trades)),
            "fill_count": Metric(len(result.fills)),
            "total_fees": Metric(sum((fill.fee for fill in result.fills), Decimal(0))),
            "total_slippage_cost": Metric(
                sum((fill.slippage_cost for fill in result.fills), Decimal(0))
            ),
            "turnover": Metric(
                sum((fill.notional for fill in result.fills), Decimal(0)) / config.initial_cash
            ),
        }

        if len(returns) < config.periods_per_year:
            metrics["cagr"] = Metric(None, "insufficient_duration")
        elif result.final_equity <= 0:
            metrics["cagr"] = Metric(None, "non_positive_equity")
        else:
            growth = result.final_equity / config.initial_cash
            metrics["cagr"] = Metric(growth ** (periods / len(returns)) - 1)

        if len(returns) < 2:
            for name in ("volatility_annualized", "sharpe", "sortino"):
                metrics[name] = Metric(None, "insufficient_returns")
        else:
            deviation = _sample_stdev(excess)
            downside = _mean([min(value, Decimal(0)) ** 2 for value in excess]).sqrt()
            metrics["volatility_annualized"] = Metric(_sample_stdev(returns) * scale)
            metrics["sharpe"] = _ratio(excess, deviation, "zero_variance", scale)
            metrics["sortino"] = _ratio(excess, downside, "zero_downside_deviation", scale)

        if not trades:
            metrics["win_rate"] = Metric(None, "no_closed_trades")
            metrics["profit_factor"] = Metric(None, "no_closed_trades")
        else:
            wins = sum(1 for trade in trades if trade.pnl > 0)
            metrics["win_rate"] = Metric(Decimal(wins) / len(trades))
            metrics["profit_factor"] = (
                Metric(gross_win / gross_loss) if gross_loss else Metric(None, "no_losing_trades")
            )
        return metrics
