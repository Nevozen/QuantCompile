# ADR-0009: Application persistence, artifact store and job queue

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md)
- Related: PLAN.md §6.1, §7.1 and §7.3, [ADR-0008](0008-local-first-architecture.md)

## Context

Phase 1 needs durable local metadata, immutable artifacts (original PDFs, later datasets and run
outputs) and background work (PDF extraction now, backtests later) that survives restarts and
never reports an incomplete job as successful. PLAN.md proposes SQLite, SQLAlchemy and Alembic and
rules out Redis or Celery for the MVP.

## Decision

- **Metadata:** one SQLite database, `quantcompile.sqlite3`, in the user data directory
  (`%LOCALAPPDATA%\QuantCompile` on Windows, `~/Library/Application Support/QuantCompile` on macOS,
  `$XDG_DATA_HOME/quantcompile` on Linux; `QUANTCOMPILE_DATA_DIR` overrides it). Connections enable
  foreign keys, WAL journaling, `synchronous=FULL` and a busy timeout. IDs are UUIDs; timestamps
  are UTC and stored as sortable ISO 8601 text; JSON columns reject NaN and Infinity.
- **Schema changes:** SQLAlchemy 2.1 models with Alembic migrations, applied automatically in one
  transaction at start-up. Migrations are hand-written and reviewed; a test checks that the
  migrated schema matches the models.
- **Artifacts:** a write-once, content-addressed store (`artifacts/sha256/ab/<digest>`). Writes go
  to a temporary file in the target directory, are flushed and renamed, so a blob is complete or
  absent. Unreferenced blobs and temporary leftovers are reconciled at start-up.
- **Jobs:** a SQLite-backed queue in the API process. A job is committed as `queued` before it is
  acknowledged, claimed by a worker thread and finishes as `succeeded`, `failed` (stable error
  code), `cancelled` or `interrupted`. Jobs running at shutdown, or found running after a crash,
  become `interrupted`. Retrying creates a new attempt linked to the old one. Progress is a
  milestone text from real task steps, not an estimated percentage. Untrusted work (PDF parsing,
  strategy code) runs in a separate process started by the job, never in the worker thread itself.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Redis, Celery or another broker | Extra infrastructure for a single-user local application (PLAN.md §6.1) |
| Storing PDFs and arrays in SQLite | Bloats the database; PLAN.md §7.1 keeps large data out of SQLite |
| Path-per-project artifact layout | Content addressing gives duplicate detection and integrity checks for free; project scoping is enforced by metadata |
| SQLAlchemy `DateTime` on SQLite | Stores naive values; custom type keeps timezone awareness explicit |

## Consequences

- One API process owns the database and the queue. [ADR-0019](0019-workspace-ownership.md)
  enforces this before migration, recovery and reconciliation.
- A blob is written before the row that references it, so reconciliation runs only at start-up,
  when no import is in progress.
- Revisit if concurrent multi-process writers, very large job volumes or hosted deployment become
  requirements.
