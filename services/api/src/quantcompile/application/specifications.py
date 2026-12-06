"""Strategy specifications: immutable revisions linked to a paper, approval bound to a hash."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from quantcompile.application.analyses import (
    extraction_issues,
    issue_dict,
    paper_pages,
    require_document_size,
)
from quantcompile.application.papers import get_paper
from quantcompile.application.projects import get_project
from quantcompile.errors import ConflictError, InvalidRequestError, NotFoundError
from quantcompile.persistence.models import Approval, Paper, Specification, SpecificationRevision
from quantcompile.persistence.types import utc_now
from quantcompile_contracts import specification as contract
from quantcompile_contracts.evidence import check_evidence
from quantcompile_contracts.specification import Issue

MAX_TEXT_BYTES: Final = 1024 * 1024
_DRAFT_APPROVAL: Final = {"status": "draft"}


@dataclass(frozen=True, slots=True)
class Assessment:
    issues: list[Issue]
    blockers: list[Issue]


def parse_text(text: str) -> Any:
    """Parse editor text strictly: duplicate keys, NaN and Infinity are rejected."""
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise InvalidRequestError(
            "document_too_large", f"documents are limited to {MAX_TEXT_BYTES} bytes"
        )
    try:
        return contract.parse_specification(text)
    except ValueError as exc:
        raise InvalidRequestError("invalid_json", f"the document is not valid JSON: {exc}") from exc


def template(specification_id: str, name: str, paper: Paper) -> dict[str, Any]:
    """A starting draft. Everything the paper must supply is left empty or unknown on purpose,
    so the validator lists what still has to be filled in instead of inventing values."""
    return {
        "schema_version": 1,
        "spec_id": specification_id,
        "revision": 1,
        "name": name,
        "description": "",
        "research_mode": "replication",
        "source": {"paper_id": paper.id, "title": paper.title[:500], "pdf_sha256": paper.sha256},
        "market": {"asset_class": None, "symbols": [], "timeframe": None, "evidence": []},
        "data_requirements": {"fields": ["open", "close"]},
        "parameters": {
            "position_fraction": {
                "type": "number",
                "value": None,
                "origin": "unknown",
                "evidence": [],
                "unit": "fraction",
                "minimum": 0,
                "maximum": 1,
            },
            "fee_bps": {
                "type": "number",
                "value": None,
                "origin": "unknown",
                "evidence": [],
                "unit": "bps",
                "minimum": 0,
            },
            "slippage_bps": {
                "type": "number",
                "value": None,
                "origin": "unknown",
                "evidence": [],
                "unit": "bps",
                "minimum": 0,
            },
        },
        "features": [],
        "signals": {
            "entry": {"description": "", "uses": [], "evidence": []},
            "exit": {"description": "", "uses": [], "evidence": []},
        },
        "execution": {
            "signal_time": "bar_close",
            "fill_time": "next_bar_open",
            "position_mode": "long_only",
            "leverage": 1,
            "pyramiding": False,
            "conflict_policy": "reject",
            "sizing": {"mode": "fraction_of_cash", "fraction_parameter": "position_fraction"},
            "evidence": [],
        },
        "costs": {"fee_bps_parameter": "fee_bps", "slippage_bps_parameter": "slippage_bps"},
        "warmup_bars": 0,
        "evidence": [],
        "assumptions": [],
        "missing_inputs": [],
        "unsupported_requirements": [],
        "approval": dict(_DRAFT_APPROVAL),
    }


def _paper_issues(session: Session, content: dict[str, Any], paper: Paper | None) -> list[Issue]:
    if paper is None:
        return [Issue("paper_missing", "/source", "the linked paper was deleted")]
    issues = []
    if content["source"]["paper_id"] != paper.id:
        issues.append(Issue("source_mismatch", "/source/paper_id", "must be the linked paper's ID"))
    if content["source"]["pdf_sha256"] != paper.sha256:
        issues.append(
            Issue("source_mismatch", "/source/pdf_sha256", "must be the linked PDF's SHA-256")
        )
    issues.extend(extraction_issues(session, paper))
    if paper.page_count is not None:
        locations = [(f"/evidence/{index}", item) for index, item in enumerate(content["evidence"])]
        issues.extend(check_evidence(locations, paper_pages(session, paper)))
    return issues


def assess(session: Session, content: Any, paper: Paper | None) -> Assessment:
    """All issues, and everything that blocks approval (issues included)."""
    issues = contract.validate(content)
    if issues or not isinstance(content, dict):
        return Assessment(issues, issues)
    issues = issues + _paper_issues(session, content, paper)
    probe = {**content, "approval": dict(_DRAFT_APPROVAL)}
    return Assessment(issues, issues + contract.approval_blockers(probe))


def content_hash(content: Any) -> str:
    return contract.content_sha256(content) if isinstance(content, dict) else ""


def _prepare(specification: Specification, revision: int, content: Any) -> Any:
    """Set the fields QuantCompile manages: identity, revision number and a draft approval."""
    if isinstance(content, dict):
        content = {
            **content,
            "spec_id": specification.id,
            "revision": revision,
            "approval": dict(_DRAFT_APPROVAL),
        }
    require_document_size(content)
    return content


def prepare_for(specification: Specification, content: Any) -> Any:
    """Apply the managed fields as the next save would, for validation without saving."""
    if isinstance(content, dict):
        return {**content, "spec_id": specification.id, "approval": dict(_DRAFT_APPROVAL)}
    return content


def get_specification(session: Session, specification_id: str) -> Specification:
    specification = session.get(Specification, specification_id)
    if specification is None:
        raise NotFoundError(
            "specification_not_found",
            "the specification does not exist",
            {"specification_id": specification_id},
        )
    return specification


def list_specifications(session: Session, project_id: str) -> Sequence[Specification]:
    get_project(session, project_id)
    return session.scalars(
        select(Specification)
        .where(Specification.project_id == project_id)
        .order_by(Specification.updated_at.desc())
    ).all()


def revisions(session: Session, specification_id: str) -> Sequence[SpecificationRevision]:
    return session.scalars(
        select(SpecificationRevision)
        .where(SpecificationRevision.specification_id == specification_id)
        .order_by(SpecificationRevision.revision.desc())
    ).all()


def get_revision(session: Session, specification_id: str, revision: int) -> SpecificationRevision:
    get_specification(session, specification_id)
    row = session.scalar(
        select(SpecificationRevision).where(
            SpecificationRevision.specification_id == specification_id,
            SpecificationRevision.revision == revision,
        )
    )
    if row is None:
        raise NotFoundError(
            "revision_not_found",
            f"revision {revision} does not exist",
            {"specification_id": specification_id, "revision": revision},
        )
    return row


def linked_paper(session: Session, specification: Specification) -> Paper | None:
    return session.get(Paper, specification.paper_id) if specification.paper_id else None


def _add_revision(
    session: Session, specification: Specification, revision: int, content: Any
) -> SpecificationRevision:
    content = _prepare(specification, revision, content)
    assessment = assess(session, content, linked_paper(session, specification))
    now = utc_now()
    row = SpecificationRevision(
        specification_id=specification.id,
        revision=revision,
        schema_version=content.get("schema_version") if isinstance(content, dict) else None,
        content=content,
        content_sha256=content_hash(content),
        issue_count=len(assessment.issues),
        status="draft",
        created_at=now,
    )
    if not isinstance(row.schema_version, int) or isinstance(row.schema_version, bool):
        row.schema_version = None
    specification.updated_at = now
    session.add(row)
    session.flush()
    return row


def create_specification(
    session: Session, project_id: str, *, name: str, paper_id: str, text: str | None
) -> Specification:
    get_project(session, project_id)
    paper = get_paper(session, paper_id)
    if paper.project_id != project_id:
        raise InvalidRequestError("paper_not_in_project", "the paper belongs to another project")
    cleaned = " ".join(name.split())
    if not cleaned:
        raise InvalidRequestError("invalid_name", "the specification name cannot be empty")
    now = utc_now()
    specification = Specification(
        project_id=project_id, paper_id=paper.id, name=cleaned, created_at=now, updated_at=now
    )
    session.add(specification)
    session.flush()
    content = parse_text(text) if text is not None else template(specification.id, cleaned, paper)
    _add_revision(session, specification, 1, content)
    return specification


def save_revision(
    session: Session, specification_id: str, *, text: str, base_revision: int
) -> SpecificationRevision:
    specification = get_specification(session, specification_id)
    latest = session.scalar(
        select(func.max(SpecificationRevision.revision)).where(
            SpecificationRevision.specification_id == specification_id
        )
    )
    if base_revision != latest:
        raise ConflictError(
            "stale_revision",
            "the specification changed since you opened it; reload before saving",
            {"latest_revision": latest},
        )
    return _add_revision(session, specification, (latest or 0) + 1, parse_text(text))


def approve_revision(
    session: Session,
    specification_id: str,
    revision: int,
    *,
    content_sha256: str,
    approved_by: str,
    approved_at: datetime | None = None,
) -> SpecificationRevision:
    specification = get_specification(session, specification_id)
    row = get_revision(session, specification_id, revision)
    if row.content_sha256 != content_sha256:
        raise ConflictError(
            "stale_approval", "the approval does not match this revision's content hash"
        )
    if row.status != "draft":
        raise ConflictError("already_decided", f"revision {revision} is already {row.status}")
    assessment = assess(session, row.content, linked_paper(session, specification))
    if assessment.blockers:
        raise InvalidRequestError(
            "not_approvable",
            "resolve every issue and blocker before approving",
            {"issues": [issue_dict(issue) for issue in assessment.blockers]},
        )
    now = approved_at or utc_now()
    approved = contract.approve(row.content, approved_by=approved_by, approved_at=now)
    session.execute(
        update(SpecificationRevision)
        .where(
            SpecificationRevision.specification_id == specification_id,
            SpecificationRevision.status == "approved",
        )
        .values(status="superseded")
    )
    row.content, row.status, row.approved_by, row.approved_at = (
        approved,
        "approved",
        approved_by,
        now,
    )
    specification.updated_at = now
    session.add(
        Approval(
            project_id=specification.project_id,
            artifact_type="specification_revision",
            artifact_id=row.id,
            content_sha256=row.content_sha256,
            decision="approved",
            actor=approved_by,
            created_at=now,
        )
    )
    session.flush()
    return row
