# ADR-0015: Supervised sessions and review-only proposals

- Status: accepted
- Date: 2026-12-13
- Related: QC-011, QC-014, ADR-0007, ADR-0009, ADR-0013, S0-C

Use a single task per session, identified by its persistent job ID. The backend binds a
project, target, provider, task, source digest and base version. The TypeScript bridge ships
as an application resource, runs on Node 24 with native type stripping and receives a
bounded JSON Lines v1 request on stdin. No shell, provider environment, module installation
or application directory is supplied. Node permissions reduce accidental access, not an
isolation boundary for untrusted code. Only reviewed adapter code runs there.

The fixture adapter is deterministic, not a model. Paper and spec tasks require the exact
fixture PDF digest; code requires its approved SMA rules. Attempt diagnostics receive a
failure code or warning count, not a dump of the project. Interpretations select vetted
notes linked to the attempt; they cannot provide or rewrite computed numbers.

Require matching request IDs, ordered events, complete valid JSON, a terminal event and
clean process exit. Cap bridge input and output at 256 KiB each, 32 lines and 20 seconds.
Cancellation kills the disposable child. Never persist raw process logs. The backend
maps events to known messages; the job is authoritative for terminal state. Migration
`0006` adds a project-owned activity table. Clients can replay it via `GET
/projects/{project_id}/agents/events?after=<cursor>` under `/api/v1` or poll a selected
session. This keeps the same bearer authentication as other local requests.

Only independently validated candidates (128 KiB) appear in the inbox. Validate evidence
against the selected PDF, refuse agent-supplied review decisions, keep unresolved assumptions
visible and recheck bindings at staging. Hash the session, project, inputs and candidate
together. Use the session ID as a unique decision key and create the draft in that same
transaction. Dismissal creates no revision. A new specification is a separate draft;
analysis and signal revisions use optimistic concurrency. The ordinary editor, approval
ledger, worker and execution gates still apply. No automatic retry or optimization.

Back up the closed data directory before upgrading. To roll back, restore the matching
backup with the previous application version, not an older binary against newer metadata.
