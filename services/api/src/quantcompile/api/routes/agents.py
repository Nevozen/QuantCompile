"""Project inbox and replayable, sanitized agent activity."""

import shutil
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from quantcompile.agents import bridge, proposals
from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import agents
from quantcompile.application.projects import get_project
from quantcompile.persistence.models import AgentEvent, Approval, Job

router = APIRouter(tags=["agents"])
_BASE = "/projects/{project_id}/agents"


class AgentCapabilities(BaseModel):
    fixture_runtime_found: bool
    fixture_tasks: list[bridge.Task]
    example_sha256: str


class AgentSession(BaseModel):
    job: schemas.Job
    binding: proposals.AgentInput


class AgentList(BaseModel):
    items: list[AgentSession]


class Activity(schemas.Response):
    cursor: int
    session_id: str
    provider: str
    kind: str
    message: str
    created_at: datetime


class ActivityList(BaseModel):
    items: list[Activity]


class Decide(schemas.Request):
    decision: Literal["stage", "dismiss"]
    content_sha256: schemas.Sha256
    reviewer: str = Field(min_length=1, max_length=200)


class Decision(schemas.Response):
    decision: str
    artifact_id: str
    actor: str


class AgentDetail(AgentSession):
    candidate: proposals.Candidate | None
    content_sha256: str | None
    review: Decision | None


def _summary(job: Job) -> AgentSession:
    return AgentSession(job=schemas.Job.model_validate(job), binding=job.input)


@router.get("/providers")
def providers() -> AgentCapabilities:
    return AgentCapabilities(
        fixture_runtime_found=shutil.which("node") is not None and bridge.SCRIPT.is_file(),
        fixture_tasks=["analysis", "specification", "code", "diagnosis", "explanation"],
        example_sha256=agents.example_hash(),
    )


@router.post(_BASE, status_code=status.HTTP_202_ACCEPTED)
def start_session(
    project_id: str, body: proposals.AgentRequest, workspace: WorkspaceDep
) -> AgentSession:
    return _summary(agents.start(workspace, project_id, body))


@router.get(_BASE)
def list_sessions(project_id: str, session: SessionDep, offset: int = Query(0, ge=0)) -> AgentList:
    get_project(session, project_id)
    jobs = session.scalars(
        select(Job)
        .where(Job.project_id == project_id, Job.type == proposals.AGENT_JOB)
        .order_by(Job.created_at.desc(), Job.id)
        .limit(25)
        .offset(offset)
    )
    return AgentList(items=[_summary(job) for job in jobs])


@router.get(_BASE + "/events")
def activity(
    project_id: str,
    session: SessionDep,
    after: int = Query(0, ge=0),
    session_id: str | None = None,
) -> ActivityList:
    get_project(session, project_id)
    query = select(AgentEvent).where(AgentEvent.project_id == project_id, AgentEvent.cursor > after)
    if session_id:
        query = query.where(AgentEvent.session_id == session_id)
    events = session.scalars(query.order_by(AgentEvent.cursor).limit(100))
    return ActivityList(items=[Activity.model_validate(row) for row in events])


@router.get(_BASE + "/{session_id}")
def read_session(project_id: str, session_id: str, session: SessionDep) -> AgentDetail:
    job = proposals.get(session, project_id, session_id)
    review = session.get(Approval, job.id)
    return AgentDetail(
        job=schemas.Job.model_validate(job),
        binding=job.input,
        candidate=job.result if job.state == "succeeded" else None,
        content_sha256=proposals.digest(job) if job.state == "succeeded" else None,
        review=Decision.model_validate(review) if review else None,
    )


@router.post(_BASE + "/{session_id}/review")
def review_candidate(
    project_id: str, session_id: str, body: Decide, session: SessionDep
) -> Decision:
    job = proposals.get(session, project_id, session_id)
    review = proposals.decide(
        session, project_id, job, body.reviewer, body.decision, body.content_sha256
    )
    agents.audit(session, project_id, job.id, job.input["provider"], "decision", body.decision)
    return Decision.model_validate(review)
