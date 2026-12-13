"""Manual paper analyses: immutable revisions, evidence verification and approval."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final, Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from quantcompile.application.papers import get_paper
from quantcompile.errors import ConflictError, InvalidRequestError, NotFoundError
from quantcompile.persistence.models import Analysis, Approval, Paper, PaperPage
from quantcompile.persistence.types import utc_now
from quantcompile_contracts import analysis as contract
from quantcompile_contracts.evidence import PageText, check_evidence
from quantcompile_contracts.specification import Issue, canonical_json

MAX_DOCUMENT_BYTES: Final = 1024 * 1024


def check_paper_evidence(
    session: Session, paper: Paper, locations: Sequence[tuple[str, Mapping[str, Any]]]
) -> list[Issue]:
    if not locations:
        return []
    count = paper.page_count or 0
    cited = {item["page"] for _, item in locations if 1 <= item["page"] <= count}
    rows = session.execute(
        select(PaperPage.number, PaperPage.label, PaperPage.text).where(
            PaperPage.paper_id == paper.id, PaperPage.number.in_(cited)
        )
    )
    pages = {number: PageText(number, label, text) for number, label, text in rows}
    return check_evidence(locations, pages, page_count=count)


def require_document_size(content: Any) -> bytes:
    try:
        encoded = canonical_json(content)
    except ValueError as exc:
        raise InvalidRequestError("invalid_json", "NaN and Infinity are not valid JSON") from exc
    if len(encoded) > MAX_DOCUMENT_BYTES:
        raise InvalidRequestError(
            "document_too_large", f"documents are limited to {MAX_DOCUMENT_BYTES} bytes"
        )
    return encoded


def extraction_issues(session: Session, paper: Paper) -> list[Issue]:
    if paper.page_count is None:
        return [
            Issue(
                "paper_not_extracted",
                "/",
                "the paper has no extracted text, so evidence cannot be verified",
            )
        ]
    return []


def check_analysis(session: Session, paper: Paper, content: Any) -> list[Issue]:
    issues = contract.validate(content)
    if issues:
        return issues
    issues = extraction_issues(session, paper)
    if issues:
        return issues
    return check_paper_evidence(session, paper, contract.evidence_locations(content))


def get_analysis(session: Session, analysis_id: str) -> Analysis:
    analysis = session.get(Analysis, analysis_id)
    if analysis is None:
        raise NotFoundError(
            "analysis_not_found", "the analysis does not exist", {"analysis_id": analysis_id}
        )
    return analysis


def list_analyses(session: Session, paper_id: str) -> Sequence[Analysis]:
    get_paper(session, paper_id)
    return session.scalars(
        select(Analysis).where(Analysis.paper_id == paper_id).order_by(Analysis.revision.desc())
    ).all()


def save_analysis(
    session: Session,
    paper_id: str,
    content: Any,
    base_revision: int | None,
    *,
    origin: Literal["manual", "agent"] = "manual",
) -> Analysis:
    """Store ``content`` as the next revision; ``base_revision`` must be the latest one."""
    paper = get_paper(session, paper_id)
    require_document_size(content)
    latest = session.scalar(
        select(func.max(Analysis.revision)).where(Analysis.paper_id == paper_id)
    )
    if base_revision != latest:
        raise ConflictError(
            "stale_revision",
            "the analysis changed since you opened it; reload before saving",
            {"latest_revision": latest},
        )
    issues = check_analysis(session, paper, content)
    analysis = Analysis(
        project_id=paper.project_id,
        paper_id=paper.id,
        revision=(latest or 0) + 1,
        schema_version=1,
        origin=origin,
        content=content,
        content_sha256=contract.content_sha256(content) if isinstance(content, dict) else "",
        issue_count=len(issues),
        status="draft",
        created_at=utc_now(),
    )
    session.add(analysis)
    session.flush()
    return analysis


def approve_analysis(
    session: Session, analysis_id: str, *, content_sha256: str, approved_by: str
) -> Analysis:
    analysis = get_analysis(session, analysis_id)
    if analysis.content_sha256 != content_sha256:
        raise ConflictError(
            "stale_approval", "the approval does not match this revision's content hash"
        )
    if analysis.status != "draft":
        raise ConflictError("already_decided", f"this revision is already {analysis.status}")
    issues = check_analysis(session, get_paper(session, analysis.paper_id), analysis.content)
    if issues:
        raise InvalidRequestError(
            "not_approvable",
            "resolve every issue before approving",
            {"issues": [issue_dict(issue) for issue in issues]},
        )
    now = utc_now()
    session.execute(
        update(Analysis)
        .where(Analysis.paper_id == analysis.paper_id, Analysis.status == "approved")
        .values(status="superseded")
    )
    analysis.status, analysis.approved_by, analysis.approved_at = "approved", approved_by, now
    session.add(
        Approval(
            project_id=analysis.project_id,
            artifact_type="analysis",
            artifact_id=analysis.id,
            content_sha256=analysis.content_sha256,
            decision="approved",
            actor=approved_by,
            created_at=now,
        )
    )
    session.flush()
    return analysis


def issue_dict(issue: Issue) -> dict[str, str]:
    return {"code": issue.code, "path": issue.path, "message": issue.message}
