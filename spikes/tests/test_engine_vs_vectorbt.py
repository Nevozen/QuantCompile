"""Compare the reference simulator with the recorded VectorBT oracle report (S0-D).

The report is produced by ``spikes/engine-oracle`` inside an isolated container; this test only
reads it, so CI needs neither vectorbt nor Docker. Agreement is asserted where the execution
models coincide, and every known divergence is asserted explicitly so that a change in either
engine is noticed.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest

from quantcompile_fixtures.paths import FIXTURES_ROOT
from quantcompile_spikes.engine.cases import EngineCase, load_case
from quantcompile_spikes.engine.metrics import Metric, compute_metrics
from quantcompile_spikes.engine.models import RunResult
from quantcompile_spikes.engine.parity import ORACLE_DIR, PARITY_CASE_PATH
from quantcompile_spikes.engine.simulator import simulate

REPORT: dict[str, Any] = json.loads((ORACLE_DIR / "report.json").read_text(encoding="utf-8"))
GOLDEN_PATHS = sorted((FIXTURES_ROOT / "golden" / "engine").glob("*.json"))
CASES: dict[str, EngineCase] = {
    case.case_id: case
    for case in (load_case(path, FIXTURES_ROOT) for path in [*GOLDEN_PATHS, PARITY_CASE_PATH])
}
REJECTED = {"conflicting_signals", "missing_bar_stop", "signal_during_warmup"}
COMPARABLE = sorted(set(CASES) - REJECTED - {"missing_bar_warn"})
RELATIVE = 1e-9


def _close(ours: Decimal | int, theirs: float | str) -> bool:
    ours_float = float(ours)
    return abs(ours_float - float(theirs)) <= RELATIVE * max(1.0, abs(ours_float))


def _run(case: EngineCase) -> tuple[RunResult, dict[str, Metric]]:
    result = simulate(case.bars, case.entries, case.exits, case.config)
    return result, compute_metrics(result, case.config)


def test_report_covers_every_case_with_pinned_versions() -> None:
    assert set(REPORT["cases"]) == set(CASES)
    assert REPORT["oracle"] == {
        "numba": "0.68.1",
        "numpy": "2.5.5",
        "pandas": "3.1.1",
        "python": "3.13.18",
        "vectorbt": "1.2.2",
    }


@pytest.mark.parametrize("case_id", COMPARABLE)
def test_fills_and_equity_agree(case_id: str) -> None:
    result, _ = _run(CASES[case_id])
    theirs = REPORT["cases"][case_id]
    assert [(f.bar, f.side) for f in result.fills] == [
        (o["bar"], o["side"]) for o in theirs["orders"]
    ]
    for fill, order in zip(result.fills, theirs["orders"], strict=True):
        assert _close(fill.price, order["price"])
        assert _close(fill.quantity, order["quantity"])
        assert abs(float(fill.fee) - order["fee"]) <= RELATIVE * max(1.0, float(fill.notional))
    assert all(_close(a, b) for a, b in zip(result.equity, theirs["equity"], strict=True))
    assert all(_close(a, b) for a, b in zip(result.cash, theirs["cash"], strict=True))


@pytest.mark.parametrize("case_id", COMPARABLE)
def test_returns_drawdown_and_window_statistics_agree(case_id: str) -> None:
    result, metrics = _run(CASES[case_id])
    theirs = REPORT["cases"][case_id]
    default, window = theirs["metrics_default"], theirs["metrics_on_quantcompile_window"]
    total_return = metrics["total_return"].value
    max_drawdown = metrics["max_drawdown"].value
    assert total_return is not None
    assert max_drawdown is not None
    assert _close(total_return, default["total_return"])
    assert _close(max_drawdown, -float(default["max_drawdown"]))
    assert float(default["max_drawdown"]) <= 0
    assert default["closed_trades"] == len(result.trades)
    for name in ("volatility_annualized", "sharpe", "sortino"):
        ours = metrics[name]
        if ours.value is None:
            assert window[name] in {"nan", "inf", "-inf"}, (name, ours.reason)
        else:
            assert _close(ours.value, window[name]), name


def test_undefined_statistics_become_nan_or_infinity_in_vectorbt() -> None:
    _, no_trades = _run(CASES["no_trades"])
    assert no_trades["sharpe"].reason == "zero_variance"
    assert REPORT["cases"]["no_trades"]["metrics_default"]["sharpe"] == "nan"
    _, rising = _run(CASES["next_open_fill"])
    assert rising["profit_factor"].reason == "no_losing_trades"
    assert rising["sortino"].reason == "zero_downside_deviation"
    assert REPORT["cases"]["next_open_fill"]["metrics_default"]["profit_factor"] == "inf"
    assert REPORT["cases"]["next_open_fill"]["metrics_default"]["sortino"] == "inf"


def test_vectorbt_trade_statistics_include_the_open_position() -> None:
    _, open_end = _run(CASES["open_position_at_end"])
    assert open_end["win_rate"].reason == "no_closed_trades"
    assert REPORT["cases"]["open_position_at_end"]["metrics_default"]["win_rate"] == 1.0
    result, parity = _run(CASES["parity_syn_usd_1d_sma_20_50"])
    theirs = REPORT["cases"]["parity_syn_usd_1d_sma_20_50"]
    assert parity["win_rate"].value == Decimal("0.75")
    assert len(theirs["trades"]) == len(result.trades) + 1
    assert theirs["trades"][-1]["closed"] is False
    assert theirs["metrics_default"]["win_rate"] == pytest.approx(0.8)


def test_default_vectorbt_statistics_use_a_different_return_window() -> None:
    _, parity = _run(CASES["parity_syn_usd_1d_sma_20_50"])
    sharpe = parity["sharpe"].value
    assert sharpe is not None
    default = REPORT["cases"]["parity_syn_usd_1d_sma_20_50"]["metrics_default"]["sharpe"]
    assert abs(float(sharpe) - default) / float(sharpe) > 0.01


@pytest.mark.parametrize(
    ("case_id", "vectorbt_orders"),
    [
        pytest.param("conflicting_signals", [], id="conflict-silently-ignored"),
        pytest.param("signal_during_warmup", [(2, "buy")], id="warmup-not-enforced"),
        pytest.param("missing_bar_stop", [(2, "buy")], id="gap-filled-across"),
        pytest.param("missing_bar_warn", [(2, "buy")], id="gap-filled-across-warn"),
    ],
)
def test_vectorbt_executes_what_quantcompile_rejects_or_skips(
    case_id: str, vectorbt_orders: list[tuple[int, str]]
) -> None:
    orders = [(o["bar"], o["side"]) for o in REPORT["cases"][case_id]["orders"]]
    assert orders == vectorbt_orders
    expected = CASES[case_id].expected
    assert expected is not None
    if case_id == "missing_bar_warn":
        assert expected["fills"] == []
    else:
        assert expected["outcome"] == "rejected"
