# Chronological validation v1

## From paper to holdout

The [synthetic paper](../../fixtures/papers/synthetic-sma-crossover.pdf), PDF page 2,
defines a 20/50 daily SMA crossover. Page 3 sets aside calendar 2021, identifies buy and
hold as the benchmark and explicitly reports **no performance figures**. Its initial
cash, costs and missing-bar policy are not specified. This exercise adapts those missing
details; it does not verify a real trading result.

1. Open an example project. Review and accept the example cost assumptions and approve a
   specification revision. Review and approve the unchanged built-in SMA source.
2. Choose **Experiments / New holdout**. Leave the endpoints blank to include all 731
   UTC daily bars, set cash to 10,000, risk-free rate to zero and retain full sizing and
   the gap warning policy. Ask "Does the crossover beat buy and hold in 2021?" Set the
   first holdout bar to `2021-01-01T00:00:00Z`. There is no paper metric to transcribe.
3. Review 366 development bars, 365 test bars, 50 bars of initial warm-up, the exposure
   notice and the three holdout cost scenarios. Approve to start. To retain a negative
   decision instead, choose **Record a rejection instead** and confirm. Closing the dialog
   does not submit a trial.
4. Open the resulting holdout. Switch between portfolios to inspect each curve, trade,
   fill, warning and metric. **Full window** is an unsplit reference, not an independent
   test. Use **Experiments** to select attempts A and B, including rejected or failed ones.

Observed with the bundled series, 2026-12-13 (rounded for display):

| Window | Fee / slippage per fill, bps | Strategy return | Buy and hold | Closed trades |
|---|---:|---:|---:|---:|
| Development, 2020 | 10 / 5 | 22.38% | 32.69% | 2 |
| Holdout, 2021 | 10 / 5 | 25.86% | 29.02% | 1 |
| Same holdout, frictionless | 0 / 0 | 26.42% | 29.21% | 1 |
| Same holdout, stress | 20 / 10 | 25.29% | 28.83% | 1 |

The strategy trails its benchmark in all three test scenarios. One closed test trade is
very little evidence. With the bundled JSON's `1.0` fraction, the base holdout portfolio
SHA-256 is `1b6428de130b7b32241a3664e06be783d4a698f672914ef504fb00dcb3c48c63`.
If the editor or offline agent serializes the fraction as `1` instead, the hash is
`269fda37aeab75d29f62ae4cabdd795aa72bf9c16c3958703a55cc58eaba6350`.
The decimal scale affects serialized amounts, not the financial result. Compare against
the reviewed input representation, not a different revision's digest.
The paper comparison is inconclusive. A positive simulated return is not replication,
statistical significance or an investment recommendation.

![Synthetic study with the four portfolios and check results](chronological-v1.png)

## Interpretation

- Windows use actual bar opens, inclusive. Need two development bars after warm-up and
  two holdout bars. Only the development signal call sees the development data alone.
  The test can use earlier closes. Reset both portfolios and drop pending orders at
  the boundary. The earliest fill follows the first test close, never at that close.
  See [spot v1](spot-v1.md) for accounting, null statistics and benchmark conventions.
- At submission, any earlier overlapping reservation makes the test exploratory, even
  for different code. See [ADR-0017](../adr/0017-chronological-trials.md) for scope and
  limits. No historical label changes an experiment into an untouched new trial.
- Compare boolean signals at the midpoint after warm-up in development, the split,
  halfway through the test and one bar before the end, rounding down and deduplicating.
  Record which prefixes ran and the first changed bar (zero based). A mismatch fails;
  incomplete checks without a mismatch are inconclusive. A complementary text screen
  highlights suspicious indexing, negative shifts, centered rolling windows and backfills.
  Review source even when checks pass. These diagnostics can miss conditional leakage.
- Repeat full signal generation and both portfolios; require identical serialized bytes.
  No engine randomness or implicit seed. A non-deterministic worker may also cause prefix
  changes. One exact repeat is not a proof of general determinism.
- Compare the reviewed fee/slippage, zero costs, and +10/+5 bps on the **same** holdout
  signals. This tests accounting sensitivity only. Gaps count missing fixed intervals;
  duplicates fail import. Market calendars, selection bias, liquidity and capacity are
  not inferred. A failed diagnostic is not a failed computation, or vice versa.
- Optional paper comparisons require a PDF page and exact quote with printed value
  (a percent for return/drawdown, a plain ratio for Sharpe). Check the metric, sign,
  period, market, dataset, costs and definition yourself. Matching a number in the
  quote does not verify its meaning. Differences are engine minus paper in percentage
  points or ratio units. Additional assumptions, overrides, adverse diagnostics,
  adaptation, unknown conditions or undefined statistics preclude like-for-like claims.
