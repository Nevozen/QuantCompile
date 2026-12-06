# ADR-0001: MIT outbound license and dependency license policy

- Status: accepted
- Date: 2026-12-06
- Deciders: Nevozen (maintainer)
- Related: PLAN.md sections 1.4, 6.1, 14 and 17.3

## Context

PLAN.md left the repository license open until a licensing review. The public repository had
no license, which reserves all rights by default and gives Phase 0 no outbound license against
which to judge upstream components. The maintainer selected MIT on 2026-12-06 when asked which
outbound license QuantCompile should target.

## Decision

QuantCompile's own source code is licensed under the MIT License (`LICENSE`).

Third-party code is judged against MIT outbound distribution, including future desktop bundles:

| Upstream terms | Policy |
|---|---|
| MIT, BSD-2-Clause, BSD-3-Clause, ISC, Apache-2.0, PSF-2.0, Zlib, 0BSD, CC0-1.0 | Eligible after review. Preserve copyright, license and NOTICE texts; list in `THIRD_PARTY_NOTICES.md` when distributed. |
| LGPL, MPL-2.0 | Case-by-case only as an unmodified, separately replaceable dependency. Never copied into this source tree. |
| GPL, AGPL | Reference only: not a dependency, not bundled, not copied. |
| Source-available or use-restricted terms (for example Commons Clause, BSL, SSPL, non-commercial clauses) | Reference only: not bundled or distributed with QuantCompile. |
| No license, or unclear license | Reference only; independently implement general ideas without copying code, prompts, templates, assets or tests. |
| Proprietary provider SDKs, CLIs and services | Only through adapters to components the user installs or licenses separately, under the provider's terms. Never vendored. |

Development-only tools that are not distributed (linters, test runners) must still have
known licenses and are recorded in the license inventory.

Papers, datasets and generated research artifacts are licensed separately from code. Only
synthetic or explicitly redistributable material may be committed as fixtures.

## Alternatives considered

| Option | Reason it was not chosen |
|---|---|
| Apache-2.0 | Also suitable, but the maintainer chose MIT. |
| AGPL-3.0 | Would permit GPL/AGPL reuse but constrains commercial and desktop distribution; not chosen. |
| Defer the decision | Blocks consistent compatibility verdicts for Phase 0 upstream reviews. |

## Consequences

- Upstream adoption verdicts in `docs/upstream/` use this policy as a hard gate.
- Components under copyleft or use-restricted terms cannot be shipped, even when they are
  technically the best fit; a permissive alternative or an independent implementation is needed.
- Apache-2.0 dependencies require NOTICE handling in distributed artifacts.
- Revisit only through a new ADR if the maintainer changes the outbound license.
