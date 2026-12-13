"""Export exactly one successful, reviewed run, never a workspace directory."""

from __future__ import annotations

from importlib.resources import files

from sqlalchemy import select
from sqlalchemy.orm import Session

from quantcompile.application import datasets, runs, strategies
from quantcompile.backtesting.models import RESULTS
from quantcompile.backtesting.plans import RunManifest, RunReview
from quantcompile.datasets.reader import read_bars
from quantcompile.errors import ConflictError, InvalidRequestError
from quantcompile.persistence.models import Approval, Job, Specification, SpecificationRevision
from quantcompile.research import report
from quantcompile.research.archive import ExportOptions, can_include, pack
from quantcompile.research.bindings import check_inputs, check_validation
from quantcompile.workspace import Workspace
from quantcompile_contracts.specification import canonical_json


def build(workspace: Workspace, session: Session, job: Job, options: ExportOptions) -> bytes:
    results = RESULTS.validate_json(runs.results(workspace, job))
    review = RunReview.model_validate(job.input)
    plan = review.plan
    manifest = RunManifest.model_validate(job.result)
    if options.results_sha256 != manifest.results_sha256 or plan.project_id != job.project_id:
        raise ConflictError("stale_export", "Review the selected run before exporting.")
    runs.verify_sources(workspace, plan.paper_sha256, plan.csv_sha256)
    if options.include_dataset and plan.dataset.source_format == "parquet":
        raise InvalidRequestError("dataset_omitted", "Parquet inputs are replayed separately.")
    if options.include_dataset and not (
        options.redistribution_confirmed and can_include(plan.dataset, plan.csv_sha256)
    ):
        raise InvalidRequestError(
            "redistribution_required",
            "Confirm redistribution rights for public domain, CC0 or the bundled MIT example. "
            "Otherwise export without bars.",
        )
    code = strategies.get_version(session, plan.project_id, plan.strategy_id)
    revision = session.scalar(
        select(SpecificationRevision)
        .join(Specification)
        .where(
            SpecificationRevision.id == plan.specification_revision_id,
            Specification.project_id == plan.project_id,
        )
    )
    # A later approval may supersede a revision. Verify the historical decision, not currency.
    if not revision or revision.id != code.specification_revision_id:
        raise ConflictError("missing_revision", "The reviewed revision is unavailable.")
    for kind, identity, expected in (
        (runs.BACKTEST, job.id, manifest.approval_sha256),
        ("strategy", code.id, plan.strategy_sha256),
        ("specification_revision", revision.id, plan.specification_sha256),
    ):
        found = session.scalar(
            select(Approval.id).where(
                Approval.project_id == plan.project_id,
                Approval.artifact_type == kind,
                Approval.artifact_id == identity,
                Approval.decision == "approved",
                Approval.content_sha256 == expected,
            )
        )
        if not found or (kind == runs.BACKTEST and found != str(review.approval_id)):
            raise ConflictError(
                "missing_approval", "The historical approval could not be verified."
            )
    spec = {
        **revision.content,
        "approval": {**revision.content["approval"], "approved_by": "withheld"},
    }
    check_inputs(review, manifest, spec, code.source)
    dataset = datasets.get_version(session, plan.project_id, plan.dataset_id)
    if (dataset.csv_sha256, dataset.parquet_sha256, dataset.report_sha256) != (
        plan.csv_sha256,
        plan.parquet_sha256,
        plan.report_sha256,
    ):
        raise ConflictError("dataset_changed", "The dataset no longer matches the reviewed plan.")
    quality = datasets.read_report(workspace.artifacts, dataset)
    raw = canonical_json({"status": "not_run"})
    if evidence := manifest.validation:
        if not all(
            workspace.artifacts.verify(key)
            for key in (evidence.report_sha256, *evidence.portfolios.values())
        ):
            raise ConflictError("scenario_changed", "A validation artifact could not be verified.")
        raw = workspace.artifacts.read_bytes(evidence.report_sha256)
    validation = check_validation(raw, manifest)
    members = {
        "README.md": report.GUIDE.encode(),
        "LICENSE.txt": files("quantcompile.research").joinpath("LICENSE.txt").read_bytes(),
        "report.md": report.render(
            review, spec, quality, results, validation, options.include_dataset
        ),
        "specification.json": canonical_json(spec),
        "strategy.py": code.source.encode(),
        "validation.json": raw,
        "run-config.json": canonical_json(review.model_dump(mode="json")),
        "dataset-manifest.json": canonical_json(
            {
                "included": options.include_dataset,
                "declaration": plan.dataset.model_dump(mode="json"),
                "csv_sha256": plan.csv_sha256,
                "parquet_sha256": plan.parquet_sha256,
                "report_sha256": plan.report_sha256,
                "coverage": quality.model_dump(mode="json", exclude={"preview", "gaps"}),
            }
        ),
        "environment.lock": canonical_json(
            {
                "versions": manifest.versions,
                "engine": plan.engine,
                "runtime": plan.runtime,
                "worker_image": plan.worker_image,
            }
        ),
        **report.result_files(results),
    }
    if options.include_dataset:
        if not workspace.artifacts.exists(plan.parquet_sha256):
            raise ConflictError("dataset_missing", "The normalized dataset is missing.")
        bars = read_bars(workspace.artifacts.path(plan.parquet_sha256), plan.parquet_sha256)
        members["dataset.csv"] = report.normalized_csv(bars)
    return pack(members, manifest)
