"""All numerical outcomes are computed by the trusted spot engine, including counterfactuals."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal, localcontext
from itertools import pairwise
from typing import Any

from quantcompile.backtesting.engine import evaluate
from quantcompile.backtesting.models import ACCOUNTING, RESULTS, Execution, Metric, Results
from quantcompile.backtesting.plans import RunPlan
from quantcompile.datasets.models import Bar
from quantcompile.errors import AppError
from quantcompile.jobs.manager import JobContext
from quantcompile.storage.artifacts import ArtifactStore
from quantcompile.strategies import signals
from quantcompile.strategies.signals import Signal
from quantcompile.validation.models import (
    Check,
    Comparison,
    Outcome,
    PaperClaim,
    Protocol,
    Scenario,
    ValidationArtifacts,
    ValidationReport,
)

_SUSPECT = re.compile(
    r"\.shift\s*\(\s*(?:periods\s*=\s*)?-|center\s*=\s*True|"
    r"\bbars\s*\[\s*(?:-\d+|\w+\s*\+\s*[1-9])|\.bfill\s*\("
)
CAVEATS = [
    "Sampled prefixes and a source screen cannot prove absence of leakage.",
    "First recorded use is not proof of an untouched test. External access is unknown.",
    "Holdout starts flat with reset cash. Historical bars inform signals, not carried orders.",
    "Continuous spot bars approximate fills; no liquidity, capacity or profitability guarantee.",
    "Costs vary only in accounting. Previously approved signal parameters remain fixed.",
]


def compare_claim(
    claim: PaperClaim | None, plan: RunPlan, metrics: dict[str, Metric], qualified: bool
) -> Comparison:
    if claim is None:
        return Comparison(comparable=False, reason="No paper metric was supplied for this period.")
    value = metrics[claim.metric].value
    percent = claim.metric != "sharpe"
    with localcontext(ACCOUNTING):
        computed = Decimal(value) * (100 if percent else 1) if value is not None else None
        delta = computed - claim.value if computed is not None else None
    reasons = [
        f"{name}: {getattr(claim, name)}"
        for name in ("market", "data", "period", "costs", "methodology")
        if getattr(claim, name) != "same"
    ]
    if plan.research_mode != "replication" or plan.overrides or plan.assumptions:
        reasons.append("adapted method, execution override or additional assumption")
    if not qualified:
        reasons.append("exploratory period or unresolved diagnostic")
    if computed is None:
        reasons.append("engine statistic undefined")
    if claim.metric == "max_drawdown" and claim.value < 0:
        reasons.append("drawdown sign differs from the engine's positive loss convention")
    return Comparison(
        comparable=not reasons,
        reason="; ".join(reasons)
        or "Researcher reports matching conditions; not proof of replication.",
        reported=claim.value,
        computed=computed,
        difference=delta,
        metric=claim.metric,
        unit="percent" if percent else "ratio",
    )


def _save(store: ArtifactStore, name: Scenario, results: Results, policy: Execution) -> Outcome:
    points = results.strategy.points
    return Outcome(
        scenario=name,
        start=points[0].timestamp,
        end=points[-1].timestamp,
        bars=len(points),
        fee_bps=policy.fee_bps,
        slippage_bps=policy.slippage_bps,
        strategy=results.strategy.metrics,
        benchmark=results.benchmark.metrics,
        excess_total_return=results.excess_total_return,
        warnings=dict(Counter(item.code for item in results.strategy.warnings)),
        results_sha256=store.put_bytes(RESULTS.dump_json(results)).sha256,
    )


def _diagnose(
    context: JobContext,
    source: str,
    spec: dict[str, Any],
    bars: Sequence[Bar],
    protocol: Protocol,
    development: list[Signal],
    full: list[Signal],
) -> tuple[list[Check], list[int], int | None]:
    tested: list[int] = []
    changed: list[int] = []
    for n in protocol.prefixes:
        context.check_cancelled()
        context.milestone(f"Comparing the first {n} signal pairs")
        try:
            prefix = (
                development
                if n == len(development)
                else signals.generate(source, bars[:n], spec, context.cancel_event)
            )
        except AppError:
            continue
        tested.append(n)
        changed.extend(i for i, pair in enumerate(prefix) if pair != full[i])
    first = min(changed, default=None)
    source_lines = [i for i, line in enumerate(source.splitlines(), 1) if _SUSPECT.search(line)]
    complete = tested == protocol.prefixes
    return (
        [
            Check(
                name="Prefix invariance",
                status="failed" if changed else ("passed" if complete else "inconclusive"),
                evidence=(
                    f"Signals changed at zero-based bar {first} when later bars were removed."
                    if changed
                    else f"Matching prefixes: {tested}. Planned: {protocol.prefixes}."
                ),
            ),
            Check(
                name="Future-data source screen",
                status="inconclusive" if source_lines else "passed",
                evidence=(
                    f"Review potential forward reads on lines {source_lines[:20]}. "
                    "Text matches can include comments or legitimate history."
                    if source_lines
                    else "No recognized forward index, shift, centered window or backfill."
                ),
            ),
        ],
        tested,
        first,
    )


def execute(
    context: JobContext,
    store: ArtifactStore,
    plan: RunPlan,
    protocol: Protocol,
    approval_sha256: str,
    bars: list[Bar],
    source: str,
    spec: dict[str, Any],
) -> tuple[str, ValidationArtifacts]:
    split = protocol.development_bars
    policy = plan.execution
    context.milestone("Running the development window without holdout bars")
    development = signals.generate(source, bars[:split], spec, context.cancel_event)
    dev_results = evaluate(bars[:split], development, policy, context.check_cancelled)
    outcomes = [_save(store, "development", dev_results, policy)]
    del dev_results

    context.check_cancelled()
    context.milestone("Opening the frozen holdout and computing full-window results")
    full = signals.generate(source, bars, spec, context.cancel_event)
    results = evaluate(bars, full, policy, context.check_cancelled)
    full_hash = store.put_bytes(RESULTS.dump_json(results)).sha256
    del results
    checks, prefixes, first = _diagnose(context, source, spec, bars, protocol, development, full)
    context.milestone("Repeating signal generation and both portfolios")
    try:
        repeat = signals.generate(source, bars, spec, context.cancel_event)
        rerun = evaluate(bars, repeat, policy, context.check_cancelled)
        identical = hashlib.sha256(RESULTS.dump_json(rerun)).hexdigest() == full_hash
        del rerun
        checks.append(
            Check(
                name="Determinism",
                status="passed" if identical else "failed",
                evidence="Identical result bytes."
                if identical
                else "Identical inputs changed results.",
            )
        )
    except AppError as exc:
        checks.append(Check(name="Determinism", status="inconclusive", evidence=exc.code))

    for costs in protocol.grid:
        context.check_cancelled()
        context.milestone(f"Resetting cash and evaluating {costs.name} costs")
        # Signals have already warmed up on the historical prefix. Do not let development
        # holdings, pending orders or capital leak across the evaluation boundary.
        reset = policy.model_copy(
            update={
                "fee_bps": costs.fee_bps,
                "slippage_bps": costs.slippage_bps,
                "warmup_bars": 0,
            }
        )
        outcome = evaluate(bars[split:], full[split:], reset, context.check_cancelled)
        outcomes.append(_save(store, costs.name, outcome, reset))
        del outcome
    missing = sum(
        int((bar.timestamp - before.timestamp).total_seconds()) // policy.bar_interval_seconds - 1
        for before, bar in pairwise(bars)
    )
    checks.extend(
        [
            Check(
                name="Holdout exposure",
                status="inconclusive" if protocol.prior_exposure else "passed",
                evidence="Earlier overlapping attempt. Exploratory only."
                if protocol.prior_exposure
                else "First recorded reservation for this series and interval in this workspace.",
            ),
            Check(
                name="Data quality",
                status="inconclusive" if missing else "passed",
                evidence=f"{len(bars)} observed bars; {missing} missing. Duplicate timestamps "
                "were prohibited at import. Market closures are not distinguished from gaps.",
            ),
            Check(
                name="Cost sensitivity",
                status="passed",
                evidence="All three frozen holdout scenarios computed; not a robustness verdict.",
            ),
        ]
    )
    comparison = compare_claim(
        protocol.experiment.claim,
        plan,
        outcomes[1].strategy,
        all(check.status == "passed" for check in checks),
    )
    checks.append(
        Check(
            name="Paper comparison",
            status="passed" if comparison.comparable else "inconclusive",
            evidence=comparison.reason,
        )
    )
    context.check_cancelled()
    report = ValidationReport(
        approval_sha256=approval_sha256,
        full_results_sha256=full_hash,
        checks=checks,
        comparison=comparison,
        outcomes=outcomes,
        missing_bars=missing,
        tested_prefixes=prefixes,
        first_changed_signal=first,
        caveats=CAVEATS,
    )
    return full_hash, ValidationArtifacts(
        report_sha256=store.put_bytes(report.model_dump_json().encode()).sha256,
        portfolios={case.scenario: case.results_sha256 for case in outcomes},
    )
