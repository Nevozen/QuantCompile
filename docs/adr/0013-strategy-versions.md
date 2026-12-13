# ADR-0013: Strategy versions and the signals-only worker

- Status: accepted
- Date: 2026-12-13
- Deciders: Devin (AI coding agent) under AGENTS.md
- Evidence: QC-008, ADR-0006, `services/api/tests/test_strategies.py`, `docs/spikes/S0-E-worker-isolation.md`

## Decision

Migration 0005 adds immutable Python versions per approved specification revision. Reviews bind
the specification, code, version and execution environment by SHA-256. A new approval supersedes
previous code for that revision. A superseded specification or missing paper prevents new runs,
without deleting history. Approving code does not authorize a run.

`generate_signals(bars, params, warmup)` receives a list of dictionaries (UTC `timestamp` string,
decimal strings `open`, `high`, `low`, `close`, `volume`), a mapping of parameter names to their
values and a warm-up count. Yield one `(bar["timestamp"], entry, exit)` tuple for every bar. Both
flags must be booleans, neither may be true before index `warmup`, and never both at once.
Use trailing data only. The contract does not prove causality. A deterministic synthetic preflight
checks output shape and alignment before using the selected data; it is not proof of correctness.

The permitted imports are `decimal`, `math`, `statistics`, `itertools`, `collections` and
`collections.abc`. This avoids an unneeded scientific stack and allows exact decimal calculations.
The container-side static import check is a dependency diagnostic, **not** an isolation boundary.
Output is bounded JSON Lines; the host independently checks every row, rejects extra output and
never trusts accounting, files or diagnostics from a strategy.

Use the ADR-0006 image digest and limits with **no host mounts**: pass source and input on stdin
instead of bind-mounting files, disable Docker logs and automatic pulls, use one CPU, 384 MiB,
32 PIDs, a 16 MiB scratch volume and 25-second in-container / 30-second host limits. Each invocation
gets a fresh container. Require a local socket or Windows named pipe. Docker shares a kernel and
requires a trusted host/daemon; it is not VM-grade isolation. No live trading or credentials.

The sole offline implementation calls the packaged `sma.generate_signals` directly when the
reviewed text matches that module exactly after CRLF normalization. It uses the approved
`fast_window` and `slow_window` parameters. All other source, including edits to the example,
requires Docker. Never import or evaluate saved code on the host, even if previously approved.
