"""Preview, authorize and inspect immutable backtest attempts."""

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import runs
from quantcompile.backtesting.models import Results
from quantcompile.backtesting.plans import RunApproval, RunManifest, RunPlan, RunPreview, RunRequest
from quantcompile.persistence.models import Job

router = APIRouter(prefix="/projects/{project_id}/runs", tags=["backtests"])


class Backtest(BaseModel):
    job: schemas.Job
    plan: RunPlan
    manifest: RunManifest | None


class Backtests(BaseModel):
    items: list[Backtest]
    total: int


def _view(job: Job) -> Backtest:
    return Backtest(
        job=schemas.Job.model_validate(job),
        plan=job.input["plan"],
        manifest=job.result if job.state == "succeeded" else None,
    )


@router.post("/preview")
def preview_backtest(
    project_id: str, body: RunRequest, session: SessionDep, workspace: WorkspaceDep
) -> RunPreview:
    return runs.preview(runs.prepare(session, workspace, project_id, body))


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def approve_backtest(project_id: str, body: RunApproval, workspace: WorkspaceDep) -> Backtest:
    return _view(runs.enqueue(workspace, project_id, body))


@router.get("")
def list_backtests(
    project_id: str,
    session: SessionDep,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Backtests:
    jobs, total = runs.history(session, project_id, limit, offset)
    return Backtests(items=[_view(job) for job in jobs], total=total)


@router.get("/{run_id}")
def read_backtest(project_id: str, run_id: str, session: SessionDep) -> Backtest:
    return _view(runs.get_run(session, project_id, run_id))


@router.get("/{run_id}/results", response_model=Results)
def read_results(
    project_id: str, run_id: str, session: SessionDep, workspace: WorkspaceDep
) -> Response:
    data = runs.results(workspace, runs.get_run(session, project_id, run_id))
    return Response(data, media_type="application/json")
