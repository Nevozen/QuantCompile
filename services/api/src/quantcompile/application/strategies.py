"""Stage and review signal code. Saving or approving code never executes it."""

from __future__ import annotations

import difflib
import hashlib
import unicodedata
from collections.abc import Sequence
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quantcompile.application import specifications
from quantcompile.application.projects import get_project
from quantcompile.errors import ConflictError, InvalidRequestError, NotFoundError
from quantcompile.persistence.models import Approval, SpecificationRevision, StrategyVersion
from quantcompile.persistence.types import utc_now
from quantcompile.strategies import docker
from quantcompile.strategies.signals import SMA_SOURCE
from quantcompile_contracts.specification import canonical_json, content_sha256


def approved_spec(session: Session, project_id: str, revision_id: str) -> SpecificationRevision:
    row = session.get(SpecificationRevision, revision_id)
    if row is None:
        raise NotFoundError("revision_not_found", "No such specification revision.")
    spec = specifications.get_specification(session, row.specification_id)
    if spec.project_id != project_id:
        raise NotFoundError("revision_not_found", "No such specification revision.")
    if (
        row.status != "approved"
        or row.content_sha256 != content_sha256(row.content)
        or row.content["approval"]["status"] != "approved"
        or specifications.assess(
            session, row.content, specifications.linked_paper(session, spec)
        ).blockers
    ):
        raise ConflictError(
            "spec_not_approved", "Choose an approved, current specification with its linked paper."
        )
    return row


def _check_sma(spec: dict[str, Any]) -> None:
    params = spec["parameters"]
    fast = params.get("fast_window", {}).get("value")
    slow = params.get("slow_window", {}).get("value")
    if (
        type(fast) is not int
        or type(slow) is not int
        or not 1 <= fast < slow <= spec["warmup_bars"]
        or "close" not in spec["data_requirements"]["fields"]
    ):
        raise InvalidRequestError(
            "incompatible_sma",
            "The example needs close prices and integer 1 <= fast_window < slow_window <= warmup.",
        )


def binding_digest(source: str, runtime: str, version: int, spec_sha256: str) -> str:
    return hashlib.sha256(
        canonical_json(
            {
                "contract": "signals-v1",
                "spec_sha256": spec_sha256,
                "version": version,
                "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                "runtime": runtime,
                "image": docker.IMAGE if runtime == "docker" else None,
                "launcher": hashlib.sha256(docker.LAUNCHER.encode()).hexdigest()
                if runtime == "docker"
                else None,
            }
        )
    ).hexdigest()


def _binding(row: StrategyVersion, revision: SpecificationRevision) -> str:
    return binding_digest(row.source, row.runtime, row.version, revision.content_sha256)


def list_versions(session: Session, project_id: str) -> Sequence[StrategyVersion]:
    get_project(session, project_id)
    return session.scalars(
        select(StrategyVersion)
        .where(StrategyVersion.project_id == project_id)
        .order_by(StrategyVersion.version.desc(), StrategyVersion.created_at.desc())
    ).all()


def get_version(session: Session, project_id: str, strategy_id: str) -> StrategyVersion:
    version = session.get(StrategyVersion, strategy_id)
    if version is None or version.project_id != project_id:
        raise NotFoundError("strategy_not_found", "No such strategy in this project.")
    return version


def diff(session: Session, row: StrategyVersion) -> str:
    if row.version == 1:
        return ""
    previous = session.scalar(
        select(StrategyVersion.source).where(
            StrategyVersion.specification_revision_id == row.specification_revision_id,
            StrategyVersion.version == row.version - 1,
        )
    )
    return "\n".join(
        difflib.unified_diff(
            (previous or "").split("\n"),
            row.source.split("\n"),
            fromfile=f"v{row.version - 1}",
            tofile=f"v{row.version}",
            lineterm="",
        )
    )


def validate_source(source: str, revision: SpecificationRevision) -> str:
    source = source.replace("\r\n", "\n")
    if (
        not source.strip()
        or len(source.encode()) > 65536
        or source.count("\n") > 1500
        or any(c not in "\n\t" and unicodedata.category(c) in {"Cc", "Cf"} for c in source)
    ):
        raise InvalidRequestError(
            "invalid_source", "Use non-empty Python (max 64 KiB, 1,500 lines, no hidden controls)."
        )
    if source == SMA_SOURCE:
        _check_sma(revision.content)
    return source


def stage(
    session: Session,
    project_id: str,
    revision_id: str,
    source: str,
    base_version: int,
    *,
    origin: Literal["manual", "agent"] = "manual",
) -> StrategyVersion:
    revision = approved_spec(session, project_id, revision_id)
    source = validate_source(source, revision)
    latest = session.scalar(
        select(func.max(StrategyVersion.version)).where(
            StrategyVersion.specification_revision_id == revision_id
        )
    )
    stale = ConflictError("stale_version", "The strategy changed. Reload before saving.")
    if (latest or 0) != base_version:
        raise stale
    row = StrategyVersion(
        project_id=project_id,
        specification_revision_id=revision_id,
        version=base_version + 1,
        source=source,
        source_sha256=hashlib.sha256(source.encode()).hexdigest(),
        runtime="builtin_sma" if source == SMA_SOURCE else "docker",
        origin=origin,
    )
    row.content_sha256 = _binding(row, revision)
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise stale from exc
    return row


def verify(session: Session, row: StrategyVersion) -> SpecificationRevision:
    spec = approved_spec(session, row.project_id, row.specification_revision_id)
    if (
        _binding(row, spec) != row.content_sha256
        or hashlib.sha256(row.source.encode()).hexdigest() != row.source_sha256
        or (row.runtime == "builtin_sma") != (row.source == SMA_SOURCE)
    ):
        raise ConflictError(
            "strategy_changed", "Code, specification or runtime changed. Review a new version."
        )
    return spec


def decide(
    session: Session,
    row: StrategyVersion,
    digest: str,
    reviewer: str,
    decision: Literal["approved", "rejected"],
) -> StrategyVersion:
    if row.content_sha256 != digest:
        raise ConflictError("stale_approval", "This hash does not match the reviewed strategy.")
    if not reviewer.strip():
        raise InvalidRequestError("reviewer_required", "Enter the reviewer's name.")
    now = utc_now()
    changed = session.scalar(
        update(StrategyVersion)
        .where(StrategyVersion.id == row.id, StrategyVersion.status == "draft")
        .values(status=decision, decided_at=now, decided_by=reviewer.strip())
        .returning(StrategyVersion.id)
    )
    if not changed:
        raise ConflictError("already_decided", "This strategy is no longer a draft.")
    if decision == "approved":
        verify(session, row)
        session.execute(
            update(StrategyVersion)
            .where(
                StrategyVersion.specification_revision_id == row.specification_revision_id,
                StrategyVersion.id != row.id,
                StrategyVersion.status == "approved",
            )
            .values(status="superseded")
        )
    session.add(
        Approval(
            project_id=row.project_id,
            artifact_type="strategy",
            artifact_id=row.id,
            content_sha256=digest,
            decision=decision,
            actor=reviewer.strip(),
            created_at=now,
        )
    )
    session.flush()
    session.refresh(row)
    return row
