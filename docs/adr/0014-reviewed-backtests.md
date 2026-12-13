# ADR-0014: Reviewed backtests and immutable results

- Status: accepted; large-run storage and browser reads superseded by [ADR-0022](0022-indexed-results.md)
- Date: 2026-12-13
- Deciders: Devin (AI coding agent) under AGENTS.md
- Evidence: QC-010, ADR-0004, ADR-0009, ADR-0013, `test_phase2_gate.py`

## Decision

Represent each backtest by one `backtest` job, not a second mutable state machine. Use the
existing approval ledger and content store; no schema migration. The typed project route
`/api/v1/projects/{project_id}/runs` accepts a reviewed submission. `POST /preview` under
that route prepares a one-use review valid for 15 minutes. The hash covers the ticket,
project, strategy, specification, paper and dataset hashes, engine, worker and effective
configuration. A preview is not permission. Require an explicit name and decision in the
local UI. The existing local trust model has no external identity provider or digital signatures.

Inputs default to the entire dataset and approved specification costs/sizing. Explicit
overrides affect accounting, not signal parameters; report them as deviations. Only continuous
crypto and synthetic spot are supported. Require the specified venue if present. Input windows
include warm-up and use actual UTC bar opens, inclusive. Require two bars after warm-up. No
randomness in the engine. Signals from custom code need separate determinism checks.

Persist the job and review together before acknowledging. Recheck the approval, active versions,
worker binding, dataset hash and date range in the handler. Never use generic job retry to
authorize another execution. Interrupted or failed attempts stay visible; resubmission creates
a new job with a new review. Poll the typed job view for milestones; cancel via the existing
jobs route. Serialize cancellation with claiming and terminal publication. A cancellation
accepted before publication prevents a success result.

Use a trusted, fixed-context engine to compute the complete portfolios. Atomically write
canonical engine output in the shared content-addressed store, not a directory writable by
any worker. Attach its digest and the inputs digest to the job's successful result. Reconcile
only at startup. The results route verifies both digests before responding. Unreferenced
artifacts after a crash are not results. Keep all attempts separate even if identical reruns
share bytes. A hash detects changes, not malicious control of the host or its database.

Browser-native SVG avoids another dependency. Plot the same timestamps and scales across
portfolios, retaining per-bucket extremes for long series. Keep exact decimal strings in the
verified results; browser display is rounded. The full curves are fetched only on opening a
successful attempt. Analysis of very large series beyond the import limit is not supported.
