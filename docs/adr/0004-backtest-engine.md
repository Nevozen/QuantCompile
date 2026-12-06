# ADR-0004: Independent deterministic engine for the MVP execution model

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md), on the evidence from spike S0-D
- Related: PLAN.md §4.6 to §4.8, [S0-D report](../spikes/S0-D-engine-semantics.md), [register: VectorBT](../upstream/REFERENCE_REGISTER.md#vectorbt), [ADR-0001](0001-mit-outbound-license.md)

## Context

PLAN.md names VectorBT as the initial engine candidate, conditional on license, semantics and
fixture evidence. VectorBT 1.2.2 is Apache-2.0 with the Commons Clause, which fails the ADR-0001
gate. S0-D showed that its fill and cost arithmetic matches the MVP model, but its defaults accept
conflicting signals, ignore warm-up, fill across timestamp gaps, drop last-bar signals silently,
report `nan` or `inf` for undefined statistics and count open positions in trade statistics.
No other P0 upstream project offers a licensed, cost-aware single-asset engine.

## Decision

QuantCompile implements its own deterministic engine for the supported subset (single asset,
long-only, completed-bar signals filled at the next open, proportional fees on notional, adverse
slippage on price, fraction-of-cash sizing, no pyramiding), with these rules:

- Accounting uses exact decimal arithmetic with a fixed context (34 significant digits,
  half-even rounding), so results do not depend on the platform.
- A buy commits its budget including fees (notional = budget / (1 + fee rate)), so cash never
  goes negative.
- Conflicting signals and signals during warm-up reject the run. A missing next bar cancels the
  order with a warning, or rejects the run under the `stop` policy. Ignored signals, unfilled
  last-bar signals and open positions at the end are reported.
- Statistics start at the first bar after warm-up, use the sample standard deviation and
  sqrt(periods per year), count closed trades only, express drawdown as a positive fraction and
  return `null` with a reason whenever a value is undefined (including CAGR for samples shorter
  than one year).
- The 14 golden cases in `fixtures/golden/engine/` are the acceptance test for the Phase 2
  product engine; spike code is not promoted as-is.
- VectorBT stays out of the product. Its isolated oracle may be rerun to re-check semantics, but
  it is never a dependency, bundled or used to produce user-facing results.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| VectorBT adapter | Commons Clause fails ADR-0001; permissive defaults would have to be guarded at every call |
| replicalpha's pandas backtest | Cross-sectional information-coefficient backtest without costs or position accounting |
| QuantEvo-Skill's evaluator | No license |
| Float64 vectorized implementation | Faster, but last-digit results would depend on operation order and libraries; revisit if decimal performance is insufficient |

## Consequences

- The engine is small, auditable and license-clean, at the cost of building features (for
  example stops or multi-asset support) that a framework would provide; each needs new golden
  cases before it is supported.
- Decimal arithmetic is slower than vectorized floats. The 731-bar parity run is fast, but Phase 2
  must measure throughput on realistic dataset sizes before cost-sensitivity grids are built.
