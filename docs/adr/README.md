# Architecture decision records

An ADR records one significant architectural, technology, licensing or security decision,
the evidence behind it and its consequences.

## Process

1. Copy [`0000-template.md`](0000-template.md) to `NNNN-short-title.md` using the next number.
2. Open it as `proposed` in the pull request that contains its evidence.
3. Mark it `accepted` only when the evidence it cites exists in the repository. Record who
   decided: decisions taken by a coding agent under the standing authorization in AGENTS.md
   say so, and the maintainer can overturn any of them with a new ADR.
4. Do not rewrite an accepted decision. Record a change of direction in a new ADR and mark the
   old one `superseded by ADR-NNNN`.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-mit-outbound-license.md) | MIT outbound license and dependency license policy | Accepted |
| [0002](0002-pdf-text-extraction.md) | pypdf for PDF text extraction | Accepted |
| [0003](0003-strategy-specification-contract.md) | QuantCompile-owned strategy specification contract | Accepted |
| [0004](0004-backtest-engine.md) | Independent deterministic engine for the MVP execution model | Accepted |
| [0005](0005-bar-data-contract.md) | Bar data contract for engine inputs | Accepted |
| [0006](0006-strategy-worker-isolation.md) | Docker-based strategy worker that fails closed | Accepted |
| [0007](0007-ai-integration.md) | Provider-neutral AI integration through official paths only | Accepted |
| [0008](0008-local-first-architecture.md) | Local-first process architecture | Accepted; distribution superseded by [0020](0020-web-only.md) |
| [0009](0009-application-persistence.md) | Application persistence, artifact store and job queue | Accepted |
| [0010](0010-web-ui-and-local-api-access.md) | Web UI stack and local API access control | Accepted |
| [0011](0011-analysis-contract-and-revisions.md) | Paper analysis contract, immutable revisions and hash-bound approval | Accepted |
| [0012](0012-normalized-parquet.md) | Normalized OHLCV Parquet v1 | Accepted |
| [0013](0013-strategy-versions.md) | Strategy versions and the signals-only worker | Accepted |
| [0014](0014-reviewed-backtests.md) | Reviewed backtests and immutable results | Accepted; large-run storage superseded by [0022](0022-indexed-results.md) |
| [0015](0015-agent-proposals.md) | Supervised sessions and review-only proposals | Accepted |
| [0016](0016-scoped-external-clients.md) | Time-limited external tools, not embedded accounts | Accepted |
| [0017](0017-chronological-trials.md) | Freeze chronological trials and record exposure | Accepted |
| [0018](0018-research-packages.md) | Inspectable packages with constrained offline replay | Accepted |
| [0019](0019-workspace-ownership.md) | Exclusive ownership and recovery before serving a workspace | Accepted |
| [0020](0020-web-only.md) | Local web application as the only distribution target | Accepted |
| [0021](0021-parquet-import.md) | Bounded Parquet import and verified windows | Accepted |
| [0022](0022-indexed-results.md) | Streamed SMA accounting and indexed results | Accepted |
