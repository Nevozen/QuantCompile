"""One persisted job per backtest attempt. Publish its manifest only on successful finish."""

from __future__ import annotations

import hashlib
import platform
from datetime import timedelta
from importlib.metadata import version
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quantcompile import __version__
from quantcompile.application import datasets, strategies
from quantcompile.application.projects import get_project
from quantcompile.backtesting.engine import evaluate
from quantcompile.backtesting.models import RESULTS
from quantcompile.backtesting.plans import (
    RunApproval,
    RunManifest,
    RunPlan,
    RunPreview,
    RunRequest,
    RunReview,
    execution,
    window,
)
from quantcompile.datasets.models import Bar, DatasetImport
from quantcompile.datasets.reader import read_bars
from quantcompile.errors import AppError, ConflictError, InvalidRequestError, NotFoundError
from quantcompile.jobs.manager import Handler, JobContext, JobFailedError
from quantcompile.persistence.models import Approval, Job, SpecificationRevision, StrategyVersion
from quantcompile.persistence.types import utc_now
from quantcompile.strategies import docker, signals
from quantcompile.workspace import Workspace
from quantcompile_contracts.specification import canonical_json

BACKTEST = "backtest"
REVIEW_TTL = timedelta(minutes=15)


def prepare(
    session: Session, workspace: Workspace, project_id: str, request: RunRequest
) -> RunPlan:
    code = strategies.get_version(session, project_id, request.strategy_id)
    if code.status != "approved":
        raise ConflictError("strategy_not_approved", "Review and approve the code first.")
    revision = strategies.verify(session, code)
    spec = revision.content
    data = datasets.get_version(session, project_id, request.dataset_id)
    declaration = DatasetImport.model_validate(data.declaration)
    policy, overrides = execution(spec, declaration, request)
    report = datasets.read_report(workspace.artifacts, data)
    start, end = window(request, report.first_timestamp, report.last_timestamp)
    if report.rows <= policy.warmup_bars + 1:
        raise InvalidRequestError("insufficient_data", "Need two or more bars after warm-up.")
    return RunPlan(
        project_id=project_id,
        strategy_id=code.id,
        strategy_version=code.version,
        strategy_sha256=code.content_sha256,
        source_sha256=code.source_sha256,
        runtime=code.runtime,
        worker_image=docker.IMAGE if code.runtime == "docker" else None,
        specification_revision_id=revision.id,
        specification_sha256=revision.content_sha256,
        paper_sha256=spec["source"]["pdf_sha256"],
        name=spec["name"],
        research_mode=spec["research_mode"],
        assumptions=[
            item["description"] for item in spec["assumptions"] if item["status"] == "approved"
        ],
        dataset_id=data.id,
        dataset=declaration,
        csv_sha256=data.csv_sha256,
        parquet_sha256=data.parquet_sha256,
        report_sha256=data.report_sha256,
        start=start,
        end=end,
        execution=policy,
        overrides=overrides,
    )


def preview(plan: RunPlan) -> RunPreview:
    review = RunReview(approval_id=uuid4(), expires_at=utc_now() + REVIEW_TTL, plan=plan)
    return RunPreview(review=review, content_sha256=review.digest())


def enqueue(workspace: Workspace, project_id: str, body: RunApproval) -> Job:
    now = utc_now()
    if not body.approved_by.strip():
        raise InvalidRequestError("reviewer_required", "Enter the reviewer's name.")
    if not now < body.expires_at <= now + REVIEW_TTL:
        raise ConflictError("expired_review", "Review the inputs again. The preview has expired.")
    with workspace.sessions.begin() as session:
        plan = prepare(session, workspace, project_id, body.request)
        review = RunReview(approval_id=body.approval_id, expires_at=body.expires_at, plan=plan)
        if body.content_sha256 != review.digest():
            raise ConflictError("stale_approval", "Run inputs changed. Review the inputs again.")
        job = workspace.jobs.enqueue(
            session, job_type=BACKTEST, project_id=project_id, input=review.model_dump(mode="json")
        )
        session.add(
            Approval(
                id=str(review.approval_id),
                project_id=project_id,
                artifact_type=BACKTEST,
                artifact_id=job.id,
                actor=body.approved_by.strip(),
                decision="approved",
                content_sha256=body.content_sha256,
                created_at=now,
            )
        )
        try:
            session.flush()
        except IntegrityError as exc:
            raise ConflictError("used_review", "This run was already submitted.") from exc
        get_project(session, project_id).updated_at = now
    workspace.jobs.notify()
    return job


def read_window(workspace: Workspace, plan: RunPlan) -> list[Bar]:
    if not workspace.artifacts.exists(plan.parquet_sha256):
        raise ConflictError("dataset_missing", "The normalized dataset is missing.")
    bars = read_bars(workspace.artifacts.read_bytes(plan.parquet_sha256), plan.parquet_sha256)
    selected = [bar for bar in bars if plan.start <= bar.timestamp <= plan.end]
    if not selected or selected[0].timestamp != plan.start or selected[-1].timestamp != plan.end:
        raise InvalidRequestError("missing_endpoint", "Choose existing UTC bar opens as endpoints.")
    if len(selected) <= plan.execution.warmup_bars + 1:
        raise InvalidRequestError("insufficient_data", "Need two or more bars after warm-up.")
    return selected


def _approved_inputs(
    workspace: Workspace, context: JobContext, review: RunReview
) -> tuple[Approval, StrategyVersion, SpecificationRevision]:
    plan = review.plan
    with workspace.sessions() as session:
        approval = session.get(Approval, str(review.approval_id))
        if (
            approval is None
            or approval.artifact_type != BACKTEST
            or approval.decision != "approved"
            or approval.artifact_id != context.job_id
            or approval.project_id != plan.project_id
            or context.project_id != plan.project_id
            or approval.content_sha256 != review.digest()
            or plan != prepare(session, workspace, plan.project_id, plan.request())
        ):
            raise ConflictError("stale_approval", "Run inputs no longer match the approval.")
        code = strategies.get_version(session, plan.project_id, plan.strategy_id)
        spec = strategies.approved_spec(session, plan.project_id, plan.specification_revision_id)
        return approval, code, spec


def _execute(workspace: Workspace, context: JobContext) -> RunManifest:
    context.milestone("Verifying approvals and dataset hashes")
    review = RunReview.model_validate(context.input)
    approval, code, spec = _approved_inputs(workspace, context, review)
    plan = review.plan
    bars = read_window(workspace, plan)
    context.milestone("Checking signal contract on synthetic bars")
    signals.preflight(code.source, spec.content, context.cancel_event)
    context.milestone(f"Generating signals for {len(bars)} bars")
    flags = signals.generate(code.source, bars, spec.content, context.cancel_event)
    context.milestone("Computing strategy and buy-and-hold portfolios")
    result = evaluate(bars, flags, plan.execution, context.check_cancelled)
    context.check_cancelled()
    context.milestone("Writing immutable results")
    artifact = workspace.artifacts.put_bytes(RESULTS.dump_json(result))
    return RunManifest(
        run_id=context.job_id,
        approved_by=approval.actor,
        approved_at=approval.created_at,
        approval_sha256=approval.content_sha256,
        inputs_sha256=hashlib.sha256(canonical_json(plan.model_dump(mode="json"))).hexdigest(),
        results_sha256=artifact.sha256,
        bars=len(bars),
        versions={
            "quantcompile": __version__,
            "python": platform.python_version(),
            **{name: version(name) for name in ("pydantic", "pyarrow", "tzdata")},
        },
    )


def handler(workspace: Workspace) -> Handler:
    def run(context: JobContext) -> dict[str, Any]:
        try:
            return _execute(workspace, context).model_dump(mode="json")
        except AppError as exc:
            raise JobFailedError(exc.code, exc.message) from exc

    return run


def history(session: Session, project_id: str, limit: int, offset: int) -> tuple[list[Job], int]:
    get_project(session, project_id)
    scope = (Job.type == BACKTEST, Job.project_id == project_id)
    total = session.scalar(select(func.count(Job.id)).where(*scope)) or 0
    rows = session.scalars(
        select(Job)
        .where(*scope)
        .order_by(Job.created_at.desc(), Job.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def get_run(session: Session, project_id: str, run_id: str) -> Job:
    job = session.get(Job, run_id)
    if job is None or job.type != BACKTEST or job.project_id != project_id:
        raise NotFoundError("run_not_found", "No such backtest in this project.")
    return job


def results(workspace: Workspace, job: Job) -> bytes:
    if job.state != "succeeded" or job.result is None:
        raise ConflictError("run_not_complete", "No completed results are available.")
    manifest = RunManifest.model_validate(job.result)
    if not workspace.artifacts.exists(manifest.results_sha256):
        raise ConflictError("results_missing", "The stored results are missing.")
    data = workspace.artifacts.read_bytes(manifest.results_sha256)
    if (
        manifest.run_id != job.id
        or hashlib.sha256(canonical_json(job.input["plan"])).hexdigest() != manifest.inputs_sha256
        or hashlib.sha256(data).hexdigest() != manifest.results_sha256
    ):
        raise ConflictError("results_changed", "The run failed its integrity check.")
    return data


def referenced_artifacts(session: Session) -> set[str]:
    manifests = session.scalars(
        select(Job.result).where(Job.type == BACKTEST, Job.state == "succeeded")
    )
    return {manifest["results_sha256"] for manifest in manifests if manifest}
