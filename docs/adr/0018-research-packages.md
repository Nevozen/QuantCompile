# ADR-0018: Inspectable packages with constrained offline replay

- Status: accepted
- Date: 2026-12-13
- Related: QC-017, ADR-0012 through ADR-0014, ADR-0017, [guide](../research-packages.md)

## Decision

Export only a selected successful attempt through an authenticated local POST. Read the
historical review records, original immutable revision, implementation, manifest and
verified outputs. Supersession is not deletion. Validate their bindings and all scenario
hashes; a failed check blocks the package. The client supplies the expected result hash
and separately opts in to a rights-checked normalized dataset. Never recurse over project
files or include a PDF, private agent state, raw CSV, arbitrary columns or reviewer names.
Reject recognizable credentials rather than altering hashed content to conceal them.

Use Python's standard library and the locked Arrow dependency. Write a fixed, flat
allowlist under `research-package/`, with fixed timestamps, uncompressed regular files
and checksums for every member except the index itself. Include a whole-ZIP digest in
the download response. The index is not a signature. Checksums from the package alone
cannot prove who created it or prevent someone replacing the entire archive.

Verification runs in an isolated-mode Python subprocess with no app session. Refuse
unknown layouts, duplicate or non-regular members, compression and out-of-bound lengths.
Never extract paths. The parent limits input size and runtime. The child limits memory
where supported by the PDF worker policy. No model calls or custom strategy execution.
Replay regenerates Parquet from an original CSV with matching digest or a normalized
six-column CSV. It never parses Parquet received from an archive. Check exact hashes for
the reviewed plan, source, full results, all validation portfolios and report. Regenerate
the machine-readable numerical extracts. Human-authored notes, original evidence and
prior exposure remain declarations; independent paper review is still necessary.
