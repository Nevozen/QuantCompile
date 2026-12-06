"""Parity case: the sample strategy on the synthetic dataset, shared with the VectorBT oracle.

Signals come from exact decimal arithmetic. ``crosses_above`` holds at bar t when
fast(t) > slow(t) and fast(t-1) <= slow(t-1), as in the sample specification; sums are compared
after cross-multiplying by the windows, so no division or rounding is involved.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Sequence
from decimal import Decimal
from itertools import accumulate
from pathlib import Path
from typing import Any, Final

from quantcompile_fixtures.catalog import SYN_USD_1D
from quantcompile_fixtures.paths import FIXTURES_ROOT, SYNTHETIC_DATASETS_DIR
from quantcompile_spikes.engine.cases import load_bars_csv

ORACLE_DIR: Final = Path(__file__).resolve().parents[3] / "engine-oracle"
PARITY_CASE_PATH: Final = ORACLE_DIR / "cases" / "parity-syn-usd-1d-sma-20-50.json"
FAST_WINDOW: Final = 20
SLOW_WINDOW: Final = 50


def sma_crossover_signals(
    closes: Sequence[Decimal], fast: int, slow: int
) -> tuple[list[int], list[int]]:
    """Return the bar indices of crossovers above and below, first possible at index ``slow``."""
    if not 1 <= fast < slow:
        raise ValueError("windows must satisfy 1 <= fast < slow")
    prefix = [Decimal(0), *accumulate(closes)]

    def spread(t: int) -> Decimal:
        fast_sum = prefix[t + 1] - prefix[t + 1 - fast]
        slow_sum = prefix[t + 1] - prefix[t + 1 - slow]
        return fast_sum * slow - slow_sum * fast

    entries, exits = [], []
    for t in range(slow, len(closes)):
        before, now = spread(t - 1), spread(t)
        if now > 0 >= before:
            entries.append(t)
        elif now < 0 <= before:
            exits.append(t)
    return entries, exits


def build_parity_case() -> dict[str, Any]:
    csv_path = SYNTHETIC_DATASETS_DIR / SYN_USD_1D.csv_filename
    bars = load_bars_csv(csv_path)
    entries, exits = sma_crossover_signals([bar.close for bar in bars], FAST_WINDOW, SLOW_WINDOW)
    return {
        "case_version": 1,
        "id": "parity_syn_usd_1d_sma_20_50",
        "description": (
            "Sample specification on the synthetic dataset: SMA 20/50 crossover, next-open fills, "
            "all cash per entry, 10 bps fees and 5 bps slippage. Inputs only; no expected values."
        ),
        "bars_csv": csv_path.relative_to(FIXTURES_ROOT).as_posix(),
        "bars_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "config": {
            "initial_cash": "10000",
            "fee_bps": "10",
            "slippage_bps": "5",
            "position_fraction": "1",
            "warmup_bars": SLOW_WINDOW,
            "bar_interval_seconds": 86_400,
            "periods_per_year": 365,
            "risk_free_rate": "0",
            "missing_bar_policy": "warn",
        },
        "signals": {"entry_bars": entries, "exit_bars": exits},
    }


def render_parity_case() -> bytes:
    return (json.dumps(build_parity_case(), indent=2) + "\n").encode("utf-8")


def main() -> int:
    PARITY_CASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PARITY_CASE_PATH.write_bytes(render_parity_case())
    print(f"wrote {PARITY_CASE_PATH}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
