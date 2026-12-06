"""Strategy specifications and their revisions."""

from __future__ import annotations

from fastapi import APIRouter, status
from sqlalchemy.orm import Session

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep
from quantcompile.application import specifications as service
from quantcompile.application.analyses import issue_dict
from quantcompile.persistence.models import Specification, SpecificationRevision
from quantcompile_contracts.specification import Issue

router = APIRouter(tags=["specifications"])


def _issues(issues: list[Issue]) -> list[schemas.Issue]:
    return [schemas.Issue(**issue_dict(issue)) for issue in issues]


def _summary(session: Session, specification: Specification) -> schemas.Specification:
    rows = service.revisions(session, specification.id)
    approved = next((row.revision for row in rows if row.status == "approved"), None)
    return schemas.Specification(
        id=specification.id,
        project_id=specification.project_id,
        paper_id=specification.paper_id,
        name=specification.name,
        created_at=specification.created_at,
        updated_at=specification.updated_at,
        latest_revision=rows[0].revision,
        approved_revision=approved,
        revisions=[schemas.SpecificationRevisionSummary.model_validate(row) for row in rows],
    )


def _full(session: Session, row: SpecificationRevision) -> schemas.SpecificationRevision:
    specification = service.get_specification(session, row.specification_id)
    paper = service.linked_paper(session, specification)
    assessment = service.assess(session, row.content, paper)
    blockers = [] if row.status != "draft" else assessment.blockers
    return schemas.SpecificationRevision(
        **schemas.SpecificationRevisionSummary.model_validate(row).model_dump(),
        content=row.content,
        issues=_issues(assessment.issues),
        approval_blockers=_issues(blockers),
    )


@router.get("/projects/{project_id}/specifications")
def list_specifications(project_id: str, session: SessionDep) -> schemas.SpecificationList:
    return schemas.SpecificationList(
        items=[_summary(session, item) for item in service.list_specifications(session, project_id)]
    )


@router.post("/projects/{project_id}/specifications", status_code=status.HTTP_201_CREATED)
def create_specification(
    project_id: str, body: schemas.SpecificationCreate, session: SessionDep
) -> schemas.Specification:
    """Create a specification for a paper; revision 1 is the given text or a template."""
    specification = service.create_specification(
        session, project_id, name=body.name, paper_id=body.paper_id, text=body.content_text
    )
    return _summary(session, specification)


@router.get("/specifications/{specification_id}")
def read_specification(specification_id: str, session: SessionDep) -> schemas.Specification:
    return _summary(session, service.get_specification(session, specification_id))


@router.post("/specifications/{specification_id}/revisions", status_code=status.HTTP_201_CREATED)
def create_revision(
    specification_id: str, body: schemas.RevisionCreate, session: SessionDep
) -> schemas.SpecificationRevision:
    """Save the edited document as a new revision; earlier revisions never change."""
    row = service.save_revision(
        session, specification_id, text=body.content_text, base_revision=body.base_revision
    )
    return _full(session, row)


@router.get("/specifications/{specification_id}/revisions/{revision}")
def read_revision(
    specification_id: str, revision: int, session: SessionDep
) -> schemas.SpecificationRevision:
    return _full(session, service.get_revision(session, specification_id, revision))


@router.post("/specifications/{specification_id}/revisions/{revision}/approve")
def approve_revision(
    specification_id: str, revision: int, body: schemas.ApprovalRequest, session: SessionDep
) -> schemas.SpecificationRevision:
    """Approve exactly the revision whose content hash is given."""
    row = service.approve_revision(
        session,
        specification_id,
        revision,
        content_sha256=body.content_sha256,
        approved_by=body.approved_by,
    )
    return _full(session, row)


@router.post("/specifications/validate")
def validate_document(
    body: schemas.ValidationRequest, session: SessionDep
) -> schemas.ValidationResult:
    """Check editor text without saving it."""
    content = service.parse_text(body.content_text)
    paper = None
    if body.specification_id is not None:
        specification = service.get_specification(session, body.specification_id)
        content = service.prepare_for(specification, content)
        paper = service.linked_paper(session, specification)
    assessment = service.assess(session, content, paper)
    return schemas.ValidationResult(
        issues=_issues(assessment.issues),
        approval_blockers=_issues(assessment.blockers),
        content_sha256=service.content_hash(content) or None,
    )
