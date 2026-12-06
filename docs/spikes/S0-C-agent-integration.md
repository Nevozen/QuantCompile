# S0-C: Agent integration (MCP, Codex, Claude, sidecar)

- **Date:** 2026-12-06
- **Environment:** Windows 11, codex-cli 0.172.0 (signed in with ChatGPT), Claude Code 2.1.331
  (installed, not run), Node.js 24.14.0, CPython 3.13.18, `mcp` Python SDK 2.3.0
- **Authorization:** the maintainer authorized real Codex smoke tests. Claude was not authorized
  and no Anthropic API key was provided, so no Claude code was run.
- **Question:** Which provider paths are officially supported, and what works on this machine?

## Scoped MCP server

`quantcompile_spikes.mcp_server` serves one authorized project over stdio with the official SDK.
Tools: `get_project_context`, `read_paper_pages` (marked `untrusted_content`, at most 5 pages),
`get_strategy_spec`, `get_dataset_metadata` and `propose_strategy_spec` (validation only: nothing
stored, approval claims rejected). There are no file system, shell, network, credential or
result tools. Refusals carry stable codes (`project_not_authorized`, `invalid_page_range`,
`not_found`, `invalid_json`).

`uv run pytest spikes/tests/test_mcp_server.py -v`: 7 passed. The official SDK client spawns the
server over stdio, lists exactly these tools and exercises each refusal. Note: with MCP SDK 2.x, an
exception other than `ToolError` reaches the client only as "Error executing tool"; refusals
therefore subclass `ToolError`.

## Codex

Protocol facts come from the installed CLI (`codex app-server generate-json-schema`), not from
memory: `initialize` (requires `clientInfo`), `account/read`, `model/list`, `thread/start`
(`cwd`, `sandbox`: `read-only`/`workspace-write`/`danger-full-access`, `approvalPolicy`:
`untrusted`/`on-request`/`never` or granular), `turn/start`, `turn/interrupt`, `turn/steer`,
server requests `item/commandExecution/requestApproval`, `item/fileChange/requestApproval`,
`item/permissions/requestApproval` (decisions such as `accept`, `acceptForSession`, `decline`),
and notifications including `item/agentMessage/delta` and `turn/completed` with status
`completed`, `interrupted` or `failed`.

`uv run python spikes/agent-smoke/codex_app_server_smoke.py` (empty temp directory, read-only
sandbox, `untrusted` approvals) recorded `spikes/agent-smoke/codex-app-server-observed.json`:

| Step | Observed |
|---|---|
| `initialize`, `initialized` | Succeeded |
| `account/read` | Account type `chatgpt`, `requiresOpenaiAuth: true` (no identifiers recorded) |
| `thread/start` | Succeeded with `sandbox: read-only`, `approvalPolicy: untrusted`, `ephemeral: true` |
| `turn/start` | Accepted; `turn/started`, `item/started`, `item/completed` (user message) streamed |
| Inference | Failed: 7 `error` notifications (`responseStreamDisconnected`, `willRetry: true`) |
| `turn/interrupt` after 90 s | `turn/completed` with status `interrupted` |

`codex doctor` explains the inference failure: this Codex installation routes ChatGPT inference
to `http://127.0.0.1:3425/backend-api/...`, where nothing is listening (connection refused, no
listener in `netstat`). Codex's configuration was not changed. As a result, a model reply and the
approval round trip could not be observed; both remain **pending verification**.

**External MCP through Codex.** `spikes/agent-smoke/codex_mcp_startup_check.py` starts
`codex app-server` with per-process `-c mcp_servers.quantcompile.*` overrides (no configuration
change). Codex reported the QuantCompile server `starting` then `ready`
(`spikes/agent-smoke/codex-mcp-startup-observed.json`). A model-initiated tool call needs
inference and is pending.

**Authentication for a distributed app.** OpenAI's Sign in with ChatGPT documentation for
open-source clients requires the app to obtain its own OAuth access token through a registered
client ID and pass it to `codex app-server` (`env_key`, Responses provider), with documented
preview limitations. The app must read its own token file, never Codex's. QuantCompile has no
registered client ID, so embedded ChatGPT-plan access is **not available** and must not be
advertised. Whether a distributed app may drive a user's own installed and signed-in Codex must be
confirmed against OpenAI's terms before it is offered.

## Claude

Verified in Anthropic's documentation (code.claude.com, retrieved 2026-12-06):

- Products using the Agent SDK should authenticate with Claude Console API keys; each end user
  supplies their own API key, subscription credentials or cloud-provider credentials, and a
  product may not intermediate or resell Claude usage.
- "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai
  login or rate limits for their products, including agents built on the Claude Agent SDK."
- The Agent SDK is governed by Anthropic's Commercial Terms; the npm package
  `@anthropic-ai/claude-agent-sdk` 0.3.337 declares `SEE LICENSE IN README.md`, so it cannot be
  bundled under the MIT license.
- The Claude Code binary must be used as published, without modification.

Not run: the API-key SDK flow and the Claude Code external-MCP flow (not authorized, no key).
Both are **pending verification**.

## Python to Node sidecar

`spikes/agent-bridge-probe/bridge.mjs` is a JSON Lines RPC child process;
`uv run pytest spikes/tests/test_node_sidecar.py -v`: 5 passed. Covered: request and response
with Unicode, a 30-second request cancelled in under 5 seconds with a structured `cancelled`
error, structured errors for unknown methods and invalid JSON, clean exit on `shutdown` and on
stdin close, and crash detection by end of stream.

## Limits of this evidence

- No model inference ran, because of the local Codex routing described above.
- The sidecar probe is plain JavaScript; TypeScript tooling arrives with the real bridge (QC-011).
- MCP was exercised over stdio only; no HTTP transport and no client authentication.

## Decision

See [ADR-0007](../adr/0007-ai-integration.md). The verification status per provider path is listed
there; pending paths stay unadvertised and the manual and external-agent workflows remain
available.
