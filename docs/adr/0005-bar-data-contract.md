# ADR-0005: Bar data contract for engine inputs

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md), on the evidence from spikes S0-B and S0-D
- Related: PLAN.md §4.5 and §4.6, [ADR-0003](0003-strategy-specification-contract.md), [ADR-0004](0004-backtest-engine.md), `fixtures/datasets/synthetic/`

## Context

The engine's results are only reproducible if its inputs have one meaning. The synthetic fixtures
and the S0-D engine already rely on a set of conventions; they are recorded here so that Phase 2
dataset import (QC-007) produces exactly what the engine accepts.

## Decision

- A bar has `timestamp`, `open`, `high`, `low`, `close` and, optionally, `volume`.
- Timestamps are timezone-aware UTC, mark the **start** of the bar, and strictly increase. Import
  converts other conventions explicitly and records the conversion.
- A dataset declares its bar interval. Gaps are never filled silently: dataset quality reports list
  them, and the engine refuses to fill an order across one (ADR-0004).
- Prices are positive with low <= min(open, close) <= max(open, close) <= high; volume is
  non-negative. Violations reject the input rather than being repaired.
- Prices are exchanged as decimal strings in fixtures and contracts and handled as decimals by the
  engine, never as binary floats.
- Every dataset version has a SHA-256 of its normalized bytes and a provenance manifest (source,
  license, symbol, venue, timeframe, timezone, timestamp convention, generator or import steps),
  as the synthetic fixture manifests already do. Run inputs reference the dataset by hash.
- The storage format for imported data (Parquet with DuckDB queries, per PLAN.md §6.1) is decided
  in QC-007 together with its byte-stability tests.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Bar-close timestamps | Either convention works; bar-open matches common exchange exports and the fixtures. Import must still accept and convert close-time data. |
| Forward-filling gaps | Fabricates prices and fills that never existed |
| Float prices in contracts | Representation error leaks into hashes and fills |

## Consequences

- Import must convert time zones and timestamp conventions explicitly and fail on impossible bars.
- The quality report and the engine share one definition of a gap: the declared interval.
