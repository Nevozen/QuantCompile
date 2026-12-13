# QuantCompile spot engine v1

`quantcompile-spot-v1` implements [ADR-0004](../adr/0004-backtest-engine.md) independently
of the evaluation spikes. One invocation evaluates the strategy and buy-and-hold on exactly
the same UTC bars. Inputs are decimal prices, a strictly increasing fixed-interval index,
one validated entry/exit pair per bar and a frozen `Execution` model. Missing volume in the
hand-calculated cases is immaterial: v1 does not model liquidity.

## Accounting

Indices are zero-based, timestamps are bar opens. Signals are known at the close. No signal is
allowed in the first `warmup_bars` rows. No simultaneous entry and exit. A valid order waits for
the **next scheduled open**; a gap cancels it and records `missing_bar`, or stops the run under
`stop`. An order cannot fill at a later observed bar instead. No pyramiding or shorts. Redundant
signals and signals that cannot fill at the end are reported.

Let `f = fee_bps / 10000` and `s = slippage_bps / 10000`. A buy sets aside
`budget = cash * position_fraction` and buys `budget / (1 + f) / (open * (1 + s))` units.
Cash goes down by the budget, not the sum of two rounded debits. A sale liquidates all units at
`open * (1 - s)` and pays `f` times notional. Trade P&L is net proceeds minus the original
budget. Slippage cost is the absolute fill/open difference times units; it is already in the
price. Unfilled signals pay nothing. At close, `equity = cash + units * close`. A remaining
position stays marked, without an artificial liquidation fee. Calculations use 34 significant
decimal digits, round half even. Nonpositive equity or a base-ten adjusted exponent outside
[-300, 300] rejects the run, not an infinite display value.

The benchmark commits **all** cash, signals at the first eligible close, and retries at the next
observed close if a gap prevented entry. Fees, slippage, timing and final valuation are identical.
It does not mimic the strategy's fractional exposure. Excess total return is the difference in
ending equity divided by initial cash, not an annualized alpha.

## Statistics

- Total return is ending equity divided by initial cash minus one. Drawdown is the positive
  fraction below the running equity peak. Both include unrealized P&L.
- CAGR uses the elapsed time between the first eligible and final close, a 365-day year and
  at least one year of history. Time between closes equals time between their bar opens here.
- Period returns are simple changes between successive eligible closes. Let `P` be 365 days
  divided by the interval. Volatility is sample standard deviation times `sqrt(P)`. Subtract
  `(1 + annual_risk_free_rate) ** (1/P) - 1` from each return for excess returns. Sharpe and
  Sortino divide mean excess return times `sqrt(P)` by sample deviation and downside deviation
  respectively. Downside deviation is RMS of `min(excess, 0)` across **all** eligible returns.
  No frequency-based statistics on gapped evaluation windows or fewer than two returns.
- Win rate and profit factor use closed trades net of costs. Zero P&L is not a win or loss.
  Profit factor divides gross wins by absolute gross losses. Turnover is absolute traded
  notional divided by initial cash. Undefined metrics carry `null` and a reason.

## Evidence and limits

`uv run pytest services/api/tests/test_backtesting.py` checks the 14 independent golden cases at
their declared tolerances, the recorded 731-bar S0-D oracle end equity, prefix accounting,
deterministic serialization, input rejection and cancellation. No VectorBT dependency is used.

Local sizing observation (Windows, CPython 3.13.18, 2026-12-13): 100,000 synthetic one-minute
bars, all OHLCV fields `100 + i % 10`, signals at `i % 100 == 60` and `== 84`, 50-bar warm-up,
10,000 cash, full sizing, 10/5 bps fee/slippage, zero risk-free rate. One evaluation of both
portfolios (1,000 closed trades) took 5.99 s; serializing 52,864,866 JSON bytes took 1.66 s.
This excludes strategy generation and disk I/O. Process sensitivity scenarios sequentially
and keep arrays out of SQLite. This is a sizing observation, not a throughput guarantee.

Bar fills are an approximation, with no volume, tick-size, queue, spread, corporate-action,
borrow, tax, market-hours or latency model. Results are research output, not investment advice.
