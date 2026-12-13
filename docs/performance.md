# Local workload measurements

The comparison uses the same 100,000 one-minute bars on both builds. The old
application (`1ca347a`) rejected the full Parquet upload with HTTP 413, so there
is **no full-history baseline**. A repeated, verified window read exceeded 100x
and the initial result body fell by more than 99.9%. Those numbers do not apply
to the whole application. In particular, an approved backtest still computes
two portfolios and hashes the complete, exact result.

## Comparable workload

Windows 11 x64, Intel Core i5-12450H, 15.7 GiB usable RAM, Python 3.13.18,
locked dependencies, local storage and one API job worker.
The input was a 7,062,526-byte CSV from the first 100,000 rows of a private spot
history. Both versions produced 8,806,143 normalized bytes. The example uses the
installed 20/50 SMA, 50 warm-up bars, 10,000 starting cash, full allocation, 10 bps
fees and 5 bps slippage. It is an adaptation, not a replication of the supplied paper.

Medians of three alternating baseline/candidate pairs, each in a new process
and disposable workspace. Each repeat-read and holdout-preview measurement is
the mean of five operations in that process. "First" means no decoded window
in the application, not a flushed OS file cache. Ratios use the medians.

| Operation or resource | `1ca347a` | Candidate | Change |
|---|---:|---:|---:|
| Import, including converter | 2,750 ms | 1,316 ms | 2.09x faster |
| Import identical bytes again in the same project | 2,826 ms | 53.54 ms | 52.8x faster |
| Read and verify the last 120 minutes, first | 1,258 ms | 28.73 ms | 43.8x faster |
| Read and verify the same window again | 1,392 ms | 11.42 ms | 121.9x faster |
| Preview a chronological holdout | 1,439 ms | 39.08 ms | 36.8x faster |
| Submit approved backtest through completion | 5,492 ms | 3,952 ms | 1.39x faster |
| Backtest process CPU time | 5,172 ms | 3,891 ms | 24.8% less |
| Peak process working set through result open | 416.1 MiB | 170.6 MiB | 59.0% less |
| Initial result request in TestClient | 92.44 ms | 41.72 ms | 2.22x faster |
| Stored result artifacts | 54,536,145 B | 717,110 B | 98.69% less |
| Original + normalized data + result artifacts | 70,404,814 B | 16,585,779 B | 76.44% less |

Import uses the application service, not HTTP upload. Backtest time includes the
approval POST, job, artifact publication and polling at 50 ms. Opening results used
to fetch both full portfolios; the new request returns the overview and first 25
strategy fills. An exact midpoint request took a median 12.68 ms. Each API run
also reconstructed and hashed the full 54,536,145 bytes outside the timed open.
All six hashes matched. Reported CPU and peak memory are for the measuring process
including TestClient, not the converter subprocess or browser. Storage excludes
SQLite, reports, temporary files and filesystem allocation overhead.

The table uses the rerun after removing the CSV reader's background I/O thread.
The previous three pairs measured 119.8x for the repeated read and 1.35x for the
approved backtest. The browser and full Parquet measurements are independent of
this rerun: neither times the CSV conversion.

### Browser

Production web builds in headless Chromium, 1440 x 960, local server, no external
requests. Medians of five history reopens per build. The clock starts at the first
result request and stops when the DOM contains the slider, metrics heading and
first buy. It does not measure navigation, initial bundle loading or paint.

| Measure | `1ca347a` | Candidate | Change |
|---|---:|---:|---:|
| Result request to populated DOM | 493.7 ms | 34.9 ms | 14.1x faster |
| Encoded result response bodies | 54,536,035 B | 39,966 B | 99.93% less |
| Live JavaScript heap after forced GC | 55.89 MiB | 5.21 MiB | 90.7% less |

Bytes are Resource Timing `encodedBodySize`, not all network traffic. Live heap
is not peak browser RAM. Each build used the same editor flow and produced the
same result hash as its browser counterpart. The editor serializes the example's
fraction as `1` versus Python's `1.0`. This changes trailing zeros and 110 bytes
of canonical JSON between harnesses. Comparing both spellings confirmed equal
numeric portfolios, orders, warnings and metrics. Compare hashes within a harness.

## Full private workload

The installed web app extracted 45,183 characters from 26 PDF pages. Chromium
opened the longest page, rejected a deliberately changed excerpt and accepted the
original excerpt. A separate project used the example strategy on 2,463,651
one-minute bars. The two gaps contained 152 and 37 missing bars. No prices were
filled. The input hash matched; an independent batch comparison checked timestamps
and all five normalized value columns against the source.

| Measurement | Observed |
|---|---:|
| Original file / normalized Parquet | 104,016,496 B / 30,753,813 B |
| Application import / same-project reimport | 4.51-11.99 s / 0.36-0.64 s |
| Approved full backtest, wall / process CPU | 81.35-195.45 s / 81.09-194.17 s |
| Peak measuring-process working set through result open | 174.8-177.0 MiB |
| Canonical JSON, streamed and hash-checked locally | 1,348,967,602 B |
| Stored compressed pages plus index | 15,349,114 B |
| Encoded overview including first fills | 37,176 B |
| Installed browser, approve to overview | 83.74-186.53 s |

These ranges are two end-to-end observations on the same host before and after
the last short-window cache and crash-recovery changes, **not** a controlled
speedup. The final run was the slower one. Both reconstructed the same canonical
digest. On a separate 100,000-bar window spanning a gap, alternating the two
temporary-file approaches gave 8.41 versus 8.50 s (two runs each), too close to
explain the variation. Budget minutes, not seconds, for a multi-year run.

The browser checked narrow and wide layouts, inspected a midpoint and a second
ledger page, cancelled a running repeat, reopened the completed result after
restart, and exported and replayed a seven-day holdout with the original Parquet
kept outside the ZIP. This holdout was exploratory because the full history was
already exposed. The browser did not request the full result stream.

## Costs and regression checks

- [Dataset reads](adr/0021-parquet-import.md) verify the complete normalized SHA-256
  before skipping groups. One workspace can retain one immutable window of at most
  1,440 bars. Hits still hash the file; changing any byte invalidates the read.
  Profiling put roughly half the cost of a short uncached read in verification.
  Memory mapping and changing the read buffer did not materially improve it.
- [Indexed runs](adr/0022-indexed-results.md) apply to ordinary built-in SMA
  windows of at least 8,192 bars. Accounting, serialization and hashing remain
  linear. Temporary space is needed for compressed benchmark pages and, on regular
  intervals, a second pass over returns. Do not budget disk from the final index
  size alone. Exact full downloads trade CPU for smaller persistent files.
- Holdouts, custom code and research ZIPs still require at most 100,000 observed
  bars. They do not all get the indexed storage or initial payload savings. Only
  charts use approximate coordinates. Inspect exact data by zero-based bar index.
- CI uses generated data, not private files or machine-dependent timing thresholds.
  [Import tests](../services/api/tests/test_parquet.py) cover precision, chronology,
  column mapping and corruption outside a requested range. [Run tests](../services/api/tests/test_phase2_gate.py)
  cover gaps on batch boundaries, exact result bytes, a compressed overview under
  64 KiB and stored results under 5% of canonical bytes on the test series.
  [UI tests](../apps/web/src/pages/backtests.test.tsx) reject eager portfolio reads.

## Reproduce locally

Use trusted checkouts with the [locked development environment](../README.md#development-setup)
and `pnpm build` in each. Complete the [installed-app gate](release.md#installed-app-gate)
in the candidate. Keep private inputs in the ignored `test_data/` directory.
The commands below use placeholder filenames, not bundled data.

1. Prepare an ordered one-minute CSV with `time,open,high,low,close,volume`, 100,000
   rows and no gaps, including a buy signal. This comparison used UTC
   `YYYY-MM-DDTHH:MM:SSZ`, LF, and two decimal places **only after** checking that
   each value round-tripped exactly. Do not round a higher-precision series.
2. From the candidate root, run the same [API harness](../services/api/tests/benchmark.py)
   with each environment. On Windows replace `bin/python` with `Scripts/python.exe`.
   The second browser command uses the installed runtime and expects a text PDF and
   a long `SYMBOL_market_1m_...parquet` with the same six column names, enough
   crossings to page through fills, and a complete final week.

```sh
../baseline/.venv/bin/python -I services/api/tests/benchmark.py test_data/sample.csv --repeat 5
.venv/bin/python -I services/api/tests/benchmark.py test_data/sample.csv --repeat 5
uv run --locked --group e2e python tests/benchmark_web.py test_data/sample.csv --baseline ../baseline
.venv/bin/python -I services/api/tests/benchmark.py test_data/TEST_market_1m_history.parquet
uv run --locked --group e2e python tests/market.py test_data/paper.pdf test_data/TEST_market_1m_history.parquet
```

Run these sequentially. The optional [browser comparison](../tests/benchmark_web.py)
checks both run hashes; the [large-file gate](../tests/market.py) checks the
workflow and payload budget. Neither script uses an existing research workspace.
