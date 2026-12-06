# Upstream technical evaluation

**Status:** Phase 0, in progress (2026-12-06). This report compares reuse options for each
QuantCompile subsystem. Per-repository facts and pinned revisions are in
[REFERENCE_REGISTER.md](REFERENCE_REGISTER.md); licenses are in
[LICENSE_INVENTORY.md](LICENSE_INVENTORY.md). A spike result is only listed here once its
evidence (code, tests, exact commands and observed output) is in the repository.

## Method

- Process: Observe → Reuse → Adapt → Upgrade (PLAN.md §1.4).
- Rubric (PLAN.md §17.3), recorded as evidence rather than numeric scores:
  1. License and provenance clearance — hard gate, judged against [ADR-0001](../adr/0001-mit-outbound-license.md).
  2. Security boundary — hard gate: no unsandboxed execution of generated code, no unsafe
     deserialization, no hidden network access or credential handling.
  3. Correctness against independent fixtures — hard gate for anything that computes results.
  4. API fit, maintainability, installation complexity and development time saved.
- Upstream claims are not evidence. Source review establishes what code does; only spikes on
  synthetic data establish behaviour.

## Hard gates from source review

| Upstream | License gate | Security gate | Correctness gate |
|---|---|---|---|
| replicalpha | Own code MIT (pass). Extraction path requires PyMuPDF, AGPL-3.0 (fail). | Fail: generated factor code executed in the host process; pickle fallback for artifacts. | Not evaluated: cross-sectional IC backtest without costs does not match the MVP execution model. |
| QuantEvo-Skill | Fail: no license. | Not assessed for reuse. | Not assessed for reuse. |
| research-to-backtest | Pass (MIT). | No executable component to assess beyond a script that calls external poppler tools. | Not applicable: the backtest stage is not implemented. |
| AlphaSpec | Pass (Apache-2.0). | Offline validation passes; remote submission tools are excluded. | S0-B: exported subset accepted by its validator; mapping is lossy and one-way. |
| paper2alpha | Own code MIT (pass). PyMuPDF path fails. | Static analysis only parses source; extraction sends text to OpenAI. | Not evaluated: schema mismatch. |
| VectorBT | Fail for runtime and distribution (Commons Clause). | Large dependency surface. | S0-D: fill and cost arithmetic matches the MVP model; defaults accept inputs QuantCompile rejects. |

## Subsystem evaluation

### Paper ingestion (spike S0-A)

| Option | License | Observation | Status |
|---|---|---|---|
| PyMuPDF (used by paper2alpha and replicalpha) | AGPL-3.0 or Artifex commercial | Mature, fast, good layout support | Rejected under ADR-0001 |
| poppler `pdftotext` (used by research-to-backtest) | GPL (external binary) | Would add a non-Python system prerequisite | Not used |
| pypdf | BSD-3-Clause | Pure Python; passed every S0-A check | **Adopted** for Phase 1 ([ADR-0002](../adr/0002-pdf-text-extraction.md)) |
| pdfplumber (pdfminer.six, pypdfium2) | MIT (MIT; BSD-3-Clause and Apache-2.0) | Passed every S0-A check; character positions and tables; larger native dependency set | Deferred |

QuantCompile owns page-level evidence, content hashes, upload limits and blocked states for
scanned PDFs regardless of the parser chosen.

### Strategy specification and compilation (spike S0-B)

No P0 project provides a contract with what PLAN.md §4.3 requires (paper evidence locators,
assumption origin and approval, unknown or missing inputs, research mode, warm-up and a cost model):

- AlphaSpec (Apache-2.0): well-structured declarative rule tree, offline validator and conformance
  cases, but no paper-evidence or assumption model and runtime-defined costs.
- research-to-backtest (MIT): a YAML template filled in by prompts; useful field ideas.
- paper2alpha `ResearchCard` (MIT): information-coefficient factors only, no evidence fields.
- QuantEvo-Skill strategy JSON: unlicensed and limited to an SMA crossover.

Decision ([ADR-0003](../adr/0003-strategy-specification-contract.md)): a QuantCompile-owned,
versioned JSON Schema with two-layer validation and hash-bound approval. S0-B showed a lossy,
one-way AlphaSpec 0.4 export of the supported subset that AlphaSpec's own validator accepts.

### Agent connection (spike S0-C)

No P0 project offers a reusable, licensed integration with a provider-approved authentication path:
replicalpha and paper2alpha call model APIs with keys; QuantEvo-Skill and research-to-backtest are
host-agent skills; AlphaSpec's MCP server is bound to a hosted runtime. S0-C verified the official
protocol and documentation for each path; see [ADR-0007](../adr/0007-ai-integration.md) for the
per-path verification status (Codex verified end to end on Windows; Claude verification deferred by the maintainer).

### Backtest engine (spike S0-D)

VectorBT fails the license gate for runtime use. replicalpha's backtest does not model costs or a
single-asset position, and QuantEvo-Skill is unlicensed. Decision
([ADR-0004](../adr/0004-backtest-engine.md)): an independent deterministic simulator for the
supported subset, held to 14 hand-calculated golden cases. S0-D ran VectorBT in an isolated
container as an oracle: fills, costs, equity and the statistics formulas agree; conflict, warm-up,
gap, last-bar and undefined-value handling diverge and are documented. Bar inputs follow
[ADR-0005](../adr/0005-bar-data-contract.md).

### Validation (Phase 4)

Reference ideas, all reimplemented independently: replicalpha's named red-team checks, qtype's
static leakage rules (supplementary only), QuantEvo-Skill's registry of all trials including
rejected ones, and AlphaSpec's `searchTrials` for multiple-testing awareness.

### User experience

replicalpha's frontend loads React and Babel from a CDN at runtime and is reference only. The
QuantCompile UI follows PLAN.md §8.

## Spike status

| Spike | Scope | Status |
|---|---|---|
| S0-A | Paper extraction on a redistributable fixture PDF | Complete: [report](../spikes/S0-A-paper-extraction.md) |
| S0-B | Strategy specification schema and AlphaSpec interop | Complete: [report](../spikes/S0-B-strategy-specification.md) |
| S0-C | Host-agent workflow: MCP, Codex, Claude | Complete; Claude verification deferred by the maintainer: [report](../spikes/S0-C-agent-integration.md) |
| S0-D | Engine semantics against golden fixtures | Complete: [report](../spikes/S0-D-engine-semantics.md) |
| S0-E | Isolated worker | Complete: [report](../spikes/S0-E-worker-isolation.md) |
| S0-F | Integration decisions, ADRs and license inventory | Complete: register, this report, inventory, ADR-0001 to ADR-0008 |
