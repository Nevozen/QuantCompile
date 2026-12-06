# Phase 0 spike reports

Each report states the question, the environment, the exact commands, the observed results, the
limits of the evidence and the resulting decision. Code and tests live in [`spikes/`](../../spikes/).

| Spike | Topic | Status | Decision |
|---|---|---|---|
| [S0-A](S0-A-paper-extraction.md) | Paper extraction | Complete | [ADR-0002](../adr/0002-pdf-text-extraction.md): pypdf |
| [S0-B](S0-B-strategy-specification.md) | Strategy specification and AlphaSpec interop | Complete | [ADR-0003](../adr/0003-strategy-specification-contract.md): QuantCompile-owned contract |
| [S0-C](S0-C-agent-integration.md) | Host-agent workflow (MCP, Codex, Claude, sidecar) | Complete; Claude verification deferred by the maintainer | [ADR-0007](../adr/0007-ai-integration.md): official paths only |
| [S0-D](S0-D-engine-semantics.md) | Engine semantics against golden fixtures and a VectorBT oracle | Complete | [ADR-0004](../adr/0004-backtest-engine.md): independent engine; [ADR-0005](../adr/0005-bar-data-contract.md): bar inputs |
| [S0-E](S0-E-worker-isolation.md) | Isolated strategy worker | Complete | [ADR-0006](../adr/0006-strategy-worker-isolation.md): Docker worker that fails closed |
