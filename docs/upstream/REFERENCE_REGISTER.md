# Upstream reference register

Phase 0 source review of the P0 upstream repositories listed in PLAN.md section 17.1. Each record
states what was inspected, at which exact revision, what was observed as opposed to claimed, and
the adoption decision under the license policy in [ADR-0001](../adr/0001-mit-outbound-license.md).

- **Review date:** 2026-12-06
- **Reviewer:** Devin (AI coding agent), recording decisions under the maintainer's standing
  delivery authorization in AGENTS.md. The maintainer can revise any decision by updating this
  register and the related ADR.
- **Method:** read-only clones (`git clone --filter=blob:none`) kept outside the product worktree in
  `../QuantCompile-upstream/<repo>`, files marked read-only after cloning. During source review no
  upstream installer, script, test or package was executed. Agent-instruction files inside upstream
  repositories (`AGENTS.md`, `CLAUDE.md`, `SKILL.md`, prompt references) were read as untrusted data.
- **Decision vocabulary** (PLAN.md §17.3): `adopt_dependency`, `adapt_with_attribution`,
  `reference_only`, `reject`, `defer`.
- **Copied material:** none. No upstream code, prompts, templates, assets or tests are in this
  repository.

## Summary

| Upstream | Pinned revision | License observed | Decision | Main reason |
|---|---|---|---|---|
| [replicalpha](#replicalpha) | `c552f9b` | MIT; vendored MIT components | `reference_only` | Cross-sectional factor paradigm, generated code executed in-process, PyMuPDF (AGPL-3.0) extraction path |
| [QuantEvo-Skill](#quantevo-skill) | `9c04889` | none selected | `reference_only` | No license; ideas reimplemented independently |
| [research-to-backtest](#research-to-backtest) | `76fb0e3` | MIT | `reference_only` | Prompt/skill suite without tests; backtest stage unimplemented |
| [AlphaSpec](#alphaspec) | `31bdcec` (`v0.4.3`) | Apache-2.0 | `defer` (optional interop adapter) | No paper-evidence or assumption model; rapid contract churn; interop tested in S0-B |
| [paper2alpha](#paper2alpha) | `69f7db8` (`v0.1.0`) | MIT; vendored MIT components | `reference_only` | PyMuPDF (AGPL-3.0), no page evidence in schema, English support not implemented |
| [VectorBT](#vectorbt) | `16eae93` (`v1.2.2`) | Apache-2.0 WITH Commons-Clause-1.0 (code), AGPL-3.0 (`docs/`) | `reject` as engine dependency; `reference_only` for semantics | Commons Clause fails the ADR-0001 license gate; used only as an isolated development oracle in S0-D |

## replicalpha

| Field | Record |
|---|---|
| URL | https://github.com/VernonOY/replicalpha |
| Revision | `c552f9b3d667c560828fa4743784bcc6c35b7fcc` on `main` (2026-05-02). Latest tag `v0.1.0` (2026-04-24). |
| Maintenance evidence | 38 commits from 2026-04-22 to 2026-05-02 by one author; no commits in the seven months before review. CI workflow `.github/workflows/ci.yml`. |
| Inspected paths | `README.md`, `LICENSE`, `LICENSE-VENDORED.md`, `CHANGELOG.md`, `pyproject.toml`, `src/replicalpha/core/codegen.py`, `src/replicalpha/core/orchestrator.py`, `src/replicalpha/core/backtest.py`, `src/replicalpha/core/agent/tool_registry.py`, `src/replicalpha/vendored/` (listing), `frontend/replicalpha.html`, `tests/` (listing) |
| License and notices | `LICENSE`: MIT, copyright 2026 VernonOY. `LICENSE-VENDORED.md`: MIT texts for vendored paper2alpha (`69f7db8`) and qtype (`5277e43`). The vendored paper2alpha tree also contains `context_distiller` (MIT, `fdbd6cc`, documented only in paper2alpha's own notice file, not in replicalpha's). No NOTICE file; no SPDX headers. |
| Claims vs observed | Claims "PDF → factor code → backtest → Red Team → reproducibility score". Observed: extraction uses the vendored paper2alpha (PyMuPDF plus an OpenAI or Anthropic API call). Codegen translates a whitelisted formula language through the Python AST without `eval`, with an LLM fallback. Generated factor modules, including LLM output, are loaded and executed in the host process via `importlib` (`orchestrator._load_compute`, `tool_registry`). The backtest is a quintile long-short information-coefficient backtest with weekly rebalancing and, per its README, no transaction costs, slippage or position sizing. Panels fall back to pickle (`to_pickle` / `read_pickle`) when Parquet is unavailable. A skipped backtest returns a zero-filled result (`_empty_backtest`) instead of undefined values. The README states 52 tests; the snapshot has 209 test functions. Tests were read, not executed. |
| Markets and data | Chinese A-shares (CSI 300 demo through Tushare Pro); bundled synthetic 20-ticker sample. |
| Authentication and network | `OPENAI_API_KEY` or Anthropic key for extraction; `TUSHARE_TOKEN` for the demo; the frontend loads React and Babel from unpkg.com and fonts from Google Fonts at runtime. |
| Dependencies | click, rich, pydantic, pandas, numpy, scipy, statsmodels, fastapi, uvicorn, openai, anthropic, pymupdf (AGPL-3.0 or Artifex commercial), jinja2, pyyaml. Python >=3.11 (CI 3.11 and 3.12). |
| Candidate modules | Staged pipeline with an artifact per stage; findings reported as named checks with severity; whitelisted formula translation through the AST. |
| Security and isolation risks | Unsandboxed in-process execution of generated code; pickle deserialization of run artifacts; unpinned CDN scripts; HTTP upload endpoint. |
| Redistribution and data obligations | MIT notices only if code were copied (none is). Demo market data is subject to Tushare terms. |
| Integration and maintenance effort | High: different research paradigm, AGPL dependency to remove, sandboxing to retrofit. |
| **Decision** | **`reference_only`** |
| Rationale | Fails the security gate (generated code runs in-process; pickle artifacts) and the semantic fit (no costs, no single-asset execution model); the extraction path depends on an AGPL-3.0 library. QuantCompile independently implements the general ideas: explicit per-stage artifacts, check-based findings with caveats, and a restricted expression language translated without `eval`. It does not adopt a single reproducibility score. |
| Tests and fallback | No compatibility tests required. Fallback: QuantCompile-owned pipeline stages (PLAN.md §4). |

## QuantEvo-Skill

| Field | Record |
|---|---|
| URL | https://github.com/EthanAlgoX/QuantEvo-Skill |
| Revision | `9c0488958ef1e6ff1602505d69f1908f124a6e76` (2026-10-08). No tags; `pyproject.toml` declares 0.2.0. |
| Maintenance evidence | 4 commits from 2026-09-30 to 2026-10-08, 2 author identities. No CI workflow in the snapshot. |
| Inspected paths | `README.md`, `pyproject.toml`, `skills/quantevo/SKILL.md` (as data), `skills/quantevo/references/backtest.md`, listings of `skills/quantevo/scripts/quantevo_runtime/`, `scripts/` and `tests/` |
| License and notices | No license. No LICENSE file; the README section "Acknowledgments and license" states that a license has not been selected yet. All rights are reserved by default. |
| Claims vs observed | Claims a Codex and Claude Code research workflow backed by deterministic local tools. Observed: a portable host-agent skill with a standard-library runtime that evaluates one strategy kind, a JSON `sma_cross` object (`fast`, `slow`, `position_weight`). Signals use completed bars and fill at the next bar's open with adverse slippage and fees; single asset, long-only, fractional inventory; annualization requires an explicit periods-per-year value; results record SHA-256 fingerprints of inputs and engine and existing outputs are never overwritten. Research studies keep every trial with budgets and select by strictly higher in-sample Sharpe. Protected holdouts are an unchecked roadmap item. Paper-trading workers run as detached background processes. 25 test functions (unittest), read but not executed. |
| Markets and data | User-supplied OHLCV CSV with timezone-aware timestamps; synthetic examples. |
| Authentication and network | None in the runtime; the host AI client keeps its own authentication. `scripts/install_skill.py` copies the skill into host-agent configuration directories (not run). |
| Dependencies | None at runtime (standard library). Python >=3.9. |
| Candidate modules | Host-agent pattern for an external-agent mode; trial registry that keeps rejected attempts; input fingerprints; write-once outputs. |
| Security and isolation risks | Installer writes into the user's agent configuration; skill text steers host agents; detached processes outlive the session. |
| Redistribution and data obligations | Nothing may be copied without a license. |
| Integration and maintenance effort | Not applicable (reference only). |
| **Decision** | **`reference_only`** (required by ADR-0001 and PLAN.md §15 while no license exists) |
| Rationale | QuantCompile independently implements general ideas, not expression: the AI proposes while a trusted engine computes, every attempt is retained, inputs are fingerprinted and outputs are immutable. Strict in-sample Sharpe selection is not adopted; QuantCompile must not optimize against held-out data. |
| Tests and fallback | Not applicable. The external-agent workflow is verified in S0-C through a QuantCompile MCP server instead of a skill. |

## research-to-backtest

| Field | Record |
|---|---|
| URL | https://github.com/lilechen/research-to-backtest |
| Revision | `76fb0e3b6bb05b0ebffe087335fa01fe5504aa50` (2026-07-12). No tags. |
| Maintenance evidence | 15 commits on 2026-07-11 and 2026-07-12 by one author; no commits since. No CI. |
| Inspected paths | `README.md`, `README.en.md`, `STATUS.md`, `LICENSE`, `skills/*/SKILL.md`, `skills/specify-backtest/references/spec-schema.yaml`, `skills/extract-trading-system/references/extract-and-chunk.py`, `examples/` (listing) |
| License and notices | MIT, copyright 2026 lilechen. No NOTICE file. |
| Claims vs observed | Claims "PDF → human strategy → structured spec → backtest". Observed: stages 1 and 2 are agent prompts and templates that produce Markdown and YAML; stage 3 (`run-backtest`) is a documented placeholder ("not implemented", targeting akquant) and `STATUS.md` shows it pending for all three examples. There are no automated tests ("CI + automated diff comparison: planned"). The only script shells out to the poppler `pdfinfo` and `pdftotext` command-line tools. Examples summarize copyrighted trading books. |
| Markets and data | Trading books (US equities, futures trend following). |
| Authentication and network | None in the repository; runs inside a host agent. |
| Dependencies | poppler command-line tools (external, not bundled). |
| Candidate modules | The "operationalization log" idea: each source wording mapped to a machine predicate with a fidelity-risk grade; non-computable rules excluded and logged rather than force-coded; PDF page index recorded separately from printed page numbers; framework-agnostic execution fields (fill timing, slippage and commission in basis points). |
| Security and isolation risks | Prompt files are designed to steer agents; not executed here. |
| Redistribution and data obligations | MIT notice if prompt text were copied (not planned). Book-derived examples are not redistributable by QuantCompile. |
| Integration and maintenance effort | Low for ideas; nothing executable to integrate. |
| **Decision** | **`reference_only`** |
| Rationale | No tested executable component exists to reuse, and QuantCompile's agent instructions must target its own scoped tools. Ideas carried into the S0-B specification draft: assumptions with origin and review status, explicit unsupported requirements, and evidence locators with a PDF page index plus an optional printed label. |
| Tests and fallback | Not applicable. |

## AlphaSpec

| Field | Record |
|---|---|
| URL | https://github.com/openalpha-dev/alphaspec |
| Revision | `31bdcec7c642801f54389225f23799f8926cab56` = tag `v0.4.3` (2026-10-20). PyPI `alphaspec` 0.4.3 uploaded 2026-10-20. |
| Maintenance evidence | 12 commits from 2026-10-09 to 2026-10-20 by one author identity; eight releases (0.1.0 to 0.4.3) in 11 days; no commits in the 47 days before review. CI, Pages and release workflows. |
| Inspected paths | `README.md`, `LICENSE`, `pyproject.toml`, `CHANGELOG.md`, `docs/MARKETS.md`, `schema/0.4/artifact.schema.json`, `schema/0.4/common.schema.json`, `src/alphaspec/validate.py`, `src/alphaspec/client.py`, `src/alphaspec/mcp_server.py`, `src/alphaspec/lints.py` (rule codes), `conformance/cases/` (listing), `tests/` (listing) |
| License and notices | Apache-2.0 (full text in `LICENSE`; `license = "Apache-2.0"` in `pyproject.toml`); authors "OpenAlpha contributors". No NOTICE file; no per-file headers. |
| Claims vs observed | Claims an auditable JSON strategy language that can be checked without a sandbox. Observed: JSON Schema draft 2020-12 documents (`artifact`, `score`, `gate-result`, `evidence`, `capabilities`) for contract versions 0.1 to 0.4, all retained. `validate.py` validates offline with jsonschema and referencing, then applies 27 semantic lint rules (AS001 to AS022, AS101 to AS105) backed by conformance cases. `execution.fillTiming` supports `NEXT_OPEN` (default) and `BAR_CLOSE`; sizing supports `FIXED_PCT` and `ATR_RISK`; `producer.searchTrials` records how many candidates were tried. The market registry includes `crypto_spot` but is centred on Chinese markets. `client.py` and the MCP tools `submit`, `evaluate` and `gate_result` send documents to a hosted runtime (reference: EasyQuant) over HTTPS with `ALPHASPEC_API_KEY`. Indicator semantics come from its catalog and the runtime; fees and slippage are runtime settings, not document fields. Its `evidence` document is runtime execution evidence, not paper evidence. 35 test functions plus parametrized conformance cases, read but not executed during source review. |
| Markets and data | `cn_stock`, `cn_etf`, `cn_convbond`, `cn_future`, `cn_option`, `hk_stock`, `us_equity`, `crypto_spot`. |
| Authentication and network | Validation is offline; submission requires a hosted runtime and an API key. |
| Dependencies | jsonschema >=4.18 (MIT), referencing >=0.30 (MIT), certifi (MPL-2.0); optional mcp >=1.2 (MIT). Python >=3.10. |
| Candidate modules | Optional export or import adapter for the supported strategy subset; ideas: a declarative rule tree with no code surface, `searchTrials`, versioned schemas with conformance cases. |
| Security and isolation risks | Offline validation is code-free. Remote submission tools must not be exposed through QuantCompile (network access to a third-party service). |
| Redistribution and data obligations | Apache-2.0: ship the license text and mark modifications if schema files are redistributed; no NOTICE file to carry. |
| Integration and maintenance effort | Medium for a lossy export adapter; high to make AlphaSpec the internal contract (catalog-defined indicator semantics, runtime-defined costs, contract churn). |
| **Decision** | **`defer`**: QuantCompile keeps its own versioned specification; an optional AlphaSpec export adapter is assessed in S0-B and, if useful, scheduled after the MVP. |
| Rationale | AlphaSpec lacks fields the QuantCompile contract must carry: paper evidence locators, assumption origin and approval, unknown or missing inputs, research mode, warm-up and an explicit cost model. Its semantics are anchored to a hosted runtime. Its declarative approach and conformance-case testing are strong references. |
| Tests and fallback | S0-B ([report](../spikes/S0-B-strategy-specification.md)): an SMA-crossover subset exported to an AlphaSpec 0.4 artifact passed `alphaspec` 0.4.3 validation (schema and 27 lint rules) with no issues; evidence, assumptions, costs, warm-up and approval are dropped; crossover boundary semantics are not defined by AlphaSpec; no importer was built. Decision unchanged. Fallback: internal contract only. |

## paper2alpha

| Field | Record |
|---|---|
| URL | https://github.com/VernonOY/paper2alpha |
| Revision | `69f7db8337762378f9461c3b0929479e16c0f58b` = tag `v0.1.0` (2026-04-21) |
| Maintenance evidence | 20 commits on 2026-04-21, 2 author identities; no commits since. CI workflow present. |
| Inspected paths | `README.md`, `LICENSE`, `LICENSE-VENDORED.md`, `pyproject.toml`, `src/paper2alpha/core/pdf_parser.py`, `src/paper2alpha/core/models.py`, `src/paper2alpha/vendored/qtype/core/analyzer.py`, `src/paper2alpha/vendored/qtype/core/rules/`, `tests/` (listing) |
| License and notices | MIT, copyright 2026 VernonOY. Vendored qtype (`5277e43`) and context-distiller (`fdbd6cc`), both MIT, with texts in `LICENSE-VENDORED.md`. |
| Claims vs observed | Claims extraction of executable factors from Chinese and English research PDFs. Observed: the README says "Chinese brokerage reports first" and lists English (arXiv, SSRN) support as a v0.2 roadmap item; generated factor bodies are stubs that raise `NotImplementedError`. `pdf_parser.py` uses PyMuPDF (`fitz`) and keeps per-page text, but section detection only matches Chinese numeral headings. `ResearchCard` (pydantic, `extra="forbid"`) has no page or section evidence fields, requires `chinese_name`, and models reported metrics as information coefficients only. Extraction requires `OPENAI_API_KEY`. qtype rules are AST heuristics: QT001 flags a negative integer literal passed positionally to `.shift(...)`, QT002 forbidden function names, QT003 universe functions without survivorship identifiers, QT004 merges without explicit keys, QT005 forward-return naming. 43 test functions, read but not executed. |
| Markets and data | Chinese equity factor research. |
| Authentication and network | OpenAI API key. |
| Dependencies | click, rich, pydantic, pymupdf (AGPL-3.0 or Artifex commercial), openai, jinja2. Python >=3.11. |
| Candidate modules | Page-level text extraction pattern; static leakage lint catalogue as a supplementary heuristic. |
| Security and isolation risks | qtype only parses source (no execution); extraction sends PDF text to OpenAI. |
| Redistribution and data obligations | MIT notices for any adapted code (none). |
| Integration and maintenance effort | Medium to high: replace PyMuPDF, add evidence locators and English handling, drop Chinese-specific required fields. |
| **Decision** | **`reference_only`** |
| Rationale | The PyMuPDF dependency conflicts with ADR-0001, the schema has no evidence locators and English support is not implemented. qtype-style static checks may be reimplemented independently in Phase 4 as a supplement to dynamic prefix-invariance tests; static rules are easy to evade (QT001 misses `shift(periods=-1)` and computed offsets). |
| Tests and fallback | Permissively licensed PDF parsers are evaluated in S0-A; leakage diagnostics are implemented independently (PLAN.md §4.8). |

## VectorBT

| Field | Record |
|---|---|
| URL | https://github.com/polakowo/vectorbt |
| Revision | `16eae937db92ce990db544af5ac9434b1b1f4226` = tag `v1.2.2` (2026-11-28). PyPI `vectorbt` 1.2.2 uploaded 2026-11-28. |
| Maintenance evidence | 1,166 commits since 2017 by 45 author identities; releases v1.1.2 (2026-10-09), v1.2.0 (2026-10-19), v1.2.1 (2026-11-11), v1.2.2 (2026-11-28). Test, docs, Docker and PyPI workflows. 993 test functions. |
| Inspected paths | `LICENSE.md`, `docs/LICENSE.md`, `docs/docs/terms/license.md`, `pyproject.toml`, `rust/Cargo.toml`, `rust/pyproject.toml`, `rust/README.md`, `vectorbt/_settings.py` (portfolio defaults), `vectorbt/portfolio/nb.py` (`buy_nb`, `sell_nb`), `vectorbt/portfolio/base.py` (`from_signals` signature), `tests/` (listing) |
| License and notices | Root `LICENSE.md` is the "Commons Clause" License Condition v1.0 applied to the Apache License 2.0 ("Software: vectorbt; License: Apache 2.0 with Commons Clause; Licensor: Oleg Polakow") and is the package's `license-files`; the PyPI license field is empty. The optional Rust engine `vectorbt-rust` declares `Apache-2.0 WITH Commons-Clause-1.0`. `docs/LICENSE.md` is the GNU AGPL v3 for documentation sources. The Commons Clause withholds the right to "Sell", defined to include hosting or consulting and support services whose value derives entirely or substantially from the software, and requires the condition to accompany any license notice. |
| Claims vs observed | Observed in source: buy fills at `price × (1 + slippage)` and sell fills at `price × (1 − slippage)`; proportional fees are charged on notional, plus optional fixed fees; an unlimited-size buy spends all available cash so that notional × (1 + fees) equals cash. Defaults: `init_cash=100`, `size=inf`, `size_type="amount"`, `accumulate=False`, `upon_long_conflict="ignore"`, `signal_direction="longonly"`, `min_size=1e-8`, `reject_prob=0`. Orders fill at the supplied `price` array (default close), so next-open execution requires the caller to shift signals by one bar and pass `price=open`. Behaviour against hand-calculated fixtures is measured in S0-D. |
| Markets and data | Generic arrays; optional data download modules. |
| Authentication and network | None for backtesting. |
| Dependencies | numpy >=2.4.6, pandas >=3.0.3,<4.0, scipy, matplotlib, plotly, nbformat, ipywidgets, anywidget, numba >=0.66, dill, tqdm, dateparser, imageio, scikit-learn, schedule, requests, pytz, mypy_extensions; optional Rust engine. Python 3.11 to 3.14. |
| Candidate modules | Engine adapter (the initial candidate in PLAN.md §4.6). |
| Security and isolation risks | Large dependency surface for a trusted component; dill-based (pickle) persistence features. |
| Redistribution and data obligations | The Commons Clause must accompany any license notice; vectorbt cannot be part of a sold product or paid hosting or support whose value derives substantially from it. |
| Integration and maintenance effort | Low to call; not achievable within ADR-0001 for a distributed MIT product without a separate license from the licensor. |
| **Decision** | **`reject`** as a runtime or bundled engine dependency; **`reference_only`** for execution semantics. Used only in S0-D as an isolated, development-only differential oracle that is never added to the product lockfile or distributed. |
| Rationale | Fails the license hard gate under ADR-0001 (use-restricted terms). PLAN.md §4.6 fallback applies: a small, independently tested deterministic simulator for the supported subset. |
| Tests and fallback | S0-D ([report](../spikes/S0-D-engine-semantics.md)): vectorbt 1.2.2 ran in a network-less, read-only container on 14 golden cases and a 731-bar parity case. Fill prices, quantities and fees agree within 1.8e-12 relative, equity within 1.0e-15, and volatility, Sharpe and Sortino agree when computed on the same window. Its defaults ignore conflicting signals, ignore warm-up, fill across timestamp gaps, drop last-bar signals silently, return `nan`/`inf` for undefined statistics and count the open position in win rate and profit factor. Decision unchanged. Fallback adopted: QuantCompile-owned simulator ([ADR-0004](../adr/0004-backtest-engine.md)). |
