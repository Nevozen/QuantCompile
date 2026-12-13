# Changelog

## Unreleased - v0.1.0 local web candidate

- Import a text PDF, check page evidence, resolve assumptions and approve versioned
  strategy specifications, implementations and runs.
- Import mapped OHLCV CSVs or ordered Parquet histories, keep immutable normalized data
  and inspect quality and provenance. Select verified UTC windows without loading every bar.
- Adapt a draft to a local dataset without changing paper provenance. Check only the cited
  pages when validating evidence.
- Stream ordinary built-in SMA backtests over up to 3 million bars. Inspect bounded plots,
  exact bars and paged trade logs. Existing JSON results remain readable. Holdouts, edited
  code and research ZIPs still require a window of at most 100,000 bars.
- Run the built-in example offline, or use a local Linux Docker engine for edited
  signal code. A separate engine calculates long-only spot performance and benchmarks.
- Freeze chronological tests, compare every recorded attempt, inspect leakage and
  cost diagnostics, export a research ZIP and replay the installed example.
- Stage optional proposals from the local fixture or a scoped external MCP client.
  No provider credentials, trading accounts or live order routing are required or bundled.
- Reserve the local port and workspace before recovery, verify original inputs, and
  guard exports and logs against accidental disclosure. The automatic browser link is
  private; use `--no-browser` to request a link in your own terminal.

Back up an existing workspace before starting the new code. Database migrations run
automatically. See [recovery](docs/recovery.md), [setup and checks](docs/release.md)
and [known limitations](docs/privacy.md). No tagged release has been published by
this change.
