# ADR-0019: Exclusive ownership and recovery before serving a workspace

- Status: accepted
- Date: 2026-12-13
- Related: QC-018, ADR-0009, ADR-0010, [recovery](../recovery.md)

## Decision

A second instance must not interrupt another process's jobs, reconcile its pending
artifacts or issue a launch link for a different listener. Reserve a loopback socket
first, then take an OS lock on a persistent file inside the selected workspace.
Use Windows byte-range locking or POSIX `flock`; never decide ownership from file
existence, timestamps or a PID. The kernel releases the lock on process exit. Stop the
workers and dispose database connections before closing the handle on normal shutdown.
Use a local filesystem; network shares and adversarial control of the host are out of scope.

Begin an actual SQLite write transaction before Alembic DDL. A failed migration must
leave both tables and the version stamp at the preceding revision. Do not create a new
database and reconcile away existing research if metadata is missing. Refuse links and
junctions in managed storage, and enumerate only known blob buckets when reconciling.
Detect damaged content before reusing an existing hash. Check the original PDF before
serving it, and both PDF and CSV before approving, executing or exporting a run.

Do not log request URLs, exception details, SQL values or the automatic browser link.
Use request or job identifiers for unexpected failures. A user requesting a printed
start-up link must keep terminal output private. Uploaded bodies use fixed lengths;
streaming transfer encodings are not supported. This does not encrypt data at rest or
make a workspace safe to open from an untrusted source.
