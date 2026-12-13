# Third-party license inventory

**Inventory date:** 2026-12-13. Licenses come from each package's published metadata (PyPI license
expression or classifiers) or the repository's license file at the pinned revision. "Distributed"
means shipped inside a QuantCompile release artifact; nothing is distributed yet.

Policy: [ADR-0001](../adr/0001-mit-outbound-license.md). Upstream review records:
[REFERENCE_REGISTER.md](REFERENCE_REGISTER.md).

## Outbound license

| Component | License |
|---|---|
| QuantCompile source in this repository | MIT ([LICENSE](../../LICENSE)) |
| Synthetic fixtures in `fixtures/` | MIT (repository license); generated, not derived from third-party data |
| Example project files in `services/api/src/quantcompile/sample/` | MIT; byte-identical copies of the synthetic fixture paper, specification and OHLCV CSV |

## Bundled or adapted third-party code

No vendored upstream implementation. [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md)
lists production UI components and instructions for keeping the full generated notices.

## Application dependencies (locked in `uv.lock`, not yet distributed)

Runtime dependencies of `services/api` (`quantcompile-api`) and `packages/contracts`
(`quantcompile-contracts`). The [release check](../release.md#installed-app-gate)
compares installed runtime packages against the locked CycloneDX graph, including
transitive dependencies also listed in the development table. Windows includes
`pywin32`; `httpx2-jsfetch` is for Emscripten only. These are user-installed packages,
not permission to redistribute a complete Python runtime.

| Package | Version | License | Pulled in by |
|---|---|---|---|
| fastapi | 0.165.0 | MIT | quantcompile-api |
| annotated-doc | 0.0.7 | MIT | fastapi |
| starlette | 1.10.0 | BSD-3-Clause | fastapi |
| pydantic | 2.14.4 | MIT | fastapi |
| uvicorn | 0.55.0 | BSD-3-Clause | quantcompile-api |
| python-multipart | 0.0.34 | Apache-2.0 | quantcompile-api (form uploads) |
| sqlalchemy | 2.1.9 | MIT | quantcompile-api |
| alembic | 1.20.1 | MIT | quantcompile-api |
| mako | 1.4.3 | MIT | alembic |
| markupsafe | 3.0.4 | BSD-3-Clause | mako |
| pypdf | 7.2.0 | BSD-3-Clause | quantcompile-api ([ADR-0002](../adr/0002-pdf-text-extraction.md)) |
| pyarrow | 26.0.1 | Apache-2.0 | quantcompile-api (Parquet writer, reviewed 2026-12-13) |
| tzdata | 2026.6 | Apache-2.0 | quantcompile-api (pinned IANA rules, reviewed 2026-12-13) |
| jsonschema | 4.26.0 | MIT | quantcompile-contracts |
| httpx2 | 2.16.2 | BSD-3-Clause | dev group (FastAPI test client), mcp |

## Web UI dependencies (locked in `pnpm-lock.yaml`)

Production dependencies. See the generated notices for modules included after tree shaking;
the stylesheet also includes a Tailwind CSS 4.3.5 (MIT) notice.

| Package | Version | License |
|---|---|---|
| react, react-dom | 19.3.1 | MIT |
| scheduler | 0.28.0 | MIT |
| react-router | 8.5.3 | MIT |
| @remix-run/route-pattern | 0.22.1 | MIT |
| cookie-es | 3.1.1 | MIT |
| @tanstack/react-query, @tanstack/query-core | 5.108.4 | MIT |
| lucide-react | 1.83.0 | ISC |

Build and test tools (not distributed): vite 8.4.0, @vitejs/plugin-react 6.3.0, typescript 5.9.3
(Apache-2.0), tailwindcss and @tailwindcss/vite 4.3.5, vitest 5.1.2, jsdom 31.0.1,
@testing-library/react 16.3.3, @testing-library/user-event 14.6.13, @testing-library/jest-dom
8.0.0, openapi-typescript 7.13.0, prettier 3.10.1 and the @types packages, all MIT unless noted.
Their transitive packages are MIT, ISC, Apache-2.0, BSD-2-Clause, BSD-3-Clause, BlueOak-1.0.0,
Python-2.0 (argparse), MIT OR CC0-1.0 (type-fest) and MPL-2.0 (lightningcss, used unmodified by the
CSS build). `pnpm licenses list` reproduces the list.

## Development, spike and shared transitive dependencies (locked in `uv.lock`)

Playwright Python ([source](https://github.com/microsoft/playwright-python)) runs in
the separate `e2e` test group. Its pinned headless Chromium revision 1217 is a separate
test download, not a runtime dependency or a distributed browser. The harness uses
the real UI and installed local packages instead of another mocked HTTP client.

| Package | Version | License | Pulled in by |
|---|---|---|---|
| ruff | 0.17.6 | MIT | dev group |
| mypy | 2.4.1 | MIT | dev group |
| pytest | 9.2.0 | MIT | dev group |
| playwright | 1.59.0 | Apache-2.0, bundled driver LICENSE and NOTICE | e2e group |
| pyee | 13.0.1 | MIT | playwright |
| greenlet | 3.5.6 | MIT AND PSF-2.0 | playwright |
| types-jsonschema | 4.26.0.20261006 | Apache-2.0 | dev group (type stubs) |
| types-reportlab | 5.1.0.20261122 | Apache-2.0 | dev group (type stubs) |
| ast-serialize | 0.13.1 | MIT | mypy |
| librt | 0.17.0 | MIT | mypy |
| mypy-extensions | 1.2.0 | MIT | mypy |
| pathspec | 1.1.1 | MPL-2.0 | mypy |
| typing-extensions | 4.16.0 | PSF-2.0 | mypy |
| iniconfig | 2.3.1 | MIT | pytest |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | pytest |
| pluggy | 1.7.0 | MIT | pytest |
| pygments | 2.21.0 | BSD-2-Clause | pytest |
| colorama | 0.4.6 | BSD (PyPI classifier) | pytest (Windows only) |
| reportlab | 5.1.2 | BSD (PyPI classifier) | quantcompile-fixtures (fixture PDF generation) |
| pillow | 13.0.0 | MIT-CMU | reportlab, pdfplumber |
| charset-normalizer | 3.5.3 | MIT | reportlab, pdfminer.six |
| pypdf | 7.2.0 | BSD-3-Clause | quantcompile-spikes (S0-A) |
| pdfplumber | 0.11.11 | MIT (PyPI classifier) | quantcompile-spikes (S0-A) |
| pdfminer.six | 20260107 | MIT | pdfplumber |
| pypdfium2 | 5.15.2 | BSD-3-Clause, Apache-2.0 and bundled PDFium dependency licenses | pdfplumber |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | pdfminer.six |
| cffi | 2.1.1 | MIT-0 | cryptography |
| pycparser | 3.12 | BSD-3-Clause | cffi |
| jsonschema | 4.26.0 | MIT | quantcompile-spikes (S0-B) |
| attrs | 26.1.0 | MIT | jsonschema |
| jsonschema-specifications | 2025.9.1 | MIT | jsonschema |
| referencing | 0.37.0 | MIT | jsonschema, alphaspec |
| rpds-py | 2026.9.1 | MIT | jsonschema |
| alphaspec | 0.4.3 | Apache-2.0 | quantcompile-spikes (S0-B interop tests only) |
| certifi | 2026.11.20 | MPL-2.0 | alphaspec |
| mcp | 2.3.0 | MIT | quantcompile-api (external stdio adapter), quantcompile-spikes (S0-C) |
| mcp-types | 2.3.0 | MIT | mcp |
| anyio | 4.16.0 | MIT | mcp |
| annotated-types | 0.8.0 | MIT | pydantic |
| click | 8.5.1 | BSD-3-Clause | mcp |
| h11 | 0.16.0 | MIT | httpcore2 |
| httpcore2 | 2.16.2 | BSD-3-Clause | httpx2 |
| httpx2 | 2.16.2 | BSD-3-Clause | mcp |
| httpx2-jsfetch | 1.0 | BSD-3-Clause | httpx2 |
| idna | 3.20 | BSD-3-Clause | httpx2 |
| opentelemetry-api | 1.45.2 | Apache-2.0 | mcp |
| pydantic | 2.14.4 | MIT | mcp |
| pydantic-core | 2.50.5 | MIT | pydantic |
| pyjwt | 2.15.1 | MIT | mcp |
| python-multipart | 0.0.34 | Apache-2.0 | mcp |
| pywin32 | 312 | PSF classifier; additional component licenses including LGPL-2.1 for adodbapi | mcp (Windows only); installed separately, not approved as a bundled wheel |
| sse-starlette | 3.7.1 | BSD-3-Clause | mcp |
| starlette | 1.10.0 | BSD-3-Clause | mcp |
| truststore | 0.10.5 | MIT | httpx2 |
| typing-inspection | 0.4.5 | MIT | pydantic |
| uvicorn | 0.55.0 | BSD-3-Clause | mcp |

`pathspec` and `certifi` (MPL-2.0) are acceptable as unmodified development dependencies; they are
never distributed or copied. Spike dependencies support Phase 0 evidence only; a product
dependency is adopted through an ADR (pypdf: [ADR-0002](../adr/0002-pdf-text-extraction.md)).

## CI actions (pinned by commit SHA, not distributed)

| Action | Version | License |
|---|---|---|
| actions/checkout | v7.0.1 (`3d3c42e`) | MIT |
| astral-sh/setup-uv | v10.4.0 (`1db35dd`) | MIT |
| pnpm/action-setup | v6.1.1 (`73e4699`) | MIT |
| actions/setup-node | v7.1.0 (`949feb2`) | MIT |

## Developer tools (installed outside the repository)

| Tool | Version | License |
|---|---|---|
| uv | 0.13.10 | MIT OR Apache-2.0 |
| GitHub CLI | 2.106.0 | MIT |
| Node.js | 24.14.0 | MIT |
| pnpm | 11.18.0 | MIT |

## Isolated evaluation container (not in `uv.lock`, not distributed)

| Component | Version | License | Use |
|---|---|---|---|
| vectorbt | 1.2.2 | Apache-2.0 WITH Commons-Clause-1.0 | S0-D oracle only, inside `spikes/engine-oracle` |
| vectorbt's 67 transitive dependencies | pinned with hashes in `spikes/engine-oracle/requirements.txt` | as published (numpy, pandas, scipy, numba, scikit-learn, matplotlib, plotly and others) | S0-D oracle only |
| python:3.13.18-slim-bookworm | digest `f0fa218d5b06` | CPython (PSF-2.0) and Debian packages under their own licenses | Oracle base image and S0-E worker image, run locally and in CI |

Using vectorbt to evaluate semantics is not selling it; it is never imported by QuantCompile code,
bundled or used to produce user-facing results.

## External tools used by S0-C (installed by the user, not distributed)

| Tool | Version | License or terms |
|---|---|---|
| Codex CLI (`@openai/codex`) | 0.172.0 | Apache-2.0 (openai/codex) |
| Claude Code and `@anthropic-ai/claude-agent-sdk` | 2.1.331 and 0.3.337 (not run) | Anthropic Commercial Terms (`SEE LICENSE IN README.md`) |
| Node.js | 24.14.0 | MIT |

## Rejected or reference-only

| Component | License | Disposition |
|---|---|---|
| PyMuPDF | AGPL-3.0 or Artifex commercial (PyPI metadata, 1.27.2) | Rejected for QuantCompile (ADR-0001) |
| vectorbt and vectorbt-rust | Apache-2.0 WITH Commons-Clause-1.0; `docs/` AGPL-3.0 | Rejected as runtime or bundled dependency |
| poppler command-line tools (used by research-to-backtest) | GPL (`COPYING` is GPL-2.0) | Not used |
| replicalpha, paper2alpha, research-to-backtest | MIT | Reference only (see register) |
| QuantEvo-Skill | No license | Reference only; nothing may be copied |
| AlphaSpec repository | Apache-2.0 | Deferred interop adapter (see register) |
