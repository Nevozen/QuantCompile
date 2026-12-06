# Third-party license inventory

**Inventory date:** 2026-12-06. Licenses come from each package's published metadata (PyPI license
expression or classifiers) or the repository's license file at the pinned revision. "Distributed"
means shipped inside a QuantCompile release artifact; nothing is distributed yet.

Policy: [ADR-0001](../adr/0001-mit-outbound-license.md). Upstream review records:
[REFERENCE_REGISTER.md](REFERENCE_REGISTER.md).

## Outbound license

| Component | License |
|---|---|
| QuantCompile source in this repository | MIT ([LICENSE](../../LICENSE)) |
| Synthetic fixtures in `fixtures/` | MIT (repository license); generated, not derived from third-party data |

## Bundled or adapted third-party code

None. [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md) lists notices once anything is bundled.

## Development dependencies (locked in `uv.lock`, not distributed)

| Package | Version | License | Pulled in by |
|---|---|---|---|
| ruff | 0.17.6 | MIT | dev group |
| mypy | 2.4.1 | MIT | dev group |
| pytest | 9.2.0 | MIT | dev group |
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

`pathspec` (MPL-2.0) is acceptable as an unmodified development tool dependency; it is never
distributed or copied.

## CI actions (pinned by commit SHA, not distributed)

| Action | Version | License |
|---|---|---|
| actions/checkout | v7.0.1 (`3d3c42e`) | MIT |
| astral-sh/setup-uv | v10.4.0 (`1db35dd`) | MIT |

## Developer tools (installed outside the repository)

| Tool | Version | License |
|---|---|---|
| uv | 0.13.10 | MIT OR Apache-2.0 |
| GitHub CLI | 2.106.0 | MIT |

## Candidates under Phase 0 evaluation (not adopted)

| Package | Version reviewed | License | Evaluated in |
|---|---|---|---|
| pypdf | 7.2.0 | BSD-3-Clause | S0-A |
| pdfplumber | 0.11.11 | MIT (PyPI classifier) | S0-A |
| pdfminer.six | 20260107 | MIT | S0-A (pdfplumber dependency) |
| pypdfium2 | 5.15.2 | BSD-3-Clause, Apache-2.0 and bundled PDFium dependency licenses | S0-A (pdfplumber dependency) |
| jsonschema | 4.26.0 | MIT | S0-B |
| alphaspec | 0.4.3 | Apache-2.0 | S0-B (interop only) |
| mcp (Python SDK) | 2.3.0 | MIT | S0-C |
| vectorbt | 1.2.2 | Apache-2.0 WITH Commons-Clause-1.0 | S0-D, isolated development-only oracle |

## Rejected or reference-only

| Component | License | Disposition |
|---|---|---|
| PyMuPDF | AGPL-3.0 or Artifex commercial (PyPI metadata, 1.27.2) | Rejected for QuantCompile (ADR-0001) |
| vectorbt and vectorbt-rust | Apache-2.0 WITH Commons-Clause-1.0; `docs/` AGPL-3.0 | Rejected as runtime or bundled dependency |
| poppler command-line tools (used by research-to-backtest) | GPL (`COPYING` is GPL-2.0) | Not used |
| replicalpha, paper2alpha, research-to-backtest | MIT | Reference only (see register) |
| QuantEvo-Skill | No license | Reference only; nothing may be copied |
| AlphaSpec repository | Apache-2.0 | Deferred interop adapter (see register) |
