# S0-B: Strategy specification (intermediate representation)

- **Date:** 2026-12-06
- **Environment:** Windows (local, CPython 3.13.18) and CI on `windows-latest` and `ubuntu-latest`
- **Question:** Can a versioned schema accept the supported long-only strategy and reject
  leverage, future-data references and malformed parameters? How does it map to AlphaSpec, and
  what survives a round trip?

## Artifacts

| Artifact | Path |
|---|---|
| JSON Schema (draft 2020-12, `$id` `urn:quantcompile:schema:strategy-specification:1`) | `spikes/src/quantcompile_spikes/strategy_spec/strategy-specification.v1.schema.json` |
| Validator, approval and hashing | `spikes/src/quantcompile_spikes/strategy_spec/validation.py` |
| AlphaSpec 0.4 export | `spikes/src/quantcompile_spikes/strategy_spec/alphaspec_export.py` |
| Sample specification | `fixtures/specifications/synthetic-sma-crossover.spec.json` |
| Tests | `spikes/tests/test_strategy_spec.py`, `spikes/tests/test_alphaspec_export.py` |

## Design

- Every tunable value is a **parameter** with `type`, `value`, `origin` (`paper_stated`,
  `inferred`, `user_assumption`, `unknown`) and evidence. `paper_stated` and `inferred` need
  evidence; `user_assumption` must name an assumption; `unknown` forces `value: null`.
- **Evidence** records the 1-based PDF page, the printed page label, the section, a short excerpt
  and a confidence level.
- **Features** declare inputs with `offset_bars >= 0`, so a reference to a future bar cannot be
  expressed. Rules are descriptive text with an optional machine-readable `condition`
  (`crosses_above`, `crosses_below`, `greater_than`, `less_than`).
- **Execution** is fixed to the MVP model by `const` values: completed-bar signal, next-bar-open
  fill, long-only, leverage 1, no pyramiding, simultaneous entry and exit rejected. Sizing and
  costs point to parameters, so their origin is visible.
- **Open items**: assumptions (`pending_review`, `approved`, `rejected`; blocking or not), missing
  inputs (resolved only by approved assumptions) and unsupported requirements.
- **Validation layers:** JSON Schema first; semantic checks second (references, declared fields,
  forward feature references, warm-up, ranges, duplicate ids, approval gates).
- **Approval** binds to `content_sha256`, the SHA-256 of canonical JSON (sorted keys, compact
  separators, no NaN) over every field except `approval`. Any later edit invalidates it.
- **Parsing** is strict: duplicate JSON keys and `NaN` or `Infinity` literals are rejected.

## Commands and observed results

```sh
uv run pytest spikes/tests/test_strategy_spec.py spikes/tests/test_alphaspec_export.py -v
```

Observed: 54 passed (47 and 7).

| Case | Result |
|---|---|
| Sample specification | Valid; required warm-up computed as 50 bars |
| Sample evidence vs the PDF | Every excerpt is on its cited page with the cited label (extracted with pypdf); `pdf_sha256` matches the fixture PDF |
| Paper omissions | Costs are `user_assumption` parameters whose assumptions are `pending_review`; specification status `needs_review` |
| Approval of the sample as committed | Blocked: two unapproved assumptions, one unresolved blocking missing input |
| After assumptions are approved | `approve()` records approver, UTC time and content hash; the approved document validates |
| Edit after approval | `approval_hash_mismatch` |
| `approved` status without review | Rejected with the same blockers |
| Unknown parameter | Valid draft; approval blocked (`unknown_parameter`) |
| Unsupported requirement | Approval blocked |
| Schema rejections (17 cases) | Leverage 2, shorting, same-bar fill, pyramiding, `offset_bars: -1`, unknown top-level field, field from a later version, `schema_version: 2`, two symbols, window as string, fractional window, missing origin, `paper_stated` without evidence, `unknown` with a value, user assumption without an assumption id, unknown parameter field, `approved` without signature |
| Semantic rejections (14 cases) | Unresolved evidence, parameter, feature and assumption references; forward feature reference; undeclared input field; missing `open` for next-open fills; insufficient warm-up; window below minimum; negative fee; zero position fraction; wrong unit for a cost; duplicate evidence id; condition feature missing from `uses` |
| Strict parsing | Duplicate keys, `NaN` and `Infinity` rejected |
| Hashing and round trip | Hash unchanged by formatting, key order or approval block, changed by any value; parse → canonical JSON → parse is identical and still valid |
| Adaptation variant (`crypto_spot`, `BTC/USDT`) | Valid |

## AlphaSpec interoperability

The supported subset (SMA features on the current close, crossover conditions, next-open fills,
fraction-of-cash sizing, one crypto symbol) exports to an AlphaSpec 0.4 artifact. AlphaSpec's own
validator (`alphaspec` 0.4.3: JSON Schema plus 27 lint rules) accepts the exported document with
no errors and no warnings.

- **Dropped** (no AlphaSpec field): research mode, source paper, evidence, assumptions, missing
  inputs, unsupported requirements, approval, costs, warm-up, data requirements, conflict policy,
  parameter origins and evidence.
- **Approximated:** QuantCompile defines the equality case of a crossover
  (`a(t) > b(t)` and `a(t-1) <= b(t-1)`); AlphaSpec's SPEC.md does not define the boundary for
  `CROSS_UP`/`CROSS_DOWN`. `fraction_of_cash` maps to `FIXED_PCT` of equity, which coincides only
  because positions are long-only without pyramiding.
- **Not exportable:** `synthetic_spot` (no AlphaSpec market id), rules without a condition,
  features other than an SMA of the current close, invalid specifications.
- **Round trip:** one-way. Importing an AlphaSpec artifact could not recover evidence,
  assumptions or costs, so no importer was built.

## Limits of this evidence

- Canonical JSON follows Python's `json` with sorted keys. It is not RFC 8785; float formatting
  must be pinned before another language computes the same hash.
- `approved_at` is checked by pattern only.
- The schema is a Phase 0 draft inside the spike package. Promotion to `packages/contracts/` is
  QC-003 (Phase 1). The evaluation protocol (holdout) belongs to experiments, not this document.
- AlphaSpec validation ran on the exported artifact only; no AlphaSpec runtime was used.

## Decision

QuantCompile owns its specification contract ([ADR-0003](../adr/0003-strategy-specification-contract.md)).
AlphaSpec remains `defer`: an optional, one-way export adapter can be scheduled after the MVP; it
is not part of the internal contract.
