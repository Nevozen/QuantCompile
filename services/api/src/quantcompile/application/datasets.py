"""Project-scoped, append-only dataset versions."""

from __future__ import annotations

import hashlib
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from quantcompile.application.projects import get_project
from quantcompile.datasets.models import MAX_BYTES, DatasetImport, DatasetReport
from quantcompile.errors import ConflictError, InvalidRequestError, NotFoundError
from quantcompile.papers.runner import python_module_command, run_worker
from quantcompile.persistence.models import DatasetVersion
from quantcompile.persistence.types import utc_now
from quantcompile.storage.artifacts import ArtifactStore
from quantcompile.workspace import Workspace

_IMPORT_LOCK = threading.Lock()


def referenced_artifacts(session: Session) -> set[str]:
    rows = session.execute(
        select(
            DatasetVersion.csv_sha256, DatasetVersion.parquet_sha256, DatasetVersion.report_sha256
        )
    )
    return {digest for row in rows for digest in row}


def list_versions(session: Session, project_id: str) -> Sequence[DatasetVersion]:
    get_project(session, project_id)
    return session.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.project_id == project_id)
        .order_by(DatasetVersion.created_at.desc(), DatasetVersion.id)
    ).all()


def get_version(session: Session, project_id: str, dataset_id: str) -> DatasetVersion:
    version = session.get(DatasetVersion, dataset_id)
    if version is None or version.project_id != project_id:
        raise NotFoundError("dataset_not_found", "No such dataset in this project.")
    return version


def read_report(artifacts: ArtifactStore, version: DatasetVersion) -> DatasetReport:
    if not artifacts.exists(version.report_sha256):
        raise ConflictError("missing_report", "The dataset report is missing.")
    data = artifacts.read_bytes(version.report_sha256)
    if hashlib.sha256(data).hexdigest() != version.report_sha256:
        raise ConflictError("corrupt_report", "The dataset report no longer matches its hash.")
    return DatasetReport.model_validate_json(data)


def _convert(directory: Path, raw: bytes, options: DatasetImport) -> tuple[bytes, DatasetReport]:
    (directory / "input.csv").write_bytes(raw)
    (directory / "options.json").write_text(options.model_dump_json(), encoding="utf-8")
    result = run_worker(
        python_module_command("quantcompile.datasets.worker"),
        timeout=60,
        cancel_event=threading.Event(),
        cwd=directory,
    )
    if result.timed_out:
        raise InvalidRequestError("dataset_timeout", "CSV conversion exceeded 60 seconds.")
    error = directory / "error.txt"
    if result.returncode == 2 and error.is_file():
        code, _, message = error.read_text(encoding="utf-8").partition("\n")
        raise InvalidRequestError(code, message)
    if result.returncode != 0:
        raise ConflictError("dataset_worker_failed", "The CSV converter stopped unexpectedly.")
    report = DatasetReport.model_validate_json((directory / "report.json").read_bytes())
    return (directory / "bars.parquet").read_bytes(), report


def import_dataset(
    workspace: Workspace, project_id: str, stream: BinaryIO, options: DatasetImport
) -> tuple[DatasetVersion, DatasetReport]:
    with workspace.sessions() as session:
        get_project(session, project_id)
    if not _IMPORT_LOCK.acquire(blocking=False):
        raise ConflictError("dataset_busy", "Another dataset is being imported. Try again shortly.")
    try:
        raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise InvalidRequestError("too_large", "Import a CSV of at most 10 MiB.")
        with tempfile.TemporaryDirectory(dir=workspace.settings.scratch_dir) as directory:
            parquet, report = _convert(Path(directory), raw, options)
        store = workspace.artifacts
        version = DatasetVersion(
            project_id=project_id,
            declaration=options.model_dump(),
            csv_sha256=store.put_bytes(raw).sha256,
            parquet_sha256=store.put_bytes(parquet).sha256,
            report_sha256=store.put_bytes(report.model_dump_json().encode()).sha256,
        )
        with workspace.sessions.begin() as session:
            get_project(session, project_id).updated_at = utc_now()
            session.add(version)
        return version, report
    finally:
        _IMPORT_LOCK.release()
