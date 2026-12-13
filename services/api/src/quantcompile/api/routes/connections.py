"""Only the local UI may authorize or revoke a connection. Tools never see its launch key."""

import sys
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel

from quantcompile.agents import codex
from quantcompile.agents.access import Connections, Grant, Pairing
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import agents, external
from quantcompile.application.projects import get_project

router = APIRouter(tags=["agents"])
_BASE = "/projects/{project_id}/connections"


def _connections(request: Request) -> Connections:
    connections: Connections = request.app.state.connections
    return connections


ConnectionsDep = Annotated[Connections, Depends(_connections)]


class AgentConnections(BaseModel):
    items: list[Grant]
    command: str
    args: list[str]


@router.get(_BASE)
def connections(
    project_id: str, session: SessionDep, workspace: WorkspaceDep, registry: ConnectionsDep
) -> AgentConnections:
    get_project(session, project_id)
    return AgentConnections(
        items=registry.active(project_id),
        command=sys.executable,
        args=codex.mcp_args(workspace.settings.port),
    )


@router.post("/providers/codex/check")
def check_codex(workspace: WorkspaceDep) -> codex.CodexCheck:
    return codex.check(workspace.settings.port)


@router.post(_BASE, status_code=status.HTTP_201_CREATED)
def pair(
    project_id: str, body: Pairing, workspace: WorkspaceDep, registry: ConnectionsDep
) -> Grant:
    return external.pair(workspace, registry, project_id, body)


@router.delete(_BASE + "/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    project_id: str, grant_id: str, registry: ConnectionsDep, session: SessionDep
) -> None:
    get_project(session, project_id)
    registry.revoke(project_id, grant_id)
    agents.audit(session, project_id, grant_id, "external_mcp", "disconnected", "Scope revoked.")


@router.post("/mcp/call", include_in_schema=False)
def tool_call(request: Request, workspace: WorkspaceDep, body: external.Call) -> dict[str, Any]:
    return external.dispatch(workspace, request.state.grant, body)
