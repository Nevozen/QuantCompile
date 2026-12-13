"""Checks shared by the local exporter and the offline verifier."""

from __future__ import annotations

from typing import Any

from quantcompile.application.strategies import binding_digest
from quantcompile.backtesting.models import ENGINE
from quantcompile.backtesting.plans import RunManifest, RunReview, execution
from quantcompile.errors import ConflictError
from quantcompile.research.archive import digest
from quantcompile.strategies import docker, signals
from quantcompile.validation.models import ValidationReport
from quantcompile_contracts import specification
from quantcompile_contracts.specification import canonical_json


def check_inputs(
    review: RunReview, manifest: RunManifest, spec: dict[str, Any], source: str
) -> None:
    plan = review.plan
    expected_runtime = "builtin_sma" if source == signals.SMA_SOURCE else "docker"
    if (
        review.digest() != manifest.approval_sha256
        or digest(canonical_json(plan.model_dump(mode="json"))) != manifest.inputs_sha256
        or (plan.observed_bars is not None and plan.observed_bars != manifest.bars)
        or plan.engine != ENGINE
        or plan.runtime != expected_runtime
        or plan.worker_image != (docker.IMAGE if expected_runtime == "docker" else None)
        or digest(source.encode()) != plan.source_sha256
        or specification.validate(spec)
        or specification.approval_blockers(spec)
        or spec["approval"]["status"] != "approved"
        or spec["approval"]["content_sha256"] != plan.specification_sha256
        or specification.content_sha256(spec) != plan.specification_sha256
        or spec["source"]["pdf_sha256"] != plan.paper_sha256
        or binding_digest(source, plan.runtime, plan.strategy_version, plan.specification_sha256)
        != plan.strategy_sha256
        or execution(spec, plan.dataset, plan.request()) != (plan.execution, plan.overrides)
        or bool(review.protocol) != bool(manifest.validation)
    ):
        raise ConflictError("package_mismatch", "Run inputs do not match the reviewed content.")


def check_validation(raw: bytes, manifest: RunManifest) -> ValidationReport | None:
    evidence = manifest.validation
    invalid = ConflictError("validation_mismatch", "The validation manifest is inconsistent.")
    if not evidence:
        if raw != canonical_json({"status": "not_run"}):
            raise invalid
        return None
    if digest(raw) != evidence.report_sha256:
        raise invalid
    report = ValidationReport.model_validate_json(raw)
    if (
        report.approval_sha256 != manifest.approval_sha256
        or report.full_results_sha256 != manifest.results_sha256
        or [row.scenario for row in report.outcomes]
        != ["development", "holdout", "frictionless", "stress"]
        or {row.scenario: row.results_sha256 for row in report.outcomes} != evidence.portfolios
    ):
        raise invalid
    return report
