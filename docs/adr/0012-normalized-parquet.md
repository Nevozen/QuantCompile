# ADR-0012: Normalized OHLCV Parquet v1

- Status: accepted
- Date: 2026-12-13
- Deciders: Devin (AI coding agent) under the standing authorization in AGENTS.md
- Related: QC-007, [ADR-0005](0005-bar-data-contract.md), `services/api/tests/test_dataset_normalization.py`

## Context

The engine must be able to identify an exact input by its bytes without conflating two
different sources of the same bars. Platform time zone rules, type inference and writer
defaults can all change those bytes.

## Decision

- Parse comma-separated UTF-8 with explicit header mapping and no float conversion. Require
  volume for CSV import. Reject duplicates, invalid rows and values outside the supported
  precision rather than silently altering them.
- Use the specification's fixed intervals on a continuous calendar, relative to the first bar.
  ISO dates mean local midnight. Use pinned `tzdata` on every OS. Explicit offsets must agree
  with the declared IANA zone; ambiguous times require an offset. A close marks the exclusive
  end, one interval after the open in UTC. Sort before detecting gaps. Do not insert bars.
- Write UTC microsecond timestamps and `decimal128(38,18)` OHLCV columns using pinned PyArrow,
  Parquet 2.6, no compression or dictionary, 65,536 rows per group. Keep provenance and the
  quality report outside the normalized file. Identical bars in a different order must yield
  identical bytes. The synthetic fixture has a golden digest checked in CI on both platforms.

## Alternatives and consequences

Arrow can write typed arrays directly; a DuckDB query layer isn't needed to import one CSV.
Uncompressed files cost more space but avoid a compression library affecting identity. Review
writer upgrades against the golden test and version the format if bytes change; never rewrite
existing versions. Exchange holidays and session breaks appear as gaps, not calendar exceptions.
