"""Import and inspect immutable market datasets."""

from typing import Annotated

from fastapi import APIRouter, Form, UploadFile, status
from pydantic import Json

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import datasets
from quantcompile.datasets.models import DatasetImport

router = APIRouter(prefix="/projects/{project_id}/datasets", tags=["datasets"])


@router.post("", status_code=status.HTTP_201_CREATED)
def import_dataset(
    project_id: str,
    workspace: WorkspaceDep,
    file: UploadFile,
    declaration: Annotated[Json[DatasetImport], Form(description="DatasetImport as JSON text")],
) -> schemas.DatasetDetail:
    version, report = datasets.import_dataset(workspace, project_id, file.file, declaration)
    return schemas.DatasetDetail(
        version=schemas.DatasetVersion.model_validate(version), report=report
    )


@router.get("")
def list_datasets(project_id: str, session: SessionDep) -> schemas.DatasetList:
    return schemas.DatasetList(
        items=[
            schemas.DatasetVersion.model_validate(item)
            for item in datasets.list_versions(session, project_id)
        ]
    )


@router.get("/{dataset_id}")
def read_dataset(
    project_id: str, dataset_id: str, session: SessionDep, workspace: WorkspaceDep
) -> schemas.DatasetDetail:
    version = datasets.get_version(session, project_id, dataset_id)
    return schemas.DatasetDetail(
        version=schemas.DatasetVersion.model_validate(version),
        report=datasets.read_report(workspace.artifacts, version),
    )
