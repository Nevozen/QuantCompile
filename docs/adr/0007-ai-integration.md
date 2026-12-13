# ADR-0007: Provider-neutral AI integration through official paths only

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md), on the evidence from spike S0-C
- Related: PLAN.md §5, [S0-C report](../spikes/S0-C-agent-integration.md), [ADR-0001](0001-mit-outbound-license.md), [ADR-0008](0008-local-first-architecture.md)

Update (2026-12-13): [ADR-0016](0016-scoped-external-clients.md) records the verified
external-client path. Embedded accounts remain unavailable; validation and optional
submission to a local inbox are distinct operations.

## Context

QuantCompile must work without any AI provider, support users' own Codex and Claude access through
provider-approved authentication, and never extract or proxy credentials. S0-C verified the Codex paths
end to end on Windows and the Claude requirements from documentation only.

## Decision

- The backend talks to a Node/TypeScript agent bridge over a versioned JSON Lines protocol on
  stdio, supervised as a child process (request ids, cancellation, structured errors, crash
  detection, shutdown on stdin close). Providers are adapters behind one contract (PLAN.md §5.2);
  a deterministic mock adapter serves CI and demos.
- **Codex:** the official `codex app-server` protocol over stdio. Protocol types are generated
  from the supported CLI version (`codex app-server generate-json-schema` or `generate-ts`) and
  pinned per version. QuantCompile never reads Codex credential files. Embedded ChatGPT-plan
  access requires Sign in with ChatGPT with a registered client ID and is not offered until one
  exists. Driving a user's own installed and signed-in Codex is technically verified at the
  protocol level and is offered only after OpenAI's terms for that use are confirmed.
- **Claude:** the Agent SDK only with the user's own Anthropic API key or cloud-provider
  credentials, never claude.ai sign-in. The SDK is used as a separately installed dependency under
  Anthropic's Commercial Terms and is not bundled into MIT-licensed artifacts.
- **External agents:** a scoped stdio MCP server built on the official MCP Python SDK (MIT) exposes
  read tools and validation-only proposals for one authorized project. Approvals, code execution
  and result changes never happen through MCP tools.
- Untested provider paths are labelled unavailable or pending in the UI and documentation.

Verification status on 2026-12-06:

| Path | Status |
|---|---|
| MCP server with the official SDK client | Verified (tests in CI) |
| Codex app-server: initialize, account read, thread and turn start, events, interrupt | Verified on Windows |
| Codex app-server: model reply and approval round trip | Verified on Windows (approval request declined, command not run) |
| Codex calling a QuantCompile MCP tool | Verified; non-interactive `exec` needs `default_tools_approval_mode` for the server |
| Claude Agent SDK with API key | Deferred by the maintainer (2026-12-06); not verified |
| Claude Code with the QuantCompile MCP server | Deferred by the maintainer (2026-12-06); not verified |
| Python to Node sidecar supervision | Verified (tests in CI) |

On 2026-12-06 the maintainer decided not to pursue Claude verification for now. Claude stays
unverified and unadvertised until that decision is revisited; Phase 0 closes with this item open.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Reading Codex or Claude token files to call provider APIs | Credential extraction; prohibited by PLAN.md §5.1 and provider terms |
| claude.ai login inside QuantCompile | Not allowed for third-party products without Anthropic's approval |
| Calling model APIs directly from the Python backend | Possible later for API-key users; the bridge keeps provider SDKs out of the backend process |
| MCP as the only integration | Keeps working with any MCP client, but loses streaming approvals inside the QuantCompile UI |

## Consequences

- Manual mode and the external-agent MCP workflow do not depend on any provider verification.
- Each supported Codex CLI version needs regenerated protocol types and a recorded smoke test.
- Phase 3 cannot claim a working real-agent workflow until the pending rows are verified.
