"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Final, cast

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException

from quantcompile import __version__
from quantcompile.agents.access import Connections
from quantcompile.api import schemas
from quantcompile.api.routes import (
    agents,
    analyses,
    connections,
    datasets,
    jobs,
    papers,
    projects,
    runs,
    specifications,
    strategies,
    system,
)
from quantcompile.api.security import AccessPolicy, LocalAccessMiddleware, error_body
from quantcompile.errors import AppError
from quantcompile.workspace import Workspace

logger = logging.getLogger(__name__)

API_V1: Final = "/api/v1"
TITLE: Final = "QuantCompile local API"
REQUEST_OVERHEAD_BYTES: Final = 1024 * 1024
_HTTP_CODES: Final = {404: "not_found", 405: "method_not_allowed", 413: "too_large"}
_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status: {"model": schemas.ErrorResponse} for status in (400, 401, 403, 404, 409, 422)
}


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _error(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    body = error_body(code, message, _request_id(request), jsonable_encoder(details or {}))
    return JSONResponse(body, status_code=status)


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(AppError, exc)
    return _error(request, error.status_code, error.code, error.message, error.details)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    errors = [
        {"location": list(error.get("loc", ())), "message": error.get("msg", "")}
        for error in cast(RequestValidationError, exc).errors()
    ]
    return _error(request, 422, "invalid_request", "the request is invalid", {"errors": errors})


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(HTTPException, exc)
    code = _HTTP_CODES.get(error.status_code, "http_error")
    return _error(request, error.status_code, code, str(error.detail))


async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error for request %s", _request_id(request), exc_info=exc)
    return _error(request, 500, "internal_error", "an unexpected error occurred")


def _ui_router(ui_dir: Path) -> APIRouter:
    root = ui_dir.resolve()
    index = root / "index.html"
    router = APIRouter(include_in_schema=False)

    @router.get("/{path:path}")
    def ui(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "the API route does not exist")
        candidate = (root / path).resolve()
        if path and candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index, headers={"cache-control": "no-cache"})

    return router


def _api_router() -> APIRouter:
    api = APIRouter(prefix=API_V1, responses=_ERROR_RESPONSES)
    modules = (
        system,
        projects,
        papers,
        analyses,
        specifications,
        datasets,
        strategies,
        runs,
        jobs,
        agents,
        connections,
    )
    for module in modules:
        api.include_router(module.router)
    return api


def openapi_document() -> dict[str, Any]:
    """The API description, generated without opening a data directory."""
    app = FastAPI(title=TITLE, version=__version__)
    app.include_router(_api_router())
    return app.openapi()


def create_app(workspace: Workspace, policy: AccessPolicy, ui_dir: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        workspace.jobs.start()
        try:
            yield
        finally:
            workspace.jobs.stop()

    app = FastAPI(
        title=TITLE,
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.workspace = workspace
    app.state.connections = Connections()
    app.add_middleware(
        LocalAccessMiddleware,
        policy=policy,
        connections=app.state.connections,
        max_body_bytes=workspace.settings.max_pdf_bytes + REQUEST_OVERHEAD_BYTES,
    )
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected_error)

    app.include_router(_api_router())
    if ui_dir is not None and (ui_dir / "index.html").is_file():
        app.include_router(_ui_router(ui_dir))
    return app
