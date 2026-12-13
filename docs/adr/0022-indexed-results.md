# ADR-0022: Streamed SMA accounting and indexed results

- Status: accepted
- Date: 2026-12-13
- Decider: Devin under the standing engineering authorization in AGENTS.md
- Related: ADR-0013, ADR-0014, ADR-0017, ADR-0018, ADR-0021, [measurements](../performance.md)

## Context

The two complete spot-v1 portfolios can be much larger than the input. Compressing
an HTTP response does not remove the cost of constructing, parsing and retaining
millions of objects. Chart samples alone cannot serve as a research record.

## Decision

- For ordinary runs of the exact installed SMA, stream windows of at least 8,192
  observed bars. Derive the count from the verified coverage and gaps, bind it to
  the review and check the actual endpoints and final count. Verify the complete
  normalized hash before projecting time, open and close. The import has already
  validated all six fields. User-edited code never gets this trusted path.
- Run the installed function with the trailing slow window needed for the previous
  crossover. Validate alignment and warm-up. Carry both accounts, pending orders,
  peaks and chronological decimal sums across blocks. Only the final bar can trigger
  end-of-run notices. An observed gap still stops the run or cancels a pending fill.
  Spool returns for the original two-pass risk calculation only when applicable.
- Keep `results_sha256` as the SHA-256 of the original spot-v1 JSON, in field and
  observation order. Hash the strategy points as computed and spool compressed
  benchmark pages until the strategy metrics are known. Do not use float arithmetic
  for storage, accounting or verification. Only chart coordinates are approximate.
- Publish two content-addressed artifacts, referenced through optional manifest
  `storage`: a versioned index and a file of independently hashed Zstd pages.
  Each frame covers at most 1,024 bars. Store exact closes, the page clock (explicit
  times across gaps), opening peak and previous equity, balances and changes, and
  signals for both portfolios. Derive marks using spot-v1 arithmetic, without the
  original file or executing strategy code. Keep exact fill, trade and warning logs.
- The job's successful terminal transition publishes the references together. Failed
  or cancelled attempts cannot publish a manifest. Startup reconciliation preserves
  both artifacts for completed runs. Use OS-cleaned temporary files for the benchmark
  and risk passes, and stage the result under the store's recoverable temporary prefix.
- Schema revision `0007` indexes same-project source lookups and keeps older versions
  from opening the workspace and pruning the two new files as orphans. It does not
  rewrite old results. Roll back with a complete pre-upgrade backup, not a downgrade.
- The project-scoped `overview`, `points/{bar}` and `ledger` reads verify the review,
  inputs, index digest and data length, then verify each compressed page they use.
  They do **not** certify unread pages. The overview joins up to 25 strategy fills
  and at most 642 samples per curve. Detail reads use zero-based observed bar indices
  or 25-entry ledger offsets, not nominal elapsed intervals.
- The explicit `results` route checks the full physical data hash before streaming
  canonical JSON and checks reconstructed point-page hashes against original engine
  bytes. Exports additionally check the complete reconstructed digest, omit local
  index references and replay against the original result identity.

## Alternatives and consequences

Storing two complete JSON point series compressed per page was simpler but much larger.
Persisting only chart samples, rounded balances or unverified recomputation would prevent
exact inspection. The compact representation trades CPU on an explicit full download for
smaller persistent storage and bounded interactive reads. It still needs private scratch
space during computation. Version the codec or keep the old decoder when changing mark
equations, decimal precision or serialization.

Holdouts, custom code and ZIP export retain the 100,000-bar limit. Legacy, small and
validation portfolios keep their existing full JSON paths. See
[the integration gate](../../services/api/tests/test_phase2_gate.py) for cross-batch
gaps, exact bytes, replay, bounded payloads and integrity failures.
