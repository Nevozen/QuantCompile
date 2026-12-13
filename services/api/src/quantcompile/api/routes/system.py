"""Health and read-only application settings."""

from __future__ import annotations

from fastapi import APIRouter

from quantcompile import __version__
from quantcompile.api import schemas
from quantcompile.api.dependencies import WorkspaceDep
from quantcompile.datasets.models import MAX_BARS, MAX_BYTES, MAX_PARQUET_BARS, MAX_PARQUET_BYTES
from quantcompile.persistence.database import current_revision

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> schemas.Health:
    """Readiness probe. Public, and it reveals nothing but the version."""
    return schemas.Health(status="ok", version=__version__)


@router.get("/settings")
def read_settings(workspace: WorkspaceDep) -> schemas.SystemSettings:
    settings = workspace.settings
    return schemas.SystemSettings(
        version=__version__,
        data_dir=str(settings.data_dir),
        database_path=str(settings.database_path),
        schema_revision=current_revision(workspace.engine),
        telemetry="off",
        limits=schemas.Limits(
            max_pdf_bytes=settings.max_pdf_bytes,
            max_pdf_pages=settings.max_pdf_pages,
            max_csv_bytes=MAX_BYTES,
            max_csv_rows=MAX_BARS,
            max_parquet_bytes=MAX_PARQUET_BYTES,
            max_parquet_rows=MAX_PARQUET_BARS,
        ),
    )
