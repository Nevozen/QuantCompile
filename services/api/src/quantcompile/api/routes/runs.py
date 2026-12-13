"""Preview, authorize and inspect immutable backtest attempts."""

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import exports, runs
from quantcompile.backtesting.frames import Side
from quantcompile.backtesting.indexed import Ledger, LogPage, Overview, PointPair
from quantcompile.backtesting.models import Results
from quantcompile.backtesting.plans import RunApproval, RunManifest, RunPlan, RunPreview, RunRequest
from quantcompile.persistence.models import Job
from quantcompile.privacy import check_download
from quantcompile.research.archive import ExportOptions, digest
from quantcompile.validation.models import Protocol, Scenario, ValidationReport

router = APIRouter(prefix="/projects/{project_id}/runs", tags=["backtests"])


class Backtest(BaseModel):
    job: schemas.Job
    plan: RunPlan
    manifest: RunManifest | None
    protocol: Protocol | None


class Backtests(BaseModel):
    items: list[Backtest]
    total: int


def _view(job: Job) -> Backtest:
    return Backtest(
        job=schemas.Job.model_validate(job),
        plan=job.input["plan"],
        protocol=job.input.get("protocol"),
        manifest=job.result if job.state == "succeeded" else None,
    )


@router.post("/preview")
def preview_backtest(
    project_id: str, body: RunRequest, session: SessionDep, workspace: WorkspaceDep
) -> RunPreview:
    return runs.preview(session, workspace, project_id, body)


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
    data = runs.result_body(workspace, runs.get_run(session, project_id, run_id))
    if isinstance(data, bytes):
        return Response(data, media_type="application/json")
    return StreamingResponse(data, media_type="application/json")


@router.get("/{run_id}/overview")
def read_overview(
    project_id: str, run_id: str, session: SessionDep, workspace: WorkspaceDep
) -> Overview:
    return runs.archive(workspace, runs.get_run(session, project_id, run_id)).overview()


@router.get("/{run_id}/points/{bar}")
def read_point(
    project_id: str, run_id: str, bar: int, session: SessionDep, workspace: WorkspaceDep
) -> PointPair:
    return runs.archive(workspace, runs.get_run(session, project_id, run_id)).point(bar)


@router.get("/{run_id}/ledger")
def read_log(
    project_id: str,
    run_id: str,
    session: SessionDep,
    workspace: WorkspaceDep,
    side: Side,
    table: Ledger,
    offset: int = Query(0, ge=0),
) -> LogPage:
    return runs.archive(workspace, runs.get_run(session, project_id, run_id)).ledger(
        side, table, offset
    )


@router.post(
    "/{run_id}/export",
    response_class=Response,
    responses={
        200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
def export_research_package(
    project_id: str,
    run_id: str,
    body: ExportOptions,
    session: SessionDep,
    workspace: WorkspaceDep,
    request: Request,
) -> Response:
    job = runs.get_run(session, project_id, run_id)
    data = exports.build(workspace, session, job, body)
    # Keep the authenticated launch value at the HTTP boundary, outside the exporter.
    token = request.headers["authorization"].partition(" ")[2].strip()
    check_download(data, workspace.settings.data_dir, token)
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="research-{job.id}.zip"',
            "Cache-Control": "no-store",
            "X-Package-Sha256": digest(data),
        },
    )


@router.get("/{run_id}/validation")
def read_validation(
    project_id: str, run_id: str, session: SessionDep, workspace: WorkspaceDep
) -> ValidationReport:
    return runs.validation(workspace, runs.get_run(session, project_id, run_id))


@router.get("/{run_id}/validation/{scenario}", response_model=Results)
def read_scenario(
    project_id: str, run_id: str, scenario: Scenario, session: SessionDep, workspace: WorkspaceDep
) -> Response:
    job = runs.get_run(session, project_id, run_id)
    return Response(runs.scenario_results(workspace, job, scenario), media_type="application/json")
