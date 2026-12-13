# QuantCompile

> Compile quant research into testable trading strategies.

QuantCompile is a local-first, agent-agnostic quantitative research workspace. Its goal
is to turn trading research papers into evidence-linked strategy specifications, reviewed strategy
code, independently executed deterministic backtests and transparent validation reports.

## Status

**Local web MVP (v0.1.0 candidate).** Run from source; no release tag or installer is implied.
Start with the [installation guide and offline demo](docs/release.md). See
[privacy and security](docs/privacy.md) before using non-public research.
See [PLAN.md](PLAN.md) for milestones and acceptance gates and [AGENTS.md](AGENTS.md) for the
contributor and coding-agent workflow.

What works today, locally and without any AI provider:

- Research projects: create, rename, archive, delete; an offline example project.
- Paper library: import text-based PDFs (hashed, duplicates detected), page text extracted in a
  memory- and time-limited worker process, page viewer with PDF page index, printed page labels and
  the original PDF; scanned papers are flagged because OCR is not supported.
- Manual paper analysis and versioned strategy specifications, validated against their schemas
  and against the paper's text, with immutable revisions and approval bound to a content hash.
- Local CSV and Parquet imports: map OHLCV columns, inspect coverage, gaps and provenance,
  and keep both the original and an immutable, normalized Parquet version.
- Review Python signal code and its diff against an approved specification. The unchanged
  SMA example works offline; other code requires local Linux containers.
- [Trusted spot engine](docs/methodology/spot-v1.md) with next-open fills, fees, slippage,
  marked equity, a buy-and-hold comparison and reasoned undefined statistics.
- Persistent backtests with reviewed inputs, progress, cancellation, equity and drawdown
  plots, fill and trade logs, warnings and run manifests. The built-in SMA can process a
  [multi-million-bar history](docs/performance.md) without loading it into the browser.
- Reviewed holdouts, signal diagnostics, fee and slippage scenarios, and an attempt register
  that includes rejections, failures, cancellations and comparisons with the paper.
- [Portable ZIP packages](docs/research-packages.md) with checksums, source and exact results.
  Market data is omitted unless explicitly authorized.
- A local example adapter, proposal inbox and replayable task history. It does not use a model.
- [External stdio MCP clients](docs/external-agents.md), with explicit resource selection,
  time-limited grants, disconnect, validation and optional review-only submissions.

Not available yet: embedded provider authentication or verified Claude access.
QuantCompile is research software. It is not investment advice, it
does not guarantee that any strategy is profitable, and the MVP will not place real orders.

## Principles

- **Local-first:** papers, datasets, code and results stay on the user's machine by default.
- **Bring your own AI:** use the external client for supported authentication;
  manual mode works without an AI provider.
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
| `apps/web/` | Local research UI (React, TypeScript, Vite) |
| `packages/contracts/` | Versioned contracts: strategy specification schema and validator, OpenAPI document of the local API |
| `docs/adr/` | Architecture decision records |
| `docs/upstream/` | Upstream reference register, technical evaluation and license inventory |
| `fixtures/` | Deterministic synthetic fixtures (OHLCV data, a sample paper PDF and specification) and the `qc-fixtures` generator |
| `tests/` | Installed-runtime provenance and offline browser acceptance checks |
| `spikes/` | Phase 0 feasibility spike code and tests (evaluation code, not product code) |
| `docs/spikes/` | Spike reports with exact commands and observed results |
| `.github/workflows/` | Continuous integration |

## Development setup

Prerequisites:

- Git
- [uv](https://docs.astral.sh/uv/) `>=0.13.10,<0.14` (on Windows: `winget install --id astral-sh.uv -e`)
- [Node.js](https://nodejs.org/) 24 (`.node-version`) and [pnpm](https://pnpm.io/) 11.18.0
  (`packageManager` in `package.json`; for example `corepack enable`)

uv provisions the pinned Python version (`.python-version`, currently 3.13) automatically.

```sh
uv sync --locked
pnpm install --frozen-lockfile
```

## Running QuantCompile locally

```sh
pnpm build                 # build the web UI into apps/web/dist
uv run quantcompile serve  # start the local application and open the start-up link
```

The server uses loopback only (`127.0.0.1:8765` by default). It opens a private, single-launch
link in your browser. Use `--no-browser` to print that link instead. Never share the link or
redirect the terminal output to a shared log. If the port is busy, use `--port 0` to choose a
free port. Stop with Ctrl+C. Only one process may open the same workspace.

Data is stored in the per-user data directory (`%LOCALAPPDATA%\QuantCompile` on Windows); use
`--data-dir` or `QUANTCOMPILE_DATA_DIR` to choose another local directory. Before upgrading,
stop the application and back up the entire directory. See [startup and recovery](docs/recovery.md).

For UI development with hot reload, run the API with the Vite origin allowed and open the link it
prints:

```sh
uv run quantcompile serve --dev-ui-origin http://localhost:5173 --no-browser
pnpm dev
```

After changing API routes or schemas, regenerate the contract and the UI types:

```sh
uv run quantcompile openapi --output packages/contracts/openapi/api-v1.json
pnpm generate:api
```

Dependency resolution only considers packages published before the `exclude-newer` date in
`pyproject.toml`, and pnpm only resolves versions published at least seven days earlier
(`minimumReleaseAge` in `pnpm-workspace.yaml`). These are deliberate supply-chain cooldowns; move
them intentionally and review the resulting lockfile diffs.

## Trying a dataset

In a project, open **Datasets → Import CSV**. Choose
[`syn-usd-1d.csv`](fixtures/datasets/synthetic/syn-usd-1d.csv), enter `SYN/USD` as the symbol,
`synthetic` as the venue, `QuantCompile fixture` as the source and `MIT` as the license.
Keep `1d`, `UTC`, bar open and the default headers. The preview should show 731 bars from
2020-01-01 through 2021-12-31, with no gaps. New example projects already include these bars.

For CSV, use a comma-separated UTF-8 file up to 10 MiB and 100,000 bars. Map six
distinct headers and declare the IANA time zone. Use ISO 8601 dates or timestamps and plain
decimals (up to 20 whole and 18 fractional digits). A bar close means the **exclusive** end,
not the last millisecond of the bar. Fixed intervals run continuously, so market closures also
appear as gaps. Duplicates and invalid bars reject the entire import. Each successful import
adds a version; identical files share storage. See [ADR-0012](docs/adr/0012-normalized-parquet.md).

For longer histories choose **Datasets → Import Parquet** (128 MiB, up to 3,000,000 bars).
Map `time` or your actual timestamp column and the five numeric OHLCV columns. Use
ascending UTC timestamps; a timestamp with no zone is interpreted as UTC. Other columns
such as `trades` are ignored, not substituted for volume. For a `SYMBOL_market_1m_...`
filename check the proposed symbol and interval, then supply the actual venue, source
and license. Use the reported dates, not the filename, to select existing bar opens.
No gaps are filled. See [Parquet input and precision](docs/adr/0021-parquet-import.md).

To try the example SMA on your own spot data:

1. Open the example project and import the dataset **in that project**. In
   **Specifications**, open the unedited example revision, choose **Adapt to a dataset**,
   select the dataset and asset class, then **Apply to draft**. Check the assumptions,
   costs and time unit before saving. This keeps the example paper and its citations;
   it does not implement a strategy from a different PDF.
2. Review the new revision and strategy as described below. In **Configure backtest**,
   select the matching dataset. Leave dates empty to run the unchanged built-in SMA over
   the entire import, or use the UTC shortcuts for long one-minute histories.
3. For **holdouts, custom code or ZIP export**, choose at most **100,000 observed bars**,
   including warm-up. Reserve a holdout **before** running the full history if you want
   an unexposed test. A later overlapping validation is exploratory.

To study your own paper, use **Papers** to import the text PDF, check page excerpts
in **Analysis** and create a specification linked to that paper. Uploading a dataset
does not alter approved work or assert that the paper and market are comparable.

## Reviewing a strategy

Open the example project and its specification. Review the two cost assumptions; if you accept
them, check each, save a new revision and approve that revision with your name. Follow **Review
strategy code**, load the SMA example, compare it to the paper and save version 1. Approve or
reject the exact version. Saving and reviewing never run Python. Edits always create new drafts.

For custom Python, start a local Linux Docker engine and follow **Settings → Strategy isolation**
to pull the pinned Python image. No user-provided source runs on the host. The worker receives
only the selected bars and parameters; it cannot supply performance figures. See the
[signal contract and limitations](docs/adr/0013-strategy-versions.md).

## Running the offline example

To follow the paper's split, **start here before running a full backtest**: after approving
the built-in strategy, choose **Experiments → New holdout**. Use the example dataset and
10,000 cash. Enter a hypothesis and `2021-01-01 00:00` UTC as the holdout start. Leave paper
comparison off: the sample reports no results. Review the dates, assumptions, costs and
exposure before approving. The [validation walkthrough](docs/methodology/chronological-v1.md)
includes expected results, limitations and how to inspect all four portfolios. Later runs
over the same test dates are exploratory.

After approving the unchanged built-in strategy, click **Configure backtest**. Choose the
bundled SYN/USD 1d dataset, keep 10,000 starting cash and leave dates, fee, slippage and
fraction blank to use the complete series and approved 10/5 bps costs and full sizing. Review
the exact inputs and approve the run. No model or Docker connection is needed for this example.

Open **Backtests** to cancel active attempts or revisit any completed run. With the default
synthetic inputs expect 731 bars, 9 fills, 4 closed trades and an open position marked at the
final close. Ending equity rounds to 14,993.94. The comparable buy-and-hold ends higher.
These are independent calculations on fictitious data, **not** reported paper findings.
Use the chart sliders to inspect bars. For indexed runs, enter a zero-based **Bar index**
to inspect an exact pair of points; the charts themselves retain bucket extremes.
Excess return is in percentage points (pp).

![Built-in synthetic example compared with buy and hold](docs/methodology/spot-v1-example.png)

Only continuous synthetic or crypto spot series matching the specification are executable.
Each attempt requires fresh approval. A gap never gets a substitute price. Statistics use the
[documented conventions](docs/methodology/spot-v1.md). Multi-year minute histories can
take minutes to compute. The initial result view is bounded independently of the number
of bars. See [review and recovery](docs/adr/0014-reviewed-backtests.md) and
[indexed results](docs/adr/0022-indexed-results.md).

## Export and replay

In a completed **Backtests** attempt, expand **Export research package**. For the example,
select **Include all normalized OHLCV bars**, confirm redistribution rights, then download.
Do not send proprietary inputs or outputs to third parties without permission.

```sh
uv run quantcompile verify research.zip --replay
```

Use the actual ZIP path. If bars were omitted, add `--csv fixtures/datasets/synthetic/syn-usd-1d.csv`
for the bundled example. For a Parquet source, use `--parquet PATH` with the original
file instead. For custom code, omit `--replay`: verification never executes code
from the archive. [Details and limits](docs/research-packages.md).

## Reviewing a proposal

Open **Agent review** in an example project, choose **Analyze sample paper** and start the
offline task. Check the proposed text against the source, enter a reviewer name and stage
or dismiss it. **Review saved draft** opens the regular editor. Staging is not approval.
Try **Draft sample specification**, resolve the missing costs in the new draft, then approve
its revision. **Propose SMA code** now offers the reviewed example for that revision. Review
the new code separately before configuring any run. For other projects the demo can diagnose
recorded attempts and explain the benchmark comparison, not interpret arbitrary papers.
This workflow exercises the [local bridge](docs/adr/0015-agent-proposals.md) without keys.

![Offline proposal and independent review](docs/methodology/agent-inbox.png)

## Checks

The same commands run in CI on Windows and Ubuntu:

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
pnpm format:check
pnpm typecheck
pnpm test
pnpm build
```

The web jobs also install the runtime without development tools, check its notices and
exercise both research workflows in Chromium. [Reproduce the release checks](docs/release.md#installed-app-gate).

## License

QuantCompile is released under the [MIT License](LICENSE). Third-party components are
evaluated before adoption ([license inventory](docs/upstream/LICENSE_INVENTORY.md)); bundled
components and their notices are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
