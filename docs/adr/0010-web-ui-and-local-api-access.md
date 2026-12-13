# ADR-0010: Web UI stack and local API access control

- Status: accepted; packaging assumption superseded by [ADR-0020](0020-web-only.md)
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md)
- Related: PLAN.md §6.1, §6.2, §7.2 and §8, [ADR-0008](0008-local-first-architecture.md), [ADR-0009](0009-application-persistence.md)

## Context

Phase 1 needs the local research UI and an HTTP API that only the user's own browser tab can use.
A loopback port is reachable by every local process and, through DNS rebinding or cross-site
requests, by web pages the user visits. PLAN.md requires loopback binding, a launch secret, strict
Origin and Host checks, and CSRF and DNS-rebinding protection.

## Decision

**API access** (`quantcompile.api.security`):

- `quantcompile serve` binds to a loopback address only and refuses any other host.
- A fresh 256-bit launch token is generated at every start. The private link carries it in the URL
  fragment (`/#token=...`), which browsers never send to servers; the UI moves it into
  `sessionStorage` for that tab and removes it from the address bar.
  The CLI reserves the port before launch and prints the link only for `--no-browser` or
  when the browser could not open. Development UI origins must also be local.
- Every API route except `/api/v1/health` requires `Authorization: Bearer <token>` (constant-time
  comparison). Cookies are not used, so a cross-site page cannot ride on ambient credentials, and
  browsers cannot attach the header cross-origin without a CORS preflight, which is never approved.
- Every request needs a `Host` header naming the bound address (`127.0.0.1:<port>` or
  `localhost:<port>`), which defeats DNS rebinding. A present `Origin` header must be the app's own
  origin or an explicitly configured development origin; `Sec-Fetch-Site: cross-site` is rejected.
- Responses carry `nosniff`, `no-referrer`, `no-store` (API) and a restrictive Content Security
  Policy; the UI may not be framed. Interactive API docs are disabled because they load assets
  from a CDN; the OpenAPI document is generated offline by `quantcompile openapi`.
- Errors use one envelope: `{"error": {"code", "message", "details", "request_id"}}`.

**UI stack** (`apps/web`): React 19, TypeScript 5.9 in strict mode, Vite 8, Tailwind CSS 4,
TanStack Query 5 for server state, React Router 8 and Lucide icons; Vitest, Testing Library and
jsdom for tests; Prettier for formatting. API types are generated from the committed OpenAPI
document (`packages/contracts/openapi/api-v1.json`) with openapi-typescript, and CI fails when
either is stale. pnpm resolves only versions published at least seven days earlier
(`minimumReleaseAge` in `pnpm-workspace.yaml`). The built UI is served by the API process from
`apps/web/dist`; during development Vite proxies `/api` to it.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Session cookie set from the launch token | Needs separate CSRF tokens; header auth is simpler and equally strict |
| Token in a query string | Ends up in logs and history; the fragment is never sent |
| shadcn/ui components | Its CLI fetches and writes registry code; small, owned Tailwind components suffice for Phase 1. Revisit when complex widgets (menus, comboboxes) are needed |
| TypeScript 7 | openapi-typescript 7 declares `typescript ^5`; move together when it supports 7 |
| ESLint | Deferred: strict TypeScript and tests cover Phase 1; add when rules beyond type checks are justified |

## Consequences

- Any local process running as the same user can still read the printed link or the data
  directory; local isolation from such processes is out of scope (PLAN.md §9.1).
- Reloading a tab keeps the token; a new tab or a server restart needs the new start-up link.
- Tauri packaging (Phase 6) can pass the token to its webview directly instead of a URL fragment.
