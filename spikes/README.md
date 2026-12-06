# QuantCompile Phase 0 spikes

Bounded feasibility experiments on synthetic data (PLAN.md §17.4). This package is evaluation
code, not product code: it exists to produce reproducible evidence for the decisions recorded in
`docs/adr/` and `docs/upstream/`. Product code that follows from a decision is written in its
proper location in a later phase, with its own tests.

| Spike | Module | Tests | Report |
|---|---|---|---|
| S0-A paper extraction | `quantcompile_spikes.paper_extraction` | `tests/test_paper_extraction.py` | [S0-A](../docs/spikes/S0-A-paper-extraction.md) |
| S0-B strategy specification | `quantcompile_spikes.strategy_spec` | `tests/test_strategy_spec.py`, `tests/test_alphaspec_export.py` | [S0-B](../docs/spikes/S0-B-strategy-specification.md) |
| S0-C agent integration | `quantcompile_spikes.mcp_server`, `agent-smoke/`, `agent-bridge-probe/` | `tests/test_mcp_server.py`, `tests/test_node_sidecar.py` | [S0-C](../docs/spikes/S0-C-agent-integration.md) |
| S0-E worker isolation | `quantcompile_spikes.isolation`, `isolation-probes/` | `tests/test_isolation.py` | [S0-E](../docs/spikes/S0-E-worker-isolation.md) |
| S0-D engine semantics | `quantcompile_spikes.engine`, `engine-oracle/` | `tests/test_engine_golden.py`, `tests/test_engine_properties.py`, `tests/test_engine_vs_vectorbt.py` | [S0-D](../docs/spikes/S0-D-engine-semantics.md) |

Run all spike tests from the repository root:

```sh
uv run pytest spikes/tests
```

Rules for spikes:

- Synthetic or redistributable inputs only, no credentials and no network access in tests.
- Upstream code is never copied here; packaged dependencies are pinned through `uv.lock` and
  listed in `docs/upstream/LICENSE_INVENTORY.md`.
- Every claim in a spike report must be reproducible with the commands it lists.
