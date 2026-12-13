# Local web MVP: installation and verification

This is a source installation, not a signed installer. The release candidate uses
synthetic data only. Installing dependencies requires network access; running the
manual workflow does not. No API keys, model, Docker or paid data are needed for it.

## Install on Windows

Use a local, writable folder. Install [Git](https://git-scm.com/downloads),
[uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.10,
[Node.js](https://nodejs.org/dist/v24.14.0/) 24.14.0 and
[pnpm](https://pnpm.io/installation) 11.18.0. For example, with Node installed,
`npm install --global pnpm@11.18.0` sets up pnpm. Reopen PowerShell if a program
isn't on PATH. Use `pnpm.cmd` if the shell does not allow the PowerShell shim.
uv provisions Python 3.13. In PowerShell, from the directory where you want the checkout:

```powershell
git clone https://github.com/Nevozen/QuantCompile.git
Set-Location QuantCompile
uv --version
node --version
pnpm --version
uv sync --locked
pnpm install --frozen-lockfile
pnpm build
uv run --locked quantcompile serve
```

For an existing checkout, skip cloning. [Back up your workspace](recovery.md) before
upgrading. Leave the terminal running. Use the tab opened by QuantCompile; close the
server with Ctrl+C. To try a separate workspace without changing your existing one:

```powershell
uv run --locked quantcompile serve --data-dir "$env:LOCALAPPDATA\QuantCompile-Demo" --port 0
```

Windows x64 is the primary local target. Ubuntu x64 runs the same web and Python
checks in CI; use the same commands in a shell, replacing `Set-Location` with `cd`.
macOS is unverified, including worker memory limits. Do not assume Windows or Linux
isolation guarantees there.

## First run without AI

1. Choose **Open the example project**. In **Papers**, open the synthetic study and
   inspect PDF page 2 (printed page 13). In **Datasets**, confirm SYN/USD, 731 daily
   bars, UTC, 2020-01-01 through 2021-12-31. No paper return is reported.
2. In **Specifications**, open the draft. Review the two assumptions. If acceptable,
   check both, save revision 2 and approve that revision with a reviewer name.
3. Follow **Review strategy code**, **Load SMA example**, **Save as v1**. Compare
   the 20/50 windows with the paper. **Approve code** separately.
4. Choose **Configure backtest**, keep the defaults and check **Validate with a
   chronological holdout**. Start the test at `2021-01-01 00:00` UTC. Enter a
   hypothesis; leave the paper metric off. Review the 366/365 split, costs and
   prior exposure before approving. Reusing this period, even in another project,
   makes the evidence exploratory.
5. Look for approximately 25.86% holdout return versus 29.02% buy and hold, and
   **inconclusive** for paper comparison. These are fictional fixture results,
   not expected returns. The [methodology](methodology/chronological-v1.md)
   explains the scenarios and limitations.
6. Expand **Export research package**. For the default export without bars, replace
   the ZIP path with the downloaded file and use the original CSV:

```powershell
uv run --locked quantcompile verify "C:\path\to\download.zip" --replay --csv fixtures/datasets/synthetic/syn-usd-1d.csv
```

Expect `Portfolio replay matched.` To include the MIT example bars, select the
two redistribution checkboxes and omit `--csv` when replaying. Verification never
executes archived code. See [research packages](research-packages.md).

## When something goes wrong

| Symptom | Next step |
|---|---|
| Only API available | Run `pnpm build` at the repository root before starting the server. |
| Lost link, busy port or locked workspace | Follow [startup and recovery](recovery.md). Do not paste the link in an issue. |
| No text, invalid columns or blocked approval | Use a text-based PDF and unmodified example CSV first. Inspect the page references, missing fields and pending assumptions before saving a new revision. |
| Edited Python cannot run | Check **Settings / Strategy isolation**. A local Linux Docker engine with the specified image is required. Do not bypass it. |
| No agent response | Manual mode needs no agent. The fixture uses Node, not inference. External clients handle their own authentication, cost, connectivity and permissions. See [tested paths](external-agents.md); Claude is not verified. |
| Verification disagrees | Check the ZIP hash, original CSV or Parquet bytes and locked versions. Do not edit the package or re-save the dataset. |

## Installed-app gate

Run the [standard checks](../README.md#checks) including the production build first.
These additional commands mirror the web CI jobs. In PowerShell, point just the
application install at its own directory, not your development environment:

```powershell
$env:UV_PROJECT_ENVIRONMENT = ".quantcompile/release-runtime"
uv sync --locked --package quantcompile-api --no-editable --no-dev --reinstall-package quantcompile-api --reinstall-package quantcompile-contracts
Remove-Item Env:UV_PROJECT_ENVIRONMENT
```

On Linux use `UV_PROJECT_ENVIRONMENT=.quantcompile/release-runtime` as a prefix on
the `uv sync` command instead. Then on either platform:

```sh
uv export --locked --package quantcompile-api --no-dev --format cyclonedx1.5 --no-header --output-file .quantcompile/api.cdx.json --quiet
uv run --locked --group e2e python tests/notices.py
uv run --locked --group e2e mypy tests
uv run --locked --group e2e playwright install --only-shell chromium
uv run --locked --group e2e python tests/offline.py
```

The application runs from non-editable wheels, outside the checkout, with a temporary
workspace, no provider variables and an unavailable Docker endpoint. Only the test
harness has Playwright. It rejects outbound page requests, imports a PDF and CSV from
scratch, checks evidence and reviews, exercises local proposals in another project,
downloads and replays both package layouts, and restarts to compare success and
rejection. The harness checks cross-project exposure and wide and narrow browser layouts.
Installing the browser is a separate network step, not part of the offline demo.
For the optional long-history browser check and before/after measurements, see
[local workload verification](performance.md). Do not add private inputs to CI.

For the maintainer: confirm checks for the exact revision, inspect
[notices and the SBOM](../THIRD_PARTY_NOTICES.md), [privacy](privacy.md), migrations
and the [changelog](../CHANGELOG.md). Do not ship a development environment, local
data, credentials, build logs or browser cache. Publishing a tag or GitHub release
requires separate approval. Passing the fixture does not clear other
datasets, provider accounts or platforms for distribution.
