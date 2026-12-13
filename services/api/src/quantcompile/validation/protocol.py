"""Freeze chronology, paper evidence and a small accounting-only cost grid before execution."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC
from decimal import Decimal, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session

from quantcompile.application import papers, strategies
from quantcompile.backtesting.models import ACCOUNTING
from quantcompile.backtesting.plans import RunPlan
from quantcompile.datasets.models import Bar
from quantcompile.errors import InvalidRequestError
from quantcompile.persistence.models import Job
from quantcompile.validation.models import Costs, Experiment, PaperClaim, Protocol
from quantcompile_contracts.evidence import normalize


def _verify_claim(session: Session, plan: RunPlan, claim: PaperClaim) -> None:
    spec = strategies.approved_spec(session, plan.project_id, plan.specification_revision_id)
    page = papers.get_page(session, spec.content["source"]["paper_id"], claim.page)
    quote = normalize(claim.excerpt)
    numbers = re.findall(r"(?<![\w.,+-])([+-]?\d+(?:\.\d+)?)(?!\w|[.,]\d)\s*(%?)", quote)
    if quote not in normalize(page.text) or not any(
        Decimal(value) == claim.value and (unit == "%") == (claim.metric != "sharpe")
        for value, unit in numbers
    ):
        raise InvalidRequestError(
            "unverified_claim",
            "Quote the exact page including the value. Use a printed % for return or drawdown.",
        )


def _exposed(session: Session, plan: RunPlan, experiment: Experiment) -> bool:
    # Include ordinary runs, other revisions and duplicate imports. A reservation counts even
    # if the worker later stops: it may already have seen prices. Never return another project ID.
    query = select(Job.input).where(
        Job.type == "backtest", Job.milestone.is_distinct_from("rejected")
    )
    for item in session.scalars(query):
        prior = RunPlan.model_validate(item["plan"])
        same_series = (
            prior.dataset.symbol.casefold() == plan.dataset.symbol.casefold()
            and prior.dataset.venue.casefold() == plan.dataset.venue.casefold()
        )
        if (
            (same_series or prior.parquet_sha256 == plan.parquet_sha256)
            and prior.end >= experiment.holdout_start
            and prior.start <= plan.end
        ):
            return True
    return False


def freeze(session: Session, plan: RunPlan, bars: Sequence[Bar], request: Experiment) -> Protocol:
    if request.claim:
        _verify_claim(session, plan, request.claim)
    return derive(plan, bars, request, prior_exposure=_exposed(session, plan, request))


def derive(
    plan: RunPlan, bars: Sequence[Bar], request: Experiment, *, prior_exposure: bool
) -> Protocol:
    start = request.holdout_start.astimezone(UTC)
    split = next((i for i, bar in enumerate(bars) if bar.timestamp == start), -1)
    policy = plan.execution
    warmup = policy.warmup_bars
    if split < warmup + 2 or len(bars) - split < 2:
        raise InvalidRequestError(
            "invalid_split",
            "Choose an existing holdout bar open with two development bars after warm-up "
            "and at least two holdout bars.",
        )
    fee, slip = policy.fee_bps, policy.slippage_bps
    if fee >= 9990 or slip >= 9995:
        raise InvalidRequestError(
            "stress_cost_limit",
            "Stress adds 10 fee and 5 slippage bps. Each must stay below 10000.",
        )
    with localcontext(ACCOUNTING):
        grid = [
            Costs(name="holdout", fee_bps=fee, slippage_bps=slip),
            Costs(name="frictionless", fee_bps=Decimal(0), slippage_bps=Decimal(0)),
            Costs(name="stress", fee_bps=fee + 10, slippage_bps=slip + 5),
        ]
    return Protocol(
        experiment=request.model_copy(update={"holdout_start": start}),
        development_end=bars[split - 1].timestamp,
        development_bars=split,
        holdout_bars=len(bars) - split,
        prior_exposure=prior_exposure,
        grid=grid,
        prefixes=sorted({(warmup + split) // 2, split, (split + len(bars)) // 2, len(bars) - 1}),
    )
