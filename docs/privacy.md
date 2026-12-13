# Privacy and security boundaries

QuantCompile is for a single user on a trusted local computer. It does not enable
telemetry, upload crash reports, trade, store broker credentials or require a model.
The following is a project engineering review of the local web candidate, not an
independent security assessment or a guarantee about a compromised computer.

## What stays where

| Location | Contents and retention |
|---|---|
| Local workspace | SQLite metadata, extracted evidence, approvals, job and agent history, source PDFs, raw and normalized data, strategy text and results. Files are **not encrypted** by the application. Protect the directory and backups with OS permissions and disk encryption. |
| Browser | The per-launch value is removed from the URL and kept in tab session storage. The approval dialog remembers the last reviewer name in origin-local storage. Close the tab and clear site data on shared profiles. Downloads are separate files. |
| External client | Only explicitly paired resources are available through QuantCompile tools. The client's own permissions and retention policy are separate. It can transmit material to a provider. Confirm rights before pairing. |
| Research ZIP | Approved source, cited excerpts, declarations, assumptions, derived prices, fills and results. Reviewer fields are withheld. Original PDFs, market data files, agent logs and credentials are not package members. Normalized CSV bars require opt-in and rights confirmation; Parquet inputs stay separate. |

Archiving is not deletion. Deleting a project does not erase backups, files exported
elsewhere, browser state or copies retained by an agent. Unreferenced artifacts are
reconciled at the next startup. Content still referenced by another project is retained.
This is not forensic erasure. Keep confidential data out of free text, code and logs.
Recognition of common credentials, private paths and actual launch values cannot
identify every secret or license constraint. Review everything you intend to share.

## Review record: 2026-12-13

| Boundary | Controls and regression evidence |
|---|---|
| Launch and local HTTP | Reserve loopback before opening the workspace; restrict Host, Origin, request size and bearer authentication. No API access logs. Unexpected failures log an identifier, not raw exceptions. `test_cli.py`, `test_api_security.py`, `test_jobs.py`. |
| Storage and recovery | Kernel ownership lock, transactional schema upgrades, link checks and preserved artifacts when metadata is missing. `test_persistence.py`, `test_artifacts.py`, [ADR-0019](adr/0019-workspace-ownership.md). |
| PDF, dataset and package parsing | Bounded workers, time limits, exact schema and digest checks. No ZIP path extraction or imported code execution. `test_api_papers.py`, `test_dataset_normalization.py`, `test_research_package.py`. |
| Strategy code | The exact installed example works offline. All edits require the pinned isolated Linux worker; signal data only. The engine accounts independently. `test_strategies.py`, `test_phase2_gate.py`, `spikes/tests/test_isolation.py`. |
| Agent and MCP | Read-only resource scopes, opt-in proposals, expiry and revocation. Proposal text is data. Staging neither approves nor runs it. `test_agents.py`, `test_external_agent.py`, [connection guide](external-agents.md). |
| Browser and sharing | Restricted content policy, original-file integrity, output allowlist, explicit redistribution and private-value refusals. `tests/offline.py` and the [package guide](research-packages.md). |

The review led to exclusive startup, migration rollback, integrity checks on original
inputs, private logging and additional sharing guards. Subprocess resource limits are
not a full OS sandbox. Docker shares a kernel; use a trusted local daemon. OS users,
browser extensions or tools that control the host can read data. Hashes cannot establish
authorship or detect replacement of an entire workspace by someone who controls it.
Use the manual workflow when unsure about provider terms. Do not expose the API on a
network, forward the loopback port, share a start-up link or publish a workspace dump.
