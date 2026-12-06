"""Research project lifecycle: create, list, rename, archive and delete."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from quantcompile.errors import InvalidRequestError, NotFoundError
from quantcompile.persistence.models import Project
from quantcompile.persistence.types import utc_now

MAX_NAME_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 4000


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise InvalidRequestError("invalid_name", "the project name cannot be empty")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidRequestError(
            "invalid_name", f"the project name is longer than {MAX_NAME_LENGTH} characters"
        )
    return cleaned


def _clean_description(description: str) -> str:
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise InvalidRequestError(
            "invalid_description",
            f"the description is longer than {MAX_DESCRIPTION_LENGTH} characters",
        )
    return description.strip()


def get_project(session: Session, project_id: str) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise NotFoundError(
            "project_not_found", "the project does not exist", {"project_id": project_id}
        )
    return project


def list_projects(
    session: Session, *, include_archived: bool, limit: int, offset: int
) -> tuple[Sequence[Project], int]:
    query = select(Project)
    if not include_archived:
        query = query.where(Project.archived.is_(False))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = session.scalars(
        query.order_by(Project.updated_at.desc(), Project.id).limit(limit).offset(offset)
    ).all()
    return items, total


def create_project(session: Session, *, name: str, description: str = "") -> Project:
    now = utc_now()
    project = Project(
        name=_clean_name(name),
        description=_clean_description(description),
        created_at=now,
        updated_at=now,
    )
    session.add(project)
    session.flush()
    return project


def update_project(
    session: Session,
    project_id: str,
    *,
    name: str | None = None,
    description: str | None = None,
    archived: bool | None = None,
) -> Project:
    project = get_project(session, project_id)
    if name is not None:
        project.name = _clean_name(name)
    if description is not None:
        project.description = _clean_description(description)
    if archived is not None:
        project.archived = archived
    project.updated_at = utc_now()
    session.flush()
    return project


def delete_project(session: Session, project_id: str, *, confirm_name: str) -> None:
    """Delete a project and its metadata. The caller must repeat the exact project name.

    Content-addressed blobs that nothing references any more are removed by the artifact
    reconciliation at the next start-up.
    """
    project = get_project(session, project_id)
    if confirm_name != project.name:
        raise InvalidRequestError(
            "confirmation_mismatch",
            "type the exact project name to confirm deletion",
            {"project_id": project_id},
        )
    session.delete(project)
    session.flush()
