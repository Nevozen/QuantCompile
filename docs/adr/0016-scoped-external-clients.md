# ADR-0016: Time-limited external tools, not embedded accounts

- Status: accepted (external path only)
- Date: 2026-12-13
- Related: QC-012, QC-013, QC-015, [S0-C](../spikes/S0-C-agent-integration.md), ADR-0007,
  ADR-0010, ADR-0015, PLAN sections 5 and 9

## Choice

Use the existing locked official Python MCP SDK 2.3.0 (MIT). No upstream agent prompts,
credential code or strategy implementations are adopted. A client runs a stateless stdio
adapter, not a second application that can migrate, recover jobs or open the user's database.
Because agents must not inherit the UI secret, the adapter generates its own 256-bit random
key in memory. Its public fingerprint is the only pairing information the client sees.

The authorized UI grants the fingerprint access to a fixed selection within one project.
Check ownership before publishing the grant. Only `/api/v1/mcp/call` accepts the adapter
key, using the MCP authorization scheme, not a UI bearer. This is an internal loopback
exchange, not an HTTP MCP server. Keep Host, Origin, fetch metadata, body size and output
limits. Tool arguments cannot select a project, path or URL. Expiry, request budget,
disconnect and restart stop new calls. Revocation cannot recall data already sent or
cancel a call admitted before revocation. Treat the local OS, CLI and environment as trusted.

Keep the validation-only specification tool. A separate, **opt-in** ability to submit
candidates is necessary for the reviewed inbox: write only a completed agent proposal,
never an analysis revision, specification revision, strategy, run or approval. Validate
and recheck bindings through the same application services as the offline adapter. Only
the UI can stage and then separately approve. Log tool name and disposition, not raw
arguments, process output, fingerprints, credentials or excerpts. Obvious credential
patterns are refused; this cannot classify all private data. The user must review scope.

The Codex adapter implements only the official app-server subset needed for a local
interoperability test. Its Python probe uses a temporary profile, bounded stdio, a
read-only ephemeral thread and a single local MCP registration. It rejects server requests
and never starts a model turn. The request shapes were checked against
`codex app-server generate-json-schema` from CLI 0.172.0. Do not infer paid-model access
or availability from a successful test. Real inference is controlled by the external
client, not the Node fixture or the application. No CLI credential files are inspected.

## Evidence

Windows, 2026-12-13, Python 3.13, Codex CLI 0.172.0, MCP SDK 2.3.0:

1. Imported the synthetic PDF into a new, temporary project. Used `initialize`,
   `initialized`, `thread/start` and `mcpServer/tool/call` in the installed app-server.
   Paired the resulting stdio server for PDF pages 1-3 plus inbox submission.
2. The external coding agent (Devin) read those pages and the contract through this client
   and drafted an independent specification with `short_days` and `long_days`, plus
   explicitly pending 8/4 bps stress assumptions. Validation wrote no draft. Submission
   returned `pending_review`, `unapproved_assumption` and `unresolved_missing_input`.
3. Revoked that grant. Simulated a local review on the disposable fixture only, staged
   the proposal, accepted costs in revision 2 and approved that revision. Issued a fresh
   grant for that revision and the inbox. The agent read it and proposed a different
   trailing-window Python implementation via the same client. Local staging produced an
   `agent` draft with the Docker runtime. Zero runs; no generated code executed.
4. CI uses the official SDK client, no Codex installation or model credentials. See
   `test_external_agent.py` for separate-key enforcement, cross-project refusal, range
   limits, revocation, scope expiry, privacy and validation-only behavior.

This verifies an **external agent** workflow using the real Codex client as transport,
not Codex model generation. The inference proxy used for S0-C was unavailable during
this check. No embedded subscription access, no Claude SDK or Claude Code verification.
The maintainer's Claude deferral stands. Do not advertise either embedded provider.
