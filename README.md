# QuantCompile

> Compile quant research into testable trading strategies.

QuantCompile is a planned local-first, agent-agnostic quantitative research workspace. Its goal
is to turn trading research papers into evidence-linked strategy specifications, reviewed strategy
code, independently executed deterministic backtests and transparent validation reports.

## Status

**Pre-development: Phase 0 (upstream evaluation, architecture and feasibility spikes).**
There is no usable application yet. The repository currently contains development tooling, CI
and deterministic synthetic fixtures. Product scope, milestones and acceptance gates are defined
in [PLAN.md](PLAN.md); contributor and coding-agent workflow is defined in [AGENTS.md](AGENTS.md).

QuantCompile is research software. It is not investment advice, it does not guarantee that any
strategy is profitable, and the MVP will not place real orders.

## Principles

- **Local-first:** papers, datasets, code and results stay on the user's machine by default.
- **Bring your own AI:** Codex and Claude are optional adapters connected through
  provider-supported authentication; manual mode always works without an AI provider.
- **Evidence-first:** every material strategy rule must cite the paper or an explicit,
  user-approved assumption.
- **Independent computation:** performance numbers come from the deterministic engine, never
  from AI-generated text.
- **Fail honestly:** unsupported methods, missing data and inconclusive validation are reported
  as such.

## Repository layout

| Path | Contents |
|---|---|
| `PLAN.md` | Product and engineering plan |
| `AGENTS.md` | Engineering, Git and pull-request workflow for contributors and coding agents |
| `services/api/` | Local application service (`quantcompile` package): settings, SQLite persistence and migrations, artifact store, job queue |
| `packages/contracts/` | Versioned contracts (strategy specification schema and validator) |
| `docs/adr/` | Architecture decision records |
| `docs/upstream/` | Upstream reference register, technical evaluation and license inventory |
| `fixtures/` | Deterministic synthetic fixtures (OHLCV data, a sample paper PDF and specification) and the `qc-fixtures` generator |
| `spikes/` | Phase 0 feasibility spike code and tests (evaluation code, not product code) |
| `docs/spikes/` | Spike reports with exact commands and observed results |
| `.github/workflows/` | Continuous integration |

## Development setup

Prerequisites:

- Git
- [uv](https://docs.astral.sh/uv/) `>=0.13.10,<0.14` (on Windows: `winget install --id astral-sh.uv -e`)

uv provisions the pinned Python version (`.python-version`, currently 3.13) automatically.

```sh
uv sync --locked
```

Dependency resolution only considers packages published before the `exclude-newer` date in
`pyproject.toml`. This is a deliberate supply-chain cooldown; move it forward intentionally and
review the resulting `uv.lock` diff.

## Checks

The same commands run in CI on Windows and Ubuntu:

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## License

QuantCompile is released under the [MIT License](LICENSE). Third-party components are
evaluated before adoption ([license inventory](docs/upstream/LICENSE_INVENTORY.md)); bundled
components and their notices are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
