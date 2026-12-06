from __future__ import annotations

from decimal import Decimal

import pytest

from quantcompile_fixtures.paths import FIXTURES_ROOT
from quantcompile_spikes.engine.cases import EngineCase, load_cases
from quantcompile_spikes.engine.metrics import compute_metrics
from quantcompile_spikes.engine.models import EngineError
from quantcompile_spikes.engine.simulator import simulate

GOLDEN_DIR = FIXTURES_ROOT / "golden" / "engine"
CASES = load_cases(GOLDEN_DIR, FIXTURES_ROOT)
FILL_FIELDS = ("price", "quantity", "notional", "fee", "slippage_cost")


def _close(actual: Decimal | int, expected: str | int, tolerance: Decimal) -> bool:
    return abs(Decimal(actual) - Decimal(expected)) <= tolerance


def test_every_golden_case_is_loaded() -> None:
    assert len(CASES) == 14
    assert len({case.case_id for case in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=[case.case_id for case in CASES])
def test_simulator_matches_hand_calculated_case(case: EngineCase) -> None:
    expected = case.expected
    assert expected is not None
    tol = case.tolerance
    if expected["outcome"] == "rejected":
        with pytest.raises(EngineError) as raised:
            simulate(case.bars, case.entries, case.exits, case.config)
        assert (raised.value.code, raised.value.bar) == (
            expected["error"]["code"],
            expected["error"]["bar"],
        )
        return

    result = simulate(case.bars, case.entries, case.exits, case.config)
    assert [(fill.bar, fill.side) for fill in result.fills] == [
        (want["bar"], want["side"]) for want in expected["fills"]
    ]
    for fill, want in zip(result.fills, expected["fills"], strict=True):
        for name in FILL_FIELDS:
            assert _close(getattr(fill, name), want[name], tol), (fill.bar, name)
    assert [(t.entry_bar, t.exit_bar) for t in result.trades] == [
        (want["entry_bar"], want["exit_bar"]) for want in expected["trades"]
    ]
    for trade, want in zip(result.trades, expected["trades"], strict=True):
        assert _close(trade.pnl, want["pnl"], tol)
    for series in ("cash", "position", "equity"):
        values = getattr(result, series)
        assert len(values) == len(expected[series])
        assert all(_close(a, b, tol) for a, b in zip(values, expected[series], strict=True)), series
    assert _close(result.final_cash, expected["final"]["cash"], tol)
    assert _close(result.final_quantity, expected["final"]["quantity"], tol)
    assert _close(result.final_equity, expected["final"]["equity"], tol)
    assert [(notice.code, notice.bar) for notice in result.warnings] == [
        (want["code"], want["bar"]) for want in expected["warnings"]
    ]

    metrics = compute_metrics(result, case.config)
    for name, want in expected["metrics"].items():
        got = metrics[name]
        if want["value"] is None:
            assert (got.value, got.reason) == (None, want["reason"]), name
        else:
            assert got.reason is None, name
            assert got.value is not None, name
            assert _close(got.value, want["value"], tol), (name, got.value)
