"""Predeclared inputs and immutable evidence for one chronological validation trial."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from quantcompile.backtesting.models import Metric, RateBps

Status = Literal["passed", "failed", "inconclusive", "not_applicable", "not_run"]
Match = Literal["same", "different", "unknown"]
Scenario = Literal["development", "holdout", "frictionless", "stress"]


class Frozen(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, str_strip_whitespace=True, allow_inf_nan=False
    )


class PaperClaim(Frozen):
    """A researcher transcription, not a machine interpretation of a table."""

    metric: Literal["total_return", "max_drawdown", "sharpe"]
    value: Decimal = Field(max_digits=24, decimal_places=10)
    page: int = Field(strict=True, ge=1)
    excerpt: str = Field(min_length=3, max_length=500)
    market: Match
    data: Match
    period: Match
    costs: Match
    methodology: Match
    notes: str = Field(min_length=1, max_length=1000)


class Experiment(Frozen):
    hypothesis: str = Field(min_length=1, max_length=200)
    holdout_start: AwareDatetime
    claim: PaperClaim | None = None


class Costs(Frozen):
    name: Literal["holdout", "frictionless", "stress"]
    fee_bps: RateBps
    slippage_bps: RateBps


class Protocol(Frozen):
    version: Literal["chronological-v1"] = "chronological-v1"
    experiment: Experiment
    development_end: AwareDatetime
    development_bars: int
    holdout_bars: int
    prior_exposure: bool
    boundary: Literal["reset_cash_no_pending_orders"] = "reset_cash_no_pending_orders"
    grid: list[Costs]
    prefixes: list[int]


class Check(Frozen):
    name: str
    status: Status
    evidence: str


class Comparison(Frozen):
    comparable: bool
    reason: str
    metric: str | None = None
    reported: Decimal | None = None
    computed: Decimal | None = None
    difference: Decimal | None = None
    unit: Literal["percent", "ratio"] | None = None


class Outcome(Frozen):
    scenario: Scenario
    start: AwareDatetime
    end: AwareDatetime
    bars: int
    fee_bps: RateBps
    slippage_bps: RateBps
    strategy: dict[str, Metric]
    benchmark: dict[str, Metric]
    excess_total_return: Decimal
    warnings: dict[str, int]
    results_sha256: str


class ValidationReport(Frozen):
    version: Literal["validation-v1"] = "validation-v1"
    approval_sha256: str
    full_results_sha256: str
    checks: list[Check]
    comparison: Comparison
    outcomes: list[Outcome]
    missing_bars: int
    tested_prefixes: list[int]
    first_changed_signal: int | None
    caveats: list[str]


class ValidationArtifacts(Frozen):
    report_sha256: str
    portfolios: dict[Scenario, str]
