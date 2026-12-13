"""Reviewed, immutable inputs for spot-v1 jobs."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from quantcompile.backtesting.models import ENGINE, Execution, RateBps
from quantcompile.datasets.models import INTERVALS, DatasetImport
from quantcompile.errors import InvalidRequestError
from quantcompile.validation.models import Experiment, Protocol, ValidationArtifacts
from quantcompile_contracts.specification import canonical_json


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class RunRequest(Frozen):
    strategy_id: str
    dataset_id: str
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    initial_cash: Decimal = Field(gt=0, max_digits=32, decimal_places=12)
    position_fraction: Decimal | None = Field(
        default=None, gt=0, le=1, max_digits=19, decimal_places=18
    )
    fee_bps: RateBps | None = None
    slippage_bps: RateBps | None = None
    risk_free_rate: Decimal = Field(
        default=Decimal(0), ge=0, le=1, max_digits=13, decimal_places=12
    )
    missing_bar_policy: Literal["warn", "stop"] = "warn"
    experiment: Experiment | None = None


class RunPlan(Frozen):
    engine: str = ENGINE
    project_id: str
    strategy_id: str
    strategy_version: int
    strategy_sha256: str
    source_sha256: str
    runtime: str
    worker_image: str | None
    specification_revision_id: str
    specification_sha256: str
    paper_sha256: str
    name: str
    research_mode: str
    assumptions: list[str]
    dataset_id: str
    dataset: DatasetImport
    csv_sha256: str
    parquet_sha256: str
    report_sha256: str
    start: AwareDatetime
    end: AwareDatetime
    observed_bars: int | None = Field(default=None, exclude_if=lambda value: value is None)
    execution: Execution
    overrides: list[str]
    signal_time: str = "bar_close"
    fill_time: str = "next_bar_open"
    benchmark: str = "buy_and_hold"
    split: str = "full_window"
    forced_liquidation: bool = False
    seed: None = None

    def request(self) -> RunRequest:
        return RunRequest(
            strategy_id=self.strategy_id,
            dataset_id=self.dataset_id,
            start=self.start,
            end=self.end,
            initial_cash=self.execution.initial_cash,
            fee_bps=self.execution.fee_bps,
            slippage_bps=self.execution.slippage_bps,
            position_fraction=self.execution.position_fraction,
            missing_bar_policy=self.execution.missing_bar_policy,
            risk_free_rate=self.execution.risk_free_rate,
        )


class RunReview(Frozen):
    approval_id: UUID
    expires_at: AwareDatetime
    plan: RunPlan
    # Preserve the exact v1 digest of existing full-window reviews.
    protocol: Protocol | None = Field(default=None, exclude_if=lambda value: value is None)

    def digest(self) -> str:
        return hashlib.sha256(canonical_json(self.model_dump(mode="json"))).hexdigest()


class RunPreview(Frozen):
    review: RunReview
    content_sha256: str


class RunApproval(Frozen):
    request: RunRequest
    approval_id: UUID
    expires_at: AwareDatetime
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved_by: str = Field(min_length=1, max_length=200)
    decision: Literal["approved", "rejected"] = "approved"


class ResultStorage(Frozen):
    index_sha256: str
    data_sha256: str


class RunManifest(Frozen):
    run_id: str
    approved_by: str
    approved_at: datetime
    approval_sha256: str
    inputs_sha256: str
    results_sha256: str
    bars: int
    versions: dict[str, str]
    validation: ValidationArtifacts | None = None
    storage: ResultStorage | None = Field(default=None, exclude_if=lambda value: value is None)


def window(request: RunRequest, first: datetime, last: datetime) -> tuple[datetime, datetime]:
    start = (request.start or first).astimezone(UTC)
    end = (request.end or last).astimezone(UTC)
    if not first <= start < end <= last:
        raise InvalidRequestError(
            "invalid_window", "Choose two ordered UTC bar opens within the dataset."
        )
    return start, end


def execution(
    spec: dict[str, Any], data: DatasetImport, request: RunRequest
) -> tuple[Execution, list[str]]:
    market = spec["market"]
    if market["asset_class"] not in {"crypto_spot", "synthetic_spot"}:
        raise InvalidRequestError(
            "unsupported_market", "Only continuous crypto and synthetic spot are supported."
        )
    if (
        market["symbols"] != [data.symbol]
        or market["timeframe"] != data.timeframe
        or (market.get("venue") and market["venue"] != data.venue)
    ):
        raise InvalidRequestError(
            "market_mismatch", "Match the approved symbol, venue and timeframe, or revise the spec."
        )
    keys = {
        "position_fraction": spec["execution"]["sizing"]["fraction_parameter"],
        "fee_bps": spec["costs"]["fee_bps_parameter"],
        "slippage_bps": spec["costs"]["slippage_bps_parameter"],
    }
    values = {}
    overrides = []
    for name, key in keys.items():
        declared = Decimal(str(spec["parameters"][key]["value"]))
        selected = getattr(request, name)
        values[name] = declared
        if selected is not None and selected != declared:
            overrides.append(f"{name}: {declared} -> {selected}")
            values[name] = selected
    try:
        policy = Execution.model_validate(
            {
                **values,
                "bar_interval_seconds": int(INTERVALS[data.timeframe].total_seconds()),
                "warmup_bars": spec["warmup_bars"],
                "initial_cash": request.initial_cash,
                "risk_free_rate": request.risk_free_rate,
                "missing_bar_policy": request.missing_bar_policy,
            }
        )
    except ValidationError as exc:
        raise InvalidRequestError(
            "invalid_execution", "Check accepted costs, sizing, decimal precision and warm-up."
        ) from exc
    return policy, overrides
