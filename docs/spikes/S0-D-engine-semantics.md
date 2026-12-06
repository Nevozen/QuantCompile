# S0-D: Engine semantics

- **Date:** 2026-12-06
- **Environment:** Windows (local, CPython 3.13.18) for the reference simulator and CI on
  `windows-latest` and `ubuntu-latest`; Docker Desktop 29.2.1 (Linux engine) for the VectorBT
  oracle
- **Question:** Can the MVP execution model (PLAN.md §4.6, §4.7) be pinned down by
  hand-calculated fixtures, and does VectorBT reproduce it? What does an independent simulator
  for the supported subset require?

## Artifacts

| Artifact | Path |
|---|---|
| 14 hand-calculated golden cases | `fixtures/golden/engine/` ([README](../../fixtures/golden/engine/README.md)) |
| Reference simulator (exact `decimal` arithmetic) | `spikes/src/quantcompile_spikes/engine/simulator.py` |
| Metric definitions | `spikes/src/quantcompile_spikes/engine/metrics.py` |
| Parity case: sample strategy on the 731-bar synthetic dataset | `spikes/engine-oracle/cases/parity-syn-usd-1d-sma-20-50.json` |
| VectorBT oracle (isolated container) and its recorded report | `spikes/engine-oracle/` |
| Tests | `spikes/tests/test_engine_golden.py`, `test_engine_properties.py`, `test_engine_vs_vectorbt.py` |

## Execution model under test

Completed-bar signals fill at the next bar's open. Buy price = open x (1 + slippage), sell price =
open x (1 - slippage). A buy commits the configured fraction of cash including the proportional
fee (notional = budget / (1 + fee rate)), so cash cannot go negative. Long-only, unlevered, no
pyramiding. Simultaneous entry and exit, and any signal during warm-up, reject the run. Redundant
signals are ignored and reported. An order whose next bar is missing (timestamp gap) is not
filled; the run warns or stops by policy. Equity is marked at each close and an open position at
the end is reported, not sold. Undefined statistics are `null` with a reason.

## Commands and observed results

```sh
uv run pytest spikes/tests/test_engine_golden.py spikes/tests/test_engine_properties.py spikes/tests/test_engine_vs_vectorbt.py -v
```

Observed: 70 passed (15 golden, 25 property and validation, 30 oracle comparison).

- **Golden cases:** the reference simulator reproduces all 14 hand-calculated cases: fills,
  trades, cash, position and equity series, warnings, rejections with error code and bar, and
  every listed metric (tolerance 1e-20).
- **Properties on the 731-bar parity case:** reruns are identical; runs on prefixes cut at 60,
  159, 300, 500 and 731 bars reproduce the full run's equity, cash and fills up to the cut (the
  engine never uses later bars); cash and position stay non-negative; equity reconciles to
  cash + position x close on every bar; every fill follows a signal on the previous bar at
  open x (1 ± slippage).
- **Input validation:** empty bars, misaligned or non-boolean signals, unordered or naive
  timestamps and impossible OHLC values are rejected with stable error codes; invalid
  configurations raise `ValueError`.

### VectorBT oracle

Built and run as described in [the oracle README](../../spikes/engine-oracle/README.md):
`--network none --read-only --cap-drop ALL --security-opt no-new-privileges`, read-only inputs,
non-root user, 2 GB memory, 2 CPUs, 256 processes. Run time 38 s (mostly numba compilation). A
second run produced a byte-identical report. Versions recorded in the report: vectorbt 1.2.2,
numba 0.68.1, numpy 2.5.5, pandas 3.1.1, Python 3.13.18.

Mapping: signals shifted one bar forward, `price=open`, `size_type="percent"` with the position
fraction, `fees` and `slippage` as fractions, `direction="longonly"`, `freq="1D"`.

**Agreement** on the 11 cases where both execution models apply (10 golden cases and the parity
case):

- identical order bars and sides; fill price, quantity and fee within a relative 1.8e-12
  (float64 against exact decimals; largest on the 731-bar case);
- equity and cash series within a relative 1.0e-15;
- identical total return, closed-trade count and maximum drawdown magnitude;
- identical volatility, Sharpe and Sortino (to at least 10 significant digits) when vectorbt's
  own returns accessor is applied to QuantCompile's return window. The formulas agree: sample
  standard deviation, sqrt(365) annualization, and the same downside deviation.

**Divergences** (each asserted by a test, so a change is noticed):

| Situation | QuantCompile reference | VectorBT 1.2.2 default |
|---|---|---|
| Entry and exit on the same bar | Run rejected | Both ignored silently, no order |
| Signal inside warm-up | Run rejected | Executed (no warm-up concept) |
| Next bar missing (timestamp gap) | Not filled; warning or rejection | Filled on the next row across the gap |
| Signal on the last bar | Reported as unfilled | Dropped silently by the one-bar shift |
| Ignored redundant signals | Reported | Silent (same fills) |
| Undefined statistics | `null` with a reason | `nan`, or `inf` (no losing trades, zero downside) |
| Win rate and profit factor | Closed trades only | Include the open position's unrealized P&L (parity case: win rate 0.8 vs 0.75, profit factor 12.65 vs 9.85) |
| Default return window | From the first close after warm-up | Includes warm-up and a first return against initial cash (parity Sharpe 1.661 vs 1.723) |
| Maximum drawdown sign | Positive magnitude | Negative |

The parity figures are engine outputs on synthetic data, used only to compare engines. They are
not evidence about any strategy.

## Limits of this evidence

- One synthetic instrument with daily bars; no intraday calendars, corporate actions or real data.
- Statistics were compared on short closed-form series and one 731-bar series; numerical behaviour
  of very long series was not studied.
- The golden cases cover the PLAN.md §4.6 subset only. Partial fills, minimum sizes, lot sizes and
  fixed fees are out of scope.
- The reference simulator is spike code; Phase 2 must re-implement it as product code against
  these same fixtures.

## Decision

- **VectorBT:** remains `reject` as an engine dependency (license gate) and `reference_only` for
  semantics. The oracle shows its fill and cost arithmetic matches the MVP model, but its defaults
  silently accept inputs QuantCompile must reject, and its statistics differ in window and
  undefined-value handling.
- **Engine:** an independent deterministic simulator for the supported subset, held to the golden
  cases ([ADR-0004](../adr/0004-backtest-engine.md)); bar input rules in
  [ADR-0005](../adr/0005-bar-data-contract.md).
