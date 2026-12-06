# quantcompile-contracts

Versioned contracts shared by QuantCompile components.

| Contract | Schema | Reference validator | Decision |
|---|---|---|---|
| Strategy specification, schema version 1 | `src/quantcompile_contracts/schemas/strategy-specification.v1.schema.json` | `quantcompile_contracts.specification` | [ADR-0003](../../docs/adr/0003-strategy-specification-contract.md) |

The specification schema and validator were promoted from spike S0-B without semantic changes; the
spike keeps its own copy as recorded evidence. Every schema change needs a new schema version and
migration notes for persisted specifications.
