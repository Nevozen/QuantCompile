"""One persisted job per backtest attempt. Publish its manifest only on successful finish."""

from __future__ import annotations

import hashlib
import json
import platform
from collections.abc import Iterator
from datetime import datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quantcompile import __version__
from quantcompile.application import datasets, strategies
from quantcompile.application.projects import get_project
from quantcompile.backtesting.engine import evaluate
from quantcompile.backtesting.indexed import Archive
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
from quantcompile.backtesting.stream import BLOCK_BARS, run_sma
from quantcompile.datasets.models import (
    INTERVALS,
    MAX_BARS,
    Bar,
    DatasetImport,
    DatasetReport,
    RecentWindow,
)
from quantcompile.datasets.reader import read_bars, read_timeline
from quantcompile.errors import AppError, ConflictError, InvalidRequestError, NotFoundError
from quantcompile.jobs.manager import Handler, JobContext, JobFailedError
from quantcompile.persistence.models import Approval, Job, SpecificationRevision, StrategyVersion
from quantcompile.persistence.types import utc_now
from quantcompile.research.bindings import check_validation
from quantcompile.strategies import docker, signals
from quantcompile.validation import protocol
from quantcompile.validation.evaluate import execute as validate_experiment
from quantcompile.validation.models import Scenario, ValidationReport
from quantcompile.workspace import Workspace
from quantcompile_contracts.specification import canonical_json

BACKTEST = "backtest"
REVIEW_TTL = timedelta(minutes=15)
MAX_RECENT_BARS = 1_440


def _position(report: DatasetReport, stamp: datetime, interval: timedelta) -> int:
    if stamp == report.last_timestamp:
        return report.rows - 1
    offset, remainder = divmod(stamp - report.first_timestamp, interval)
    for gap in report.gaps:
        if stamp < gap.first_missing:
            break
        if stamp < gap.first_missing + gap.missing_bars * interval:
            raise InvalidRequestError("missing_endpoint", "The selected endpoint falls in a gap.")
        offset -= gap.missing_bars
    if remainder:
        raise InvalidRequestError("missing_endpoint", "Choose existing UTC bar opens as endpoints.")
    return offset


def prepare(
    session: Session, workspace: Workspace, project_id: str, request: RunRequest
) -> RunPlan:
    code = strategies.get_version(session, project_id, request.strategy_id)
    if code.status != "approved":
        raise ConflictError("strategy_not_approved", "Review and approve the code first.")
    revision = strategies.verify(session, code)
    spec = revision.content
    data = datasets.get_version(session, project_id, request.dataset_id)
    verify_sources(workspace, spec["source"]["pdf_sha256"], data.csv_sha256)
    declaration = DatasetImport.model_validate(data.declaration)
    policy, overrides = execution(spec, declaration, request)
    report = datasets.read_report(workspace.artifacts, data)
    start, end = window(request, report.first_timestamp, report.last_timestamp)
    interval = INTERVALS[declaration.timeframe]
    observed = _position(report, end, interval) - _position(report, start, interval) + 1
    # Validate every endpoint, but preserve the review format for small v1 datasets.
    rows = observed if report.format_version == 2 or report.rows >= BLOCK_BARS else None
    if rows is not None:
        if rows > MAX_BARS and (code.runtime != "builtin_sma" or request.experiment):
            raise InvalidRequestError(
                "window_too_large", "For holdouts or custom code choose at most 100,000 bars."
            )
        if rows > MAX_BARS and policy.warmup_bars > MAX_BARS:
            raise InvalidRequestError("warmup_too_large", "Use at most 100,000 warm-up bars.")
    if (rows if rows is not None else report.rows) <= policy.warmup_bars + 1:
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
        observed_bars=rows,
        execution=policy,
        overrides=overrides,
    )


def verify_sources(workspace: Workspace, pdf_sha256: str, csv_sha256: str) -> None:
    if not workspace.artifacts.verify(pdf_sha256) or not workspace.artifacts.verify(csv_sha256):
        raise ConflictError(
            "source_changed", "The original PDF or dataset is missing or does not match its hash."
        )


def preview(
    session: Session,
    workspace: Workspace,
    project_id: str,
    request: RunRequest,
    *,
    submission: RunApproval | None = None,
) -> RunPreview:
    plan = prepare(session, workspace, project_id, request)
    study = None
    if request.experiment:
        timeline = read_timeline(
            _dataset(workspace, plan),
            plan.parquet_sha256,
            plan.start,
            plan.end,
            request.experiment.holdout_start,
        )
        study = protocol.freeze(session, plan, timeline, request.experiment)
    review = RunReview(
        approval_id=submission.approval_id if submission else uuid4(),
        expires_at=submission.expires_at if submission else utc_now() + REVIEW_TTL,
        plan=plan,
        protocol=study,
    )
    return RunPreview(review=review, content_sha256=review.digest())


def enqueue(workspace: Workspace, project_id: str, body: RunApproval) -> Job:
    now = utc_now()
    if not body.approved_by.strip():
        raise InvalidRequestError("reviewer_required", "Enter the reviewer's name.")
    if not now < body.expires_at <= now + REVIEW_TTL:
        raise ConflictError("expired_review", "Review the inputs again. The preview has expired.")
    with workspace.sessions.begin() as session:
        # Reserve exposure and commit the exact decision in a single SQLite write transaction.
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if session.get(Approval, str(body.approval_id)) is not None:
            raise ConflictError("used_review", "This run was already submitted.")
        review = preview(
            session,
            workspace,
            project_id,
            body.request,
            submission=body,
        ).review
        if body.content_sha256 != review.digest():
            raise ConflictError("stale_approval", "Run inputs changed. Review the inputs again.")
        job = workspace.jobs.enqueue(
            session, job_type=BACKTEST, project_id=project_id, input=review.model_dump(mode="json")
        )
        if body.decision == "rejected":
            job.state, job.milestone, job.finished_at = "cancelled", "rejected", now
        session.add(
            Approval(
                id=str(review.approval_id),
                project_id=project_id,
                artifact_type=BACKTEST,
                artifact_id=job.id,
                actor=body.approved_by.strip(),
                decision=body.decision,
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


def _dataset(workspace: Workspace, plan: RunPlan) -> Path:
    path = workspace.artifacts.path(plan.parquet_sha256)
    if not path.is_file():
        raise ConflictError("dataset_missing", "The normalized dataset is missing.")
    return path


def read_window(workspace: Workspace, plan: RunPlan) -> list[Bar]:
    path = _dataset(workspace, plan)
    # Changing costs often reuses the same short history. Cache only immutable bars,
    # never a verification, a decision, a signal or an accounting result.
    recent = workspace.recent_window
    if (
        recent is not None
        and recent.dataset_id == plan.dataset_id
        and recent.sha256 == plan.parquet_sha256
        and recent.bars[0].timestamp <= plan.start <= plan.end <= recent.bars[-1].timestamp
    ):
        if not workspace.artifacts.verify(recent.sha256):
            raise InvalidRequestError(
                "dataset_changed", "The Parquet data no longer matches its hash."
            )
        selected = [bar for bar in recent.bars if plan.start <= bar.timestamp <= plan.end]
    else:
        selected = read_bars(path, plan.parquet_sha256, plan.start, plan.end)
        if 0 < len(selected) <= MAX_RECENT_BARS:
            workspace.recent_window = RecentWindow(
                plan.dataset_id, plan.parquet_sha256, tuple(selected)
            )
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
        ):
            raise ConflictError("stale_approval", "Run inputs no longer match the approval.")
        current = prepare(session, workspace, plan.project_id, plan.request())
        # Previously queued CSV reviews did not include the derived window count.
        if plan.observed_bars is None and plan.dataset.source_format == "csv":
            current = current.model_copy(update={"observed_bars": None})
        if plan != current:
            raise ConflictError("stale_approval", "Run inputs no longer match the approval.")
        code = strategies.get_version(session, plan.project_id, plan.strategy_id)
        spec = strategies.approved_spec(session, plan.project_id, plan.specification_revision_id)
        return approval, code, spec


def _execute(workspace: Workspace, context: JobContext) -> RunManifest:
    context.milestone("Verifying approvals and dataset hashes")
    review = RunReview.model_validate(context.input)
    approval, code, spec = _approved_inputs(workspace, context, review)
    plan = review.plan
    evidence = None
    storage = None
    if (
        not review.protocol
        and code.source == signals.SMA_SOURCE
        and plan.observed_bars is not None
        and plan.observed_bars >= BLOCK_BARS
    ):
        count = plan.observed_bars
        signals.preflight(code.source, spec.content, context.cancel_event)
        digest, storage = run_sma(
            workspace.artifacts,
            workspace.settings.scratch_dir,
            _dataset(workspace, plan),
            plan,
            spec.content,
            count,
            context,
        )
    else:
        bars = read_window(workspace, plan)
        count = len(bars)
        context.milestone("Checking signal contract on synthetic bars")
        signals.preflight(code.source, spec.content, context.cancel_event)
        if review.protocol:
            digest, evidence = validate_experiment(
                context,
                workspace.artifacts,
                plan,
                review.protocol,
                approval.content_sha256,
                bars,
                code.source,
                spec.content,
            )
        else:
            context.milestone(f"Generating signals for {count} bars")
            flags = signals.generate(code.source, bars, spec.content, context.cancel_event)
            context.milestone("Computing strategy and buy-and-hold portfolios")
            result = evaluate(bars, flags, plan.execution, context.check_cancelled)
            context.check_cancelled()
            context.milestone("Writing immutable results")
            digest = workspace.artifacts.put_bytes(RESULTS.dump_json(result)).sha256
    return RunManifest(
        run_id=context.job_id,
        approved_by=approval.actor,
        approved_at=approval.created_at,
        approval_sha256=approval.content_sha256,
        inputs_sha256=hashlib.sha256(canonical_json(plan.model_dump(mode="json"))).hexdigest(),
        results_sha256=digest,
        validation=evidence,
        storage=storage,
        bars=count,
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


def _manifest(job: Job) -> RunManifest:
    if job.state != "succeeded" or job.result is None:
        raise ConflictError("run_not_complete", "No completed results are available.")
    manifest = RunManifest.model_validate(job.result)
    if (
        manifest.run_id != job.id
        or RunReview.model_validate(job.input).digest() != manifest.approval_sha256
        or hashlib.sha256(canonical_json(job.input["plan"])).hexdigest() != manifest.inputs_sha256
    ):
        raise ConflictError("results_changed", "The run failed its integrity check.")
    return manifest


def archive(workspace: Workspace, job: Job) -> Archive:
    return Archive.load(workspace.artifacts, _manifest(job))


def result_body(workspace: Workspace, job: Job) -> bytes | Iterator[bytes]:
    manifest = _manifest(job)
    store = workspace.artifacts
    if manifest.storage:
        indexed = Archive.load(store, manifest)
        if not store.verify(manifest.storage.data_sha256):
            raise ConflictError("results_changed", "The run failed its integrity check.")
        return indexed.chunks()
    if not store.exists(manifest.results_sha256):
        raise ConflictError("results_missing", "The stored results are missing.")
    data = store.read_bytes(manifest.results_sha256)
    if hashlib.sha256(data).hexdigest() != manifest.results_sha256:
        raise ConflictError("results_changed", "The run failed its integrity check.")
    return data


def results(workspace: Workspace, job: Job) -> bytes:
    """Materialize only export-sized results. The full HTTP route streams larger runs."""
    manifest = _manifest(job)
    if manifest.bars > MAX_BARS:
        raise InvalidRequestError("package_too_large", "Export a window of at most 100,000 bars.")
    body = result_body(workspace, job)
    if isinstance(body, bytes):
        return body
    data = b"".join(body)
    if hashlib.sha256(data).hexdigest() != manifest.results_sha256:
        raise ConflictError("results_changed", "The run failed its integrity check.")
    return data


def agent_metrics(workspace: Workspace, job: Job) -> tuple[dict[str, Any], int]:
    """Return authorized metrics, not millions of price-bearing points."""
    manifest = _manifest(job)
    if manifest.storage:
        view = Archive.load(workspace.artifacts, manifest).index.view
        return {
            "results_sha256": manifest.results_sha256,
            "strategy": view.strategy.model_dump(mode="json", include={"metrics"})["metrics"],
            "benchmark": view.benchmark.model_dump(mode="json", include={"metrics"})["metrics"],
            "warning_codes": view.strategy.warning_codes,
        }, view.strategy.counts["warnings"]
    result = json.loads(results(workspace, job))
    warnings = result["strategy"]["warnings"]
    return {
        "results_sha256": manifest.results_sha256,
        "strategy": result["strategy"]["metrics"],
        "benchmark": result["benchmark"]["metrics"],
        "warning_codes": sorted({item["code"] for item in warnings}),
    }, len(warnings)


def validation(workspace: Workspace, job: Job) -> ValidationReport:
    if job.state != "succeeded" or job.result is None:
        raise ConflictError("run_not_complete", "No completed results are available.")
    manifest = RunManifest.model_validate(job.result)
    review = RunReview.model_validate(job.input)
    evidence = manifest.validation
    if not evidence or not review.protocol:
        raise ConflictError("validation_not_run", "This attempt has no validation protocol.")
    invalid = ConflictError("validation_changed", "Stored validation evidence is invalid.")
    if not workspace.artifacts.verify(evidence.report_sha256):
        raise invalid
    report = check_validation(workspace.artifacts.read_bytes(evidence.report_sha256), manifest)
    if report is None or manifest.run_id != job.id or report.approval_sha256 != review.digest():
        raise invalid
    return report


def scenario_results(workspace: Workspace, job: Job, scenario: Scenario) -> bytes:
    report = validation(workspace, job)
    for row in report.outcomes:
        if row.scenario == scenario and workspace.artifacts.verify(row.results_sha256):
            return workspace.artifacts.read_bytes(row.results_sha256)
    raise ConflictError("scenario_changed", "The scenario failed its integrity check.")


def referenced_artifacts(session: Session) -> set[str]:
    manifests = session.scalars(
        select(Job.result).where(Job.type == BACKTEST, Job.state == "succeeded")
    )
    keep: set[str] = set()
    for manifest in manifests:
        if manifest:
            if storage := manifest.get("storage"):
                keep.update((storage["index_sha256"], storage["data_sha256"]))
            else:
                keep.add(manifest["results_sha256"])
            if validation := manifest.get("validation"):
                keep.add(validation["report_sha256"])
                keep.update(validation["portfolios"].values())
    return keep
