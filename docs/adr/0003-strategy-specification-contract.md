# ADR-0003: QuantCompile-owned strategy specification contract

- Status: accepted
- Date: 2026-12-06
- Deciders: Devin (AI coding agent) under the maintainer's standing delivery authorization (AGENTS.md), on the evidence from spike S0-B
- Related: PLAN.md §4.2 to §4.4, [S0-B report](../spikes/S0-B-strategy-specification.md), [register: AlphaSpec](../upstream/REFERENCE_REGISTER.md#alphaspec)

## Context

The specification is the contract between paper analysis and strategy implementation. It must
link every material rule to paper evidence or an explicit, reviewed assumption, keep unknown values
unknown, express only the MVP execution model, and become immutable once approved. Among the P0
upstream projects, AlphaSpec (Apache-2.0) is the closest candidate, but it has no fields for paper
evidence, assumption review, missing inputs, research mode, warm-up or costs, and its semantics are
anchored to a hosted runtime.

## Decision

- QuantCompile defines its own versioned JSON Schema (draft 2020-12). Schema version 1 is the
  S0-B draft: parameters with `origin` and evidence, evidence locators with PDF page and printed
  label, features with non-negative bar offsets, descriptive rules with an optional machine-readable
  condition, a fixed MVP execution model, costs and sizing as parameters, and explicit assumptions,
  missing inputs and unsupported requirements.
- Validation has two layers: JSON Schema for structure, then semantic checks for references,
  warm-up, ranges and approval gates. Documents are parsed strictly (no duplicate keys, no `NaN`).
- A specification can be approved only when no parameter is unknown, every referenced or blocking
  assumption is approved, every blocking missing input is resolved and nothing is unsupported.
  Approval records the approver, a UTC timestamp and the SHA-256 of the canonical document without
  its `approval` block; any later edit invalidates the approval.
- The draft schema stays in the spike package until QC-003 promotes it to `packages/contracts/`.
- AlphaSpec stays `defer`: a one-way export adapter for the supported subset may be added after
  the MVP. It is never the internal contract.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| AlphaSpec artifact as the internal contract | Lacks evidence, assumption and cost fields; crossover boundary semantics are runtime-defined; eight releases in eleven days |
| paper2alpha `ResearchCard` | Information-coefficient factors only; no evidence locators |
| research-to-backtest YAML template | Prompt-filled template without a validator |
| Free-form JSON without a schema | No enforceable guarantees |

## Consequences

- Strategies stay implemented as reviewed code against the engine-owned interface (PLAN.md §4.4);
  the optional `condition` lets simple rules be checked or exported without parsing prose.
- Canonical hashing currently follows Python's `json` with sorted keys. Before any other language
  computes specification hashes, pin the number formatting (for example RFC 8785).
- Every schema change requires a new schema version and migration notes once specifications are
  persisted.
