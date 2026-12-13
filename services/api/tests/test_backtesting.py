"""Exercise the product engine directly against independent hand-calculated expectations."""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from quantcompile.backtesting.engine import evaluate
from quantcompile.backtesting.models import ACCOUNTING, RESULTS, Execution
from quantcompile.datasets.models import Bar, Columns, DatasetImport
from quantcompile.datasets.normalize import normalize
from quantcompile.datasets.reader import read_bars
from quantcompile.errors import InvalidRequestError
from quantcompile.jobs.manager import JobCancelledError
from quantcompile.strategies.signals import SMA_SOURCE, Signal, generate
from quantcompile_fixtures.paths import FIXTURES_ROOT, SPECIFICATIONS_DIR, SYNTHETIC_DATASETS_DIR

GOLDENS = sorted((FIXTURES_ROOT / "golden" / "engine").glob("*.json"))
POLICY = Execution(
    initial_cash=Decimal(10000),
    fee_bps=Decimal(10),
    slippage_bps=Decimal(5),
    position_fraction=Decimal(1),
    warmup_bars=50,
    bar_interval_seconds=86400,
    risk_free_rate=Decimal(0),
    missing_bar_policy="warn",
)


def _match(actual: Any, expected: Any, tolerance: Decimal) -> None:
    if isinstance(expected, list):
        assert len(actual) == len(expected)
        for got, want in zip(actual, expected, strict=True):
            _match(got, want, tolerance)
    elif isinstance(expected, dict):
        for key, value in expected.items():
            _match(actual[key], value, tolerance)
    elif isinstance(actual, Decimal):
        assert expected is not None
        assert abs(actual - Decimal(expected)) <= tolerance
    else:
        assert actual == expected


@pytest.mark.parametrize("path", GOLDENS, ids=[path.stem for path in GOLDENS])
def test_golden_portfolio(path: Path) -> None:
    assert len(GOLDENS) == 14
    case = json.loads(path.read_bytes())
    assert case["config"].pop("periods_per_year") == 365
    policy = Execution.model_validate(case["config"])
    bars = [
        Bar(
            datetime.fromisoformat(row["timestamp"]),
            Decimal(row["open"]),
            Decimal(row["high"]),
            Decimal(row["low"]),
            Decimal(row["close"]),
            Decimal(row.get("volume", 0)),
        )
        for row in case["bars"]
    ]
    signals = [
        Signal(*pair)
        for pair in zip(case["signals"]["entry"], case["signals"]["exit"], strict=True)
    ]
    expected = case["expected"]
    if expected.pop("outcome") == "rejected":
        with pytest.raises(InvalidRequestError) as error:
            evaluate(bars, signals, policy)
        assert {"code": error.value.code, **error.value.details} == expected["error"]
        return
    portfolio = evaluate(bars, signals, policy).strategy
    final = portfolio.points[-1]
    actual = {
        **asdict(portfolio),
        "cash": [p.cash for p in portfolio.points],
        "equity": [p.equity for p in portfolio.points],
        "position": [p.position for p in portfolio.points],
        "final": {"cash": final.cash, "quantity": final.position, "equity": final.equity},
    }
    _match(actual, expected, Decimal(case["tolerance"]))


def test_fixture_through_parquet_and_signals(tmp_path: Path) -> None:
    path = tmp_path / "verified.parquet"
    declaration = DatasetImport(
        symbol="SYN/USD",
        venue="synthetic",
        timeframe="1d",
        timezone="UTC",
        timestamp_convention="bar_open",
        license="MIT",
        source="fixture",
        columns=Columns.model_validate({key: key for key in Bar._fields}),
    )
    with (SYNTHETIC_DATASETS_DIR / "syn-usd-1d.csv").open(encoding="utf-8") as stream:
        normalize(stream, declaration, path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    with pytest.raises(InvalidRequestError, match="hash"):
        read_bars(data + b"corrupt", digest)
    bars = read_bars(data, digest)
    spec = json.loads((SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json").read_bytes())
    signals = generate(SMA_SOURCE, bars, spec, threading.Event())
    result = evaluate(bars, signals, POLICY)
    with localcontext(prec=8):
        assert RESULTS.dump_json(result) == RESULTS.dump_json(evaluate(bars, signals, POLICY))
    assert RESULTS.validate_json(RESULTS.dump_json(result)) == result
    # Independent recorded S0-D oracle, float tolerance; never a runtime dependency.
    assert abs(result.strategy.points[-1].equity - Decimal("14993.943058093775")) < Decimal("1e-9")
    assert len(result.strategy.trades) == 4
    assert [fill.bar for fill in result.benchmark.fills] == [51]
    assert result.benchmark.fills[0].price == bars[51].open * Decimal("1.0005")
    assert result.benchmark.fills[0].fee > 0
    assert result.benchmark.points[-1].position > 0
    with localcontext(ACCOUNTING):
        for portfolio in (result.strategy, result.benchmark):
            for point, bar in zip(portfolio.points, bars, strict=True):
                assert point.cash >= 0
                assert point.position >= 0
                assert point.cash + point.position * bar.close == point.equity
        assert (
            result.excess_total_return
            == (result.strategy.points[-1].equity - result.benchmark.points[-1].equity)
            / POLICY.initial_cash
        )
    for cut in (51, 159, 200, 300, 500):
        prefix = evaluate(bars[:cut], signals[:cut], POLICY)
        assert prefix.strategy.points == result.strategy.points[:cut]
        assert prefix.benchmark.points == result.benchmark.points[:cut]


def _flat(day: int) -> Bar:
    one = Decimal(1)
    return Bar(datetime(2020, 1, 1, tzinfo=UTC) + timedelta(days=day), one, one, one, one, one)


def test_elapsed_time_and_gaps_are_not_daily_returns() -> None:
    policy = POLICY.model_copy(update={"warmup_bars": 0})
    bars = [_flat(day) for day in (0, 2, 3, 365)]
    result = evaluate(bars, [Signal(False, False)] * len(bars), policy)
    assert result.strategy.metrics["cagr"].value == 0
    assert result.strategy.metrics["sharpe"].reason == "irregular_intervals"
    assert result.benchmark.fills[0].bar == 2
    assert result.benchmark.metrics["volatility_annualized"].value is None


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("initial_cash", "NaN"),
        ("slippage_bps", "10000"),
        ("fee_bps", "-1"),
        ("position_fraction", "1.01"),
        ("position_fraction", "0"),
        ("warmup_bars", -1),
    ],
)
def test_bad_execution_parameters(key: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Execution.model_validate({**POLICY.model_dump(), key: value})


def test_rejection_and_cancellation_never_return_partial_results() -> None:
    policy = POLICY.model_copy(update={"warmup_bars": 0})
    flags = [Signal(False, False)] * 2
    for bars in (
        [_flat(0)],
        [_flat(1), _flat(1)],
        [_flat(1), _flat(0)],
        [_flat(0), _flat(1)._replace(close=Decimal(2))],
    ):
        with pytest.raises(InvalidRequestError):
            evaluate(bars, flags, policy)

    def stop() -> None:
        raise JobCancelledError

    with pytest.raises(JobCancelledError):
        evaluate([_flat(0), _flat(1)], flags, policy, checkpoint=stop)
