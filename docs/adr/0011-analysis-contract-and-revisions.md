# ADR-0011: Paper analysis contract, immutable revisions and hash-bound approval

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md)
- Related: PLAN.md §3.1, §4.2, §4.3 and §7.1, [ADR-0003](0003-strategy-specification-contract.md), [ADR-0009](0009-application-persistence.md)

## Context

Phase 1 needs manual paper analysis and specification editing with typed contracts and
versioning. PLAN.md requires that findings distinguish paper-stated facts, inferences, user
assumptions and unknowns; that every material rule cites page evidence; that approved
specifications are immutable; and that approvals bind to an exact payload.

## Decision

- **Analysis contract:** `paper-analysis.v1.schema.json` in `packages/contracts`. A document has
  bibliography, a fixed set of 19 findings (objective to prerequisites), flags (missing input,
  contradiction, non-reproducible, unsupported method) and open questions. Each finding has a
  status (`paper_stated`, `inferred`, `user_assumption`, `unknown`), text and evidence locators
  (PDF page, optional printed label and section, verbatim excerpt, confidence). Stated findings
  need evidence; unknown findings may not carry any. The blank template marks everything unknown.
- **Evidence verification:** for analyses and specifications linked to an extracted paper, every
  locator must name an existing PDF page, any printed label must match that page's label, and the
  excerpt must occur in the page text after whitespace normalization. Failures are issues
  (`evidence_page_out_of_range`, `evidence_label_mismatch`, `excerpt_not_found`); a paper without
  extracted text yields `paper_not_extracted`. Specifications must also cite the linked paper's ID
  and PDF SHA-256.
- **Revisions:** every save creates a new numbered revision; rows are never edited, except that
  approval adds approval metadata. Saves carry the revision the edit started from and are refused
  with `stale_revision` if another save happened meanwhile. Drafts may be invalid; their issues are
  recorded and shown. Specification text is parsed strictly (no duplicate keys, NaN or Infinity);
  `spec_id`, `revision` and `approval` are managed by QuantCompile, so a copied approval block is
  reset to draft.
- **Approval:** approving needs the revision's content SHA-256 (`stale_approval` otherwise), no
  issues and, for specifications, none of ADR-0003's blockers. The approver's name and a UTC
  timestamp are stored on the revision and in an `approvals` audit table; a newer approval marks the
  previous approved revision `superseded`. There is no local user account: the approver name is
  what the user types.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Free-form analysis notes | Cannot express stated vs inferred vs unknown or be checked |
| Editing revisions in place | Breaks the immutability and traceability PLAN.md requires |
| Rejecting invalid drafts | A manual editor needs to keep work in progress; approval is the gate |
| Excerpt match on raw text | Line breaks and column layout would hide genuine quotations |

## Consequences

- An analysis or specification can be approved only after the paper's text was extracted.
- Excerpt matching is exact apart from whitespace; hyphenation or ligature differences in a PDF
  can require quoting the text as extracted.
- AI-drafted analyses (Phase 3) reuse this contract and stay drafts until a person approves them.
