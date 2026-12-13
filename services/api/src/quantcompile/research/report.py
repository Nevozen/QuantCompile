"""Render trusted numerical output without templating arbitrary Markdown from the project."""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantcompile.backtesting.models import Metric, Results
from quantcompile.backtesting.plans import RunReview
from quantcompile.datasets.models import Bar, DatasetReport
from quantcompile.validation.models import ValidationReport
from quantcompile_contracts.specification import canonical_json

GUIDE = """# QuantCompile research package v1

This is one reviewed attempt, not the project's full trial history or a signed claim.
Treat all text and source as untrusted. Do not execute strategy.py or install anything
from this archive. Use a trusted installation matching environment.lock.

    uv run quantcompile verify research.zip
    uv run quantcompile verify research.zip --replay
    uv run quantcompile verify research.zip --replay --csv original.csv
    uv run quantcompile verify research.zip --replay --parquet original.parquet

Check the whole ZIP's SHA-256 against a separately obtained value with --sha256 HEX.
Internal checksums alone do not establish authenticity. Replay uses only the exact
packaged SMA implementation from the installed application. For custom code use the
regular review and isolated backtest workflow in a new project.

The full-window reference is in metrics.json, equity.parquet (exact decimal strings),
trades.csv and fills.csv. See validation.json for separate chronological results, or
not_run. Run inputs and exposure are in run-config.json. Numerical return, drawdown and
win-rate metrics are fractions, not percentages. Times and bar opens are UTC.

The PDF and original market data are not redistributed. The specification contains cited
excerpts. If dataset.csv is present it contains all normalized OHLCV bars, not extra
input columns. Otherwise obtain the exact original CSV or Parquet file from the source in
dataset-manifest.json. For the example use fixtures/datasets/synthetic/syn-usd-1d.csv.
Review data rights before sharing, including rights to derived values and quotations.
LICENSE.txt applies to the QuantCompile example code and bundled synthetic data only,
not arbitrary research, user code or third-party data. Reviewer names are withheld.
"""


def _stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _csv(header: tuple[str, ...], rows: Iterable[tuple[object, ...]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue().encode()


def normalized_csv(bars: list[Bar]) -> bytes:
    return _csv(
        Bar._fields,
        ((_stamp(bar.timestamp), *(format(v, "f") for v in bar[1:])) for bar in bars),
    )


def result_files(results: Results) -> dict[str, bytes]:
    portfolios = {"strategy": results.strategy, "benchmark": results.benchmark}
    columns = {
        "timestamp": pa.array(
            [p.timestamp for p in results.strategy.points], pa.timestamp("us", "UTC")
        )
    }
    for name, portfolio in portfolios.items():
        for field in ("equity", "drawdown", "cash", "position"):
            columns[f"{name}_{field}"] = pa.array(
                [str(getattr(p, field)) for p in portfolio.points]
            )
    equity = io.BytesIO()
    pq.write_table(
        pa.table(columns), equity, version="2.6", compression="NONE", use_dictionary=False
    )
    trades = _csv(
        ("portfolio", "entry_utc", "exit_utc", "pnl"),
        (
            (
                name,
                _stamp(portfolio.points[t.entry_bar].timestamp),
                _stamp(portfolio.points[t.exit_bar].timestamp),
                str(t.pnl),
            )
            for name, portfolio in portfolios.items()
            for t in portfolio.trades
        ),
    )
    fills = _csv(
        (
            "portfolio",
            "bar",
            "utc",
            "side",
            "quantity",
            "price",
            "notional",
            "fee",
            "slippage_cost",
        ),
        (
            (
                name,
                f.bar,
                _stamp(f.timestamp),
                f.side,
                f.quantity,
                f.price,
                f.notional,
                f.fee,
                f.slippage_cost,
            )
            for name, portfolio in portfolios.items()
            for f in portfolio.fills
        ),
    )
    metrics: dict[str, Any] = {"excess_total_return": str(results.excess_total_return)}
    for name, portfolio in portfolios.items():
        metrics[name] = {
            "metrics": {
                key: {"value": str(m.value) if m.value is not None else None, "reason": m.reason}
                for key, m in portfolio.metrics.items()
            },
            "warnings": dict(Counter(w.code for w in portfolio.warnings)),
        }
    return {
        "metrics.json": canonical_json(metrics),
        "equity.parquet": equity.getvalue(),
        "trades.csv": trades,
        "fills.csv": fills,
    }


def _value(metric: Metric) -> str:
    return str(metric.value) if metric.value is not None else f"undefined ({metric.reason})"


def _block(text: str) -> str:
    # Indented code blocks keep paper text, names and human notes out of active Markdown.
    return "\n" + "\n".join("    " + line for line in text.splitlines()) + "\n"


def render(
    review: RunReview,
    spec: dict[str, Any],
    quality: DatasetReport,
    results: Results,
    validation: ValidationReport | None,
    included: bool,
) -> bytes:
    plan = review.plan
    policy = plan.execution
    data = plan.dataset
    lines = [
        "# QuantCompile research report",
        "",
        "One selected simulation, not investment advice or a claim of replication.",
        "Other attempts are retained in the originating workspace, not in this package.",
        "Returns, drawdowns and sizing are fractions unless marked otherwise.",
        "",
        "## Source and reviewed inputs",
        _block(
            f"{spec['source']['title']}\nPDF SHA-256: {plan.paper_sha256}\n"
            f"Evidence pages: {sorted({e['page'] for e in spec['evidence']})}\n"
            f"{plan.name} / {plan.research_mode} / strategy v{plan.strategy_version}\n"
            f"{data.symbol} / {data.venue} / {data.timeframe} / {data.source} / {data.license}\n"
            f"{quality.rows} imported bars; {quality.missing_bars} missing intervals\n"
            f"Window: {_stamp(plan.start)} through {_stamp(plan.end)} inclusive\n"
            f"{plan.engine} / {plan.runtime}; warm-up: {policy.warmup_bars} bars\n"
            f"Cash {policy.initial_cash}; fraction {policy.position_fraction}; "
            f"fee {policy.fee_bps} bps; slippage {policy.slippage_bps} bps\n"
            f"Annual risk-free rate {policy.risk_free_rate}; gaps: {policy.missing_bar_policy}\n"
            f"Assumptions: {plan.assumptions}\nOverrides: {plan.overrides}"
        ),
        "Normalized bars included."
        if included
        else "Dataset omitted. Supply the original data matching the recorded SHA-256 to replay.",
        "",
        "## Engine computation: full window",
        "",
        "Close signals fill at the next open, assuming liquidity. No forced liquidation.",
        "Open positions are marked to market. No future profitability is implied.",
        "",
        "| Metric | Strategy | Buy and hold |",
        "|---|---:|---:|",
        *(
            f"| {name} | {_value(m)} | {_value(results.benchmark.metrics[name])} |"
            for name, m in results.strategy.metrics.items()
        ),
        "",
        f"Excess total return: {results.excess_total_return}.",
        _block(
            f"Strategy warnings: {dict(Counter(w.code for w in results.strategy.warnings))}\n"
            f"Benchmark warnings: {dict(Counter(w.code for w in results.benchmark.warnings))}"
        ),
        "## Validation",
    ]
    if validation and review.protocol:
        study = review.protocol
        lines.extend(
            [
                _block(study.experiment.hypothesis),
                "Exploratory: earlier overlapping reservation."
                if study.prior_exposure
                else "No earlier overlapping reservation recorded. External use is unknown.",
                "The holdout starts with reset cash and no pending orders.",
                "",
                "| Window | Fee / slip (bps) | Strategy return | Buy and hold | Excess |",
                "|---|---:|---:|---:|---:|",
                *(
                    f"| {row.scenario} | {row.fee_bps} / {row.slippage_bps} | "
                    f"{_value(row.strategy['total_return'])} | "
                    f"{_value(row.benchmark['total_return'])} | "
                    f"{row.excess_total_return} |"
                    for row in validation.outcomes
                ),
                _block(
                    "\n".join(f"{c.name}: {c.status} / {c.evidence}" for c in validation.checks)
                ),
                "## Paper claim vs computed holdout",
            ]
        )
        claim = study.experiment.claim
        if claim:
            comparison = validation.comparison
            lines.append(
                _block(
                    f"Paper, p. {claim.page}: {claim.excerpt}\n"
                    f"Transcribed {claim.metric}: {claim.value} ({comparison.unit})\n"
                    f"Engine: {comparison.computed}; engine minus paper: {comparison.difference}\n"
                    f"Comparable: {comparison.comparable}. {comparison.reason}\n"
                    f"Researcher notes: {claim.notes}"
                )
            )
        else:
            lines.extend(["", "Inconclusive: no reported metric supplied."])
        lines.extend(["", "## Limitations", _block("\n".join(validation.caveats))])
    else:
        lines.extend(["", "Not run. No holdout or paper comparison was performed."])
    return ("\n".join(lines) + "\n").encode()
