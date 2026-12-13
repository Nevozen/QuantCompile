# ADR-0021: Bounded Parquet import and verified windows

- Status: accepted
- Date: 2026-12-13
- Decider: Devin under the repository's standing engineering authorization
- Related: ADR-0005, ADR-0012, ADR-0017, ADR-0018, `test_parquet.py`, `test_research_package.py`

## Context

Minute histories can exceed both CSV limits. Converting them to text on the client
multiplies I/O and can lose precision. Passing the original Parquet directly to the
trusted engine would also put an untrusted parser input on the wrong side of the worker.

## Decision

- Raise the request ceiling only for authenticated multipart dataset imports. Stage in
  bounded chunks. Keep the CSV limits and v1 normalized bytes, reports and review hashes.
  Detect Parquet by signature and reject an explicit format mismatch. For compatibility
  `csv_sha256` remains the original file hash; only Parquet adds `source_format` to the
  declaration. Keep source and normalized data as separate content-addressed artifacts.
- In the limited converter, accept a single flat file up to 128 MiB, 3 million rows,
  128 columns and 4,096 row groups. Project the six mapped columns, not the payload of
  unrelated fields. Require ascending timestamps at microsecond precision or coarser,
  UTC or unzoned with an explicit UTC declaration. Reject duplicates, partial intervals,
  invalid OHLCV, nulls and over 10,000 gaps, including across batch boundaries.
- Convert integers and decimals without rounding. For floats use Arrow's shortest
  round-trip decimal representation, not the full binary expansion. Accept only
  representable values (20 whole and 18 fractional digits). The fast path requires
  every float64 to round-trip exactly from cents within a conservative magnitude bound.
  The source's original precision before it became floating point cannot be recovered.
- Normalized v2 uses UTC microseconds, Parquet 2.6, 32,768 rows per group, Zstd level 1,
  no dictionary and delta timestamps. If **all** values are exact at `decimal128(18,2)`,
  use integer storage and delta encoding. Otherwise write the entire series at
  `decimal128(38,18)` with byte-stream split. Expand to the v1 scale before accounting.
  Neither input metadata nor source row-group layout determines the output layout.
- Verify the entire normalized hash before skipping groups or projecting timestamps for
  a holdout. Use actual observed times and inclusive endpoints, never filename dates.
  Do not include Parquet inputs in the CSV-based v1 ZIP. Replay with `--parquet`
  verifies the original and reproduces the normalization and reviewed window.

## Consequences

Different normalized format versions have different hashes, even for equivalent bars.
The same-symbol/venue holdout exposure check still applies. Upgrades must not rewrite old
data. Test with private files only in temporary local workspaces; CI uses generated data.
