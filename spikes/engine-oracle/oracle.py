"""S0-D VectorBT oracle: run the engine cases through vectorbt and report what it computes.

Runs inside the container described by the Dockerfile: no network, read-only root file system and
read-only inputs. It reads case files only and never imports QuantCompile code, so its output is
independent of the reference simulator. The JSON report is written to standard output.

Mapping: a signal at bar t becomes an order at bar t + 1 executed at that bar's open
(``price=open``), entries commit ``position_fraction`` of cash (``size_type="percent"``), fees and
slippage are fractions of notional and price, and every statistic is also recomputed with
vectorbt's returns accessor over QuantCompile's window (from the first bar after warm-up).
"""

from __future__ import annotations

import json
import math
import platform
import sys
from pathlib import Path
from typing import Any

import numba
import numpy as np
import pandas as pd
import vectorbt as vbt

FIXTURES = Path("/fixtures")
CASES = Path("/cases")
ORDER_SIDES = {0: "buy", 1: "sell"}


def _number(value: Any) -> float | str:
    number = float(value)
    if math.isnan(number):
        return "nan"
    if math.isinf(number):
        return "inf" if number > 0 else "-inf"
    return number


def _series(values: Any) -> list[float | str]:
    return [_number(value) for value in values]


def _rows(case: dict[str, Any]) -> list[dict[str, str]]:
    if "bars" in case:
        return list(case["bars"])
    frame = pd.read_csv(FIXTURES / case["bars_csv"], dtype=str)
    return list(frame.to_dict("records"))


def _signal(case: dict[str, Any], name: str, length: int) -> np.ndarray:
    signals = case["signals"]
    if name in signals:
        return np.array(signals[name], dtype=bool)
    array = np.zeros(length, dtype=bool)
    array[signals[f"{name}_bars"]] = True
    return array


def _next_bar(signal: np.ndarray) -> np.ndarray:
    shifted = np.zeros_like(signal)
    shifted[1:] = signal[:-1]
    return shifted


def run_case(case: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(case)
    index = pd.DatetimeIndex([row["timestamp"] for row in rows])
    close = pd.Series([float(row["close"]) for row in rows], index=index)
    open_ = pd.Series([float(row["open"]) for row in rows], index=index)
    config = case["config"]
    entries = _next_bar(_signal(case, "entry", len(rows)))
    exits = _next_bar(_signal(case, "exit", len(rows)))

    portfolio = vbt.Portfolio.from_signals(
        close=close,
        entries=pd.Series(entries, index=index),
        exits=pd.Series(exits, index=index),
        price=open_,
        size=float(config["position_fraction"]),
        size_type="percent",
        fees=float(config["fee_bps"]) / 10_000,
        slippage=float(config["slippage_bps"]) / 10_000,
        init_cash=float(config["initial_cash"]),
        direction="longonly",
        freq="1D",
    )
    value = portfolio.value()
    window = value.iloc[int(config["warmup_bars"]) :].pct_change().iloc[1:]
    window_returns = window.vbt.returns(freq="1D", year_freq="365 days")
    trades = portfolio.trades
    return {
        "orders": [
            {
                "bar": int(order["idx"]),
                "side": ORDER_SIDES[int(order["side"])],
                "price": _number(order["price"]),
                "quantity": _number(order["size"]),
                "fee": _number(order["fees"]),
            }
            for order in portfolio.orders.values
        ],
        "trades": [
            {
                "entry_bar": int(trade["entry_idx"]),
                "exit_bar": int(trade["exit_idx"]),
                "pnl": _number(trade["pnl"]),
                "closed": int(trade["status"]) == 1,
            }
            for trade in trades.values
        ],
        "cash": _series(portfolio.cash()),
        "position": _series(portfolio.assets()),
        "equity": _series(value),
        "metrics_default": {
            "total_return": _number(portfolio.total_return()),
            "max_drawdown": _number(portfolio.max_drawdown()),
            "volatility_annualized": _number(portfolio.annualized_volatility()),
            "sharpe": _number(portfolio.sharpe_ratio()),
            "sortino": _number(portfolio.sortino_ratio()),
            "win_rate": _number(trades.win_rate()),
            "profit_factor": _number(trades.profit_factor()),
            "closed_trades": int(trades.closed.count()),
        },
        "metrics_on_quantcompile_window": {
            "volatility_annualized": _number(window_returns.annualized_volatility()),
            "sharpe": _number(window_returns.sharpe_ratio()),
            "sortino": _number(window_returns.sortino_ratio()),
        },
    }


def main() -> int:
    paths = sorted((FIXTURES / "golden" / "engine").glob("*.json")) + sorted(CASES.glob("*.json"))
    report: dict[str, Any] = {
        "report_version": 1,
        "oracle": {
            "python": platform.python_version(),
            "vectorbt": vbt.__version__,
            "numba": numba.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
        "cases": {},
    }
    for path in paths:
        case = json.loads(path.read_text(encoding="utf-8"))
        report["cases"][case["id"]] = run_case(case)
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
