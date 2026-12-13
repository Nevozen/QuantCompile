"""Strategy version history, review and execution prerequisites."""

from fastapi import APIRouter, status

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep
from quantcompile.application import strategies
from quantcompile.errors import InvalidRequestError
from quantcompile.strategies import docker
from quantcompile.strategies.signals import SMA_SOURCE

router = APIRouter(tags=["strategies"])
_BASE = "/projects/{project_id}/strategies"


@router.get("/strategy-environment")
def strategy_environment() -> schemas.StrategyEnvironment:
    try:
        docker.local_engine()
        ready, message = True, "Local Linux engine and pinned image available."
    except InvalidRequestError as exc:
        ready, message = False, exc.message
    return schemas.StrategyEnvironment(
        docker_ready=ready, message=message, image=docker.IMAGE, sma_source=SMA_SOURCE
    )


@router.get(_BASE)
def list_strategies(project_id: str, session: SessionDep) -> schemas.StrategyList:
    return schemas.StrategyList(
        items=[
            schemas.StrategyVersion.model_validate(row)
            for row in strategies.list_versions(session, project_id)
        ]
    )


@router.post(_BASE, status_code=status.HTTP_201_CREATED)
def create_strategy(
    project_id: str, body: schemas.StrategyCreate, session: SessionDep
) -> schemas.StrategyVersion:
    row = strategies.stage(
        session, project_id, body.specification_revision_id, body.source, body.base_version
    )
    return schemas.StrategyVersion.model_validate(row)


@router.get(_BASE + "/{strategy_id}")
def read_strategy(project_id: str, strategy_id: str, session: SessionDep) -> schemas.StrategyDetail:
    row = strategies.get_version(session, project_id, strategy_id)
    return schemas.StrategyDetail(
        **schemas.StrategyVersion.model_validate(row).model_dump(),
        source=row.source,
        diff=strategies.diff(session, row),
    )


@router.post(_BASE + "/{strategy_id}/review")
def review_strategy(
    project_id: str, strategy_id: str, body: schemas.StrategyReview, session: SessionDep
) -> schemas.StrategyVersion:
    row = strategies.get_version(session, project_id, strategy_id)
    return schemas.StrategyVersion.model_validate(
        strategies.decide(session, row, body.content_sha256, body.reviewer, body.decision)
    )
