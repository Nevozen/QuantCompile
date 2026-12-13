"""Research projects."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import projects, sample

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("")
def list_projects(
    session: SessionDep,
    include_archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> schemas.ProjectList:
    items, total = projects.list_projects(
        session, include_archived=include_archived, limit=limit, offset=offset
    )
    return schemas.ProjectList(
        items=[schemas.Project.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(body: schemas.ProjectCreate, session: SessionDep) -> schemas.Project:
    project = projects.create_project(session, name=body.name, description=body.description)
    return schemas.Project.model_validate(project)


@router.get("/{project_id}")
def read_project(project_id: str, session: SessionDep) -> schemas.Project:
    return schemas.Project.model_validate(projects.get_project(session, project_id))


@router.patch("/{project_id}")
def update_project(
    project_id: str, body: schemas.ProjectUpdate, session: SessionDep
) -> schemas.Project:
    project = projects.update_project(
        session,
        project_id,
        name=body.name,
        description=body.description,
        archived=body.archived,
    )
    return schemas.Project.model_validate(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    session: SessionDep,
    confirm_name: Annotated[str, Query(description="The exact project name.")],
) -> Response:
    projects.delete_project(session, project_id, confirm_name=confirm_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sample", status_code=status.HTTP_201_CREATED)
def create_sample_project(workspace: WorkspaceDep) -> schemas.Project:
    """Create the offline example: synthetic paper, extracted pages, daily bars and draft spec."""
    project_id = sample.create_sample_project(workspace)
    with workspace.sessions() as session:
        return schemas.Project.model_validate(projects.get_project(session, project_id))
