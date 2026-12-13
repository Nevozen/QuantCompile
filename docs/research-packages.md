# Exporting and replaying research

## Before sharing

Open a successful attempt in **Backtests**, inspect its inputs and select **Export
research package**. The download describes one attempt; compare the attempt register
before drawing conclusions. A cancellation or failed attempt has no published result
and cannot be exported as a success.

For a long history, use **Review for another run** to choose a window of at most
100,000 observed bars, including warm-up. This creates a separately reviewed attempt,
not a slice of an existing portfolio: starting capital, indicators and positions reset.
Prior exposure to the same dates still counts. Larger attempts remain inspectable locally.

The default ZIP omits the dataset and original paper. **It is not anonymous.** Source,
specification, page references and short quotes, assumptions, comparison notes, hashes,
license and source metadata, IDs, timestamps, portfolios and trades are included.
Derived quantities can reveal prices. Check all contents and licenses before sharing.
The application refuses some recognizable credential patterns but cannot identify
all confidential text. Never paste secrets into research fields.

Only include bars when authorized. Both the inclusion switch and the redistribution
confirmation are required. The supported declarations are `public domain`, `CC0`,
`CC0-1.0`, or `MIT` for the exact bundled fixture. This checks a declaration, not the
legal validity of your rights. The optional file includes the entire normalized series
(UTC bar opens, OHLCV), not just the trading window. No unrelated original columns.
This opt-in applies only to CSV sources. Parquet histories are always external to the
ZIP, including when the source license permits redistribution.

## Verify

Use a trusted QuantCompile installation and the original file, not scripts from a ZIP.
Replace `research.zip` with the path from the download. Run from the repository root:

```sh
uv run quantcompile verify research.zip
uv run quantcompile verify research.zip --replay
uv run quantcompile verify research.zip --replay --csv fixtures/datasets/synthetic/syn-usd-1d.csv
uv run quantcompile verify research.zip --replay --parquet original.parquet
```

The first command checks the index, members, hashes and input bindings without replay.
The second recomputes the built-in strategy when normalized data is included. Use the
third with the original CSV if the data is omitted, or the fourth for a Parquet source.
The v1 key `csv_sha256` holds the original file hash for either format. A Parquet replay
checks that hash, re-normalizes in the bounded verifier and checks the coverage and
normalized hashes before decoding just the reviewed window. Files with different line endings
can have different hashes. Check `dataset-manifest.json` for the exact source, mapping
and hashes. The tool does not download replacements. Optionally add `--sha256 HEX`
with the ZIP digest obtained **separately** from the exporter. An unsigned checksum
is not proof of authorship. A nonzero exit means verification or replay did not succeed.

For custom code, review the source and specification against the actual paper, reimport
the data and follow the application's approval and isolated worker workflow. The CLI
will not run that code, even if the package says it was previously approved.

## Layout and interpretation

- `manifest.json`: run bindings, canonical result digest and per-member checksums, not
  local storage indexes. The ZIP may differ for a new attempt because its review ID,
  run ID and timestamps differ.
- `report.md`: inputs and caveats, full performance, separate test scenarios and paper
  comparison. `README.md` and `LICENSE.txt` cover use and the QuantCompile example.
- `specification.json`, `strategy.py`, `run-config.json`: reviewed specification with
  reviewer withheld, source as text and exact run ticket including any frozen protocol.
- `environment.lock`: engine, runtime, worker image where applicable and recorded package
  versions. This is a version record, not an installer. Use the corresponding repository
  revision and `uv.lock` for installation.
- `metrics.json`, `equity.parquet`, `trades.csv`, `fills.csv`: the unsplit full reference,
  including the benchmark. Exact decimals are strings. `validation.json` holds per-scenario
  metrics, result hashes, diagnostics and comparisons, or `not_run`.
- `dataset-manifest.json`: original declaration and coverage without preview prices.
  `dataset.csv` appears only when explicitly requested and permitted.

See [chronological methodology](methodology/chronological-v1.md) for interpretation.
The fixed package limit is 160 MiB. Verification has a 180-second timeout and uses
temporary storage. Replay requires matching computational semantics and serialization:
do not round decimal inputs or assume different Arrow versions produce the same bytes.

## Clean runtime check

On Windows, 2026-12-13, Chromium downloaded a 307,679-byte ZIP for the synthetic
2020/2021 experiment with data included. A fresh, non-editable runtime-only environment
created using `uv sync --locked --no-dev --no-editable --package quantcompile-api`
with a separate `UV_PROJECT_ENVIRONMENT` replayed it using isolated Python (`-I -m
quantcompile.cli verify ... --replay`). No original workspace, Docker or model was
needed. The full result, development, holdout, both cost alternatives and numerical
extracts matched. This verifies the fixture path, not arbitrary research code.

The same Windows ZIP also replayed in a non-root Linux container with the locked Linux
wheels, networking disabled and the verifier's process limit unchanged. The normalized
bars and the original CSV paths both reproduced all 731 bars and the same Parquet
digest. PyArrow's CSV reader and Python file adapter can start an I/O thread even
with decoding threads disabled. Import and replay use in-memory operations for plain
six-column UTC rows, the standard CSV parser for other layouts and native Arrow
handles for Parquet. Both workers parse with `RLIMIT_NPROC` set to zero on Linux.
