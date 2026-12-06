from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any

import pytest

from quantcompile_fixtures.paths import FIXTURES_ROOT
from quantcompile_spikes.engine.cases import EngineCase, load_case
from quantcompile_spikes.engine.models import Bar, EngineError, RunResult
from quantcompile_spikes.engine.parity import (
    PARITY_CASE_PATH,
    render_parity_case,
    sma_crossover_signals,
)
from quantcompile_spikes.engine.simulator import DECIMAL_CONTEXT, simulate

PARITY = load_case(PARITY_CASE_PATH, FIXTURES_ROOT)


def _run(case: EngineCase = PARITY) -> RunResult:
    return simulate(case.bars, case.entries, case.exits, case.config)


def test_parity_case_file_is_current() -> None:
    assert PARITY_CASE_PATH.read_bytes() == render_parity_case()


def test_crossover_signals_match_a_hand_checked_series() -> None:
    closes = [Decimal(value) for value in (5, 5, 5, 6, 7, 6, 4, 3, 4)]
    assert sma_crossover_signals(closes, fast=2, slow=3) == ([3], [6])


def test_reruns_are_identical() -> None:
    assert _run() == _run()


@pytest.mark.parametrize("cut", [60, 159, 300, 500, 731])
def test_prefix_runs_agree_with_the_full_run(cut: int) -> None:
    full = _run()
    prefix = simulate(PARITY.bars[:cut], PARITY.entries[:cut], PARITY.exits[:cut], PARITY.config)
    assert prefix.equity == full.equity[:cut]
    assert prefix.cash == full.cash[:cut]
    assert prefix.fills == tuple(fill for fill in full.fills if fill.bar < cut)


def test_accounting_invariants_hold_on_every_bar() -> None:
    result = _run()
    with localcontext(DECIMAL_CONTEXT):
        slippage = PARITY.config.slippage_bps / 10_000
        for index, bar in enumerate(PARITY.bars):
            assert result.cash[index] >= 0
            assert result.position[index] >= 0
            assert result.equity[index] == result.cash[index] + result.position[index] * bar.close
        for fill in result.fills:
            bar = PARITY.bars[fill.bar]
            signal = PARITY.entries if fill.side == "buy" else PARITY.exits
            assert signal[fill.bar - 1]
            expected_price = bar.open * (1 + slippage if fill.side == "buy" else 1 - slippage)
            assert fill.price == expected_price


def test_parity_run_structure() -> None:
    result = _run()
    assert len(result.fills) == 9
    assert [(t.entry_bar, t.exit_bar) for t in result.trades] == [
        (159, 178),
        (192, 276),
        (321, 414),
        (494, 609),
    ]
    assert [(notice.code, notice.bar) for notice in result.warnings] == [
        ("exit_while_flat_ignored", 112),
        ("open_position_at_end", 730),
    ]


def _bars(count: int) -> list[Bar]:
    start = datetime.fromisoformat("2024-01-01T00:00:00+00:00")
    one = Decimal(100)
    return [Bar(start + timedelta(days=i), one, one, one, one) for i in range(count)]


CONFIG = replace(PARITY.config, warmup_bars=0)


@pytest.mark.parametrize(
    ("bars", "entries", "exits", "code"),
    [
        pytest.param([], [], [], "invalid_bars", id="no-bars"),
        pytest.param(_bars(3), [False] * 2, [False] * 3, "misaligned_signals", id="misaligned"),
        pytest.param(_bars(2), [1, False], [False] * 2, "invalid_signals", id="non-boolean"),
        pytest.param(
            [_bars(2)[1], _bars(2)[0]], [False] * 2, [False] * 2, "invalid_bars", id="unordered"
        ),
        pytest.param(
            [replace(_bars(1)[0], high=Decimal(99))], [False], [False], "invalid_bars", id="ohlc"
        ),
        pytest.param(
            [replace(_bars(1)[0], timestamp=datetime(2024, 1, 1))],
            [False],
            [False],
            "invalid_bars",
            id="naive-timestamp",
        ),
    ],
)
def test_invalid_inputs_are_rejected(
    bars: list[Bar], entries: list[Any], exits: list[Any], code: str
) -> None:
    with pytest.raises(EngineError) as raised:
        simulate(bars, entries, exits, CONFIG)
    assert raised.value.code == code


@pytest.mark.parametrize(
    "change",
    [
        {"initial_cash": Decimal(0)},
        {"fee_bps": Decimal(-1)},
        {"slippage_bps": Decimal(10_000)},
        {"position_fraction": Decimal(0)},
        {"position_fraction": Decimal("1.5")},
        {"warmup_bars": -1},
        {"periods_per_year": 0},
        {"bar_interval": timedelta(0)},
        {"risk_free_rate": Decimal(-1)},
    ],
)
def test_invalid_configuration_is_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        replace(PARITY.config, **change)
