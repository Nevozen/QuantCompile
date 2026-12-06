"""Persistent jobs: status, cancellation and retry."""

from __future__ import annotations

from fastapi import APIRouter, status

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}")
def read_job(job_id: str, session: SessionDep, workspace: WorkspaceDep) -> schemas.Job:
    return schemas.Job.model_validate(workspace.jobs.get(session, job_id))


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, workspace: WorkspaceDep) -> schemas.Job:
    return schemas.Job.model_validate(workspace.jobs.cancel(job_id))


@router.post("/{job_id}/retry", status_code=status.HTTP_201_CREATED)
def retry_job(job_id: str, workspace: WorkspaceDep) -> schemas.Job:
    with workspace.sessions.begin() as session:
        job = workspace.jobs.retry(session, job_id)
    workspace.jobs.notify()
    return schemas.Job.model_validate(job)
