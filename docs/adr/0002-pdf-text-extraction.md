# ADR-0002: pypdf for PDF text extraction

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md), on the evidence from spike S0-A
- Related: PLAN.md §4.1 and §9.1, [S0-A report](../spikes/S0-A-paper-extraction.md), [ADR-0001](0001-mit-outbound-license.md)

## Context

QuantCompile must extract page-level text from local, text-based PDFs, keep the 1-based PDF page
index and any printed page label for evidence, flag scanned documents, and reject corrupt,
encrypted or oversized files with actionable messages. The parsers used by the P0 upstream
projects are PyMuPDF (AGPL-3.0 or commercial) and the poppler command-line tools (GPL), both
excluded by ADR-0001.

## Decision

Use **pypdf** (BSD-3-Clause, pinned through `uv.lock`) as the default text extractor for the
Phase 1 import pipeline, wrapped behind a QuantCompile-owned interface that:

- takes bytes and enforces size, PDF-header and page-count limits before parsing;
- returns per-page text with the PDF index, the printed label only when the catalog defines
  `/PageLabels`, and a `no_text_layer` warning for pages without text;
- maps parser failures to stable codes (`not_a_pdf`, `too_large`, `too_many_pages`,
  `encrypted_pdf`, `corrupt_pdf`).

Parsing runs in a separate, time- and memory-limited process in Phase 1; the API process never
parses untrusted PDFs itself.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| pdfplumber (MIT, pdfminer.six) | Passed the same S0-A tests, but adds Pillow, pypdfium2 and cryptography; deferred until coordinates or tables are needed |
| PyMuPDF | AGPL-3.0 or commercial license (ADR-0001) |
| poppler `pdftotext` | GPL external binary and an extra system prerequisite |

## Consequences

- No native dependency is needed for text extraction.
- pypdf reports default labels when a PDF has no `/PageLabels`; the wrapper must check the
  catalog, as the spike does, so a missing printed label is not confused with the PDF index.
- Evidence matching must tolerate running headers and page numbers in page text.
- Revisit if real English papers (two-column layouts, ligatures, math fonts) show extraction gaps,
  with pdfplumber as the first alternative.
