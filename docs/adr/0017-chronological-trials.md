# ADR-0017: Freeze chronological trials and record exposure

- Status: accepted
- Date: 2026-12-13
- Related: QC-016/017, ADR-0014, [validation references](../upstream/EVALUATION.md),
  [methodology and example](../methodology/chronological-v1.md)

## Decision

Independently implement sampled signal comparisons, named diagnostics and an all-attempt
register. No upstream implementation, scoring model or new dependency. Each backtest job
may additionally bind one `chronological-v1` protocol in its one-use review. The protocol
includes a hypothesis, exact split, previous exposure, fixed prefix lengths, reset policy,
cost grid and optional cited claim. The approval covers this *and* the full-window plan.
Retain the existing plan digest convention for old runs and omit absent protocol fields
from the review digest. No database migration. Ordinary runs have no validation result.

Calculate the split from verified bar timestamps, not a row percentage. A preview does
not authorize a worker or return test metrics. Serialize submission with SQLite
`BEGIN IMMEDIATE`, re-evaluate exposure and reject a changed preview before committing.
A rejection consumes its review and is retained as a cancelled job marked `rejected`
with no execution. Other accepted attempts reserve the period even on failure or
interruption. Count overlapping windows across retained projects, code versions and
imports if either normalized hashes match or symbol and venue match ignoring case.
The conservative latter rule includes different frequencies and may flag unrelated
synthetic series. A different series label with different bytes, external experiments,
deleted projects, an earlier dataset preview or a different workspace may be missed.
This is an audit aid, not an assertion that researchers were blind to the test data.

Evaluate development separately before generating signals with the full series. The
holdout reuses warmed signals but no positions or pending orders. Write a full reference,
development and three test portfolios to the immutable store. Only a successful job
publishes a manifest with all their digests and a separate report digest. Use the existing
recovery and cancellation rules; reconcile all referenced blobs at startup. The results
API checks the selected portfolio's bytes on access. A successful job can still contain
failed or inconclusive diagnostics. Never select a winning cost scenario for the user.
