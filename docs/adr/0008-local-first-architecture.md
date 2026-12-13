# ADR-0008: Local-first process architecture

- Status: accepted; distribution superseded by [ADR-0020](0020-web-only.md)
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md), on the evidence from spikes S0-A to S0-E
- Related: PLAN.md §1.1, §6 and §9, ADR-0002 to ADR-0007

## Context

Papers, datasets, strategy code and results must stay on the user's machine, AI providers are
optional, and untrusted inputs (PDFs, generated code, agent messages) must not reach trusted
components unchecked.

## Decision

QuantCompile runs as local processes with no QuantCompile cloud service:

| Component | Role | Evidence |
|---|---|---|
| React UI | Local web app (Tauri later) | Not yet built |
| FastAPI backend | Bound to loopback only, launch secret, strict Origin and Host checks; owns SQLite metadata and the artifact store in the OS application-data directory | PLAN.md §6.2 |
| PDF extraction worker | pypdf in a separate, time- and memory-limited process | S0-A, ADR-0002 |
| Trusted engine | Deterministic decimal simulator; only it computes results | S0-D, ADR-0004 |
| Strategy worker | Fresh locked-down container per run; returns signals only | S0-E, ADR-0006 |
| Agent bridge | Node sidecar over JSON Lines stdio; provider adapters | S0-C, ADR-0007 |
| MCP adapter | Scoped stdio server over the same application services | S0-C, ADR-0007 |

Data crossing a trust boundary is validated at the receiving side: specifications against the
contract (ADR-0003), bars against the data contract (ADR-0005), worker output as bounded signals,
agent output as drafts. Telemetry is off. Network access is limited to user-initiated provider
calls and dependency installation; strategy execution has none.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Hosted backend | Contradicts local-first and data-ownership principles for the MVP |
| Single process | Puts untrusted parsing, provider SDKs and generated code next to trusted state |
| Redis or Celery job queue | Unneeded infrastructure; a SQLite-backed queue with supervised processes suffices (PLAN.md §6.1) |

## Consequences

- Docker with Linux containers is required to execute generated code (ADR-0006).
- Process supervision, start-up readiness and clean shutdown are core work for Phase 1 and the
  desktop packaging in Phase 6.
