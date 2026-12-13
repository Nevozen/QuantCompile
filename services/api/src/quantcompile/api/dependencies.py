"""Request-scoped dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from quantcompile.workspace import Workspace


def get_workspace(request: Request) -> Workspace:
    workspace: Workspace = request.app.state.workspace
    return workspace


WorkspaceDep = Annotated[Workspace, Depends(get_workspace)]


def get_session(workspace: WorkspaceDep) -> Iterator[Session]:
    """One transaction per request: committed on success, rolled back on any error."""
    with workspace.sessions.begin() as session:
        yield session


# Commit before sending the response: an immediate UI refetch must see the saved revision.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
