"""Project-scoped, append-only dataset versions."""

from __future__ import annotations

import hashlib
import tempfile
import threading
from collections.abc import Sequence
from importlib.metadata import version as package_version
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from quantcompile.application.projects import get_project
from quantcompile.datasets.models import MAX_BYTES, MAX_PARQUET_BYTES, DatasetImport, DatasetReport
from quantcompile.errors import ConflictError, InvalidRequestError, NotFoundError
from quantcompile.papers.runner import python_module_command, run_worker
from quantcompile.persistence.models import DatasetVersion
from quantcompile.persistence.types import utc_now
from quantcompile.storage.artifacts import ArtifactStore, ArtifactTooLargeError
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


def _stage(stream: BinaryIO, target: Path, options: DatasetImport) -> tuple[DatasetImport, str]:
    prefix = stream.read(4)
    parquet = prefix == b"PAR1"
    if "source_format" in options.model_fields_set and parquet != (
        options.source_format == "parquet"
    ):
        raise InvalidRequestError("invalid_format", "The file does not match its selected format.")
    limit = MAX_PARQUET_BYTES if parquet else MAX_BYTES
    digest = hashlib.sha256(prefix)
    with target.open("xb") as output:
        output.write(prefix)
        size = len(prefix)
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                label = "Parquet file of at most 128 MiB" if parquet else "CSV of at most 10 MiB"
                raise InvalidRequestError("too_large", f"Import a {label}.")
            digest.update(chunk)
            output.write(chunk)
    if parquet:
        options = options.model_copy(update={"source_format": "parquet"})
    return options, digest.hexdigest()


def _reuse(
    workspace: Workspace, project_id: str, digest: str, options: DatasetImport
) -> tuple[str, DatasetReport] | None:
    """Only provenance can change without reinterpreting the bytes. Never share metadata."""
    provenance = {"source", "license", "symbol", "venue"}
    mapping = options.model_dump(exclude=provenance)
    existing = (
        select(DatasetVersion)
        .where(DatasetVersion.project_id == project_id, DatasetVersion.csv_sha256 == digest)
        .order_by(DatasetVersion.created_at.desc())
    )
    store = workspace.artifacts
    with workspace.sessions() as session:
        for previous in session.scalars(existing):
            prior = DatasetImport.model_validate(previous.declaration)
            if prior.model_dump(exclude=provenance) != mapping:
                continue
            report = read_report(store, previous)
            if (
                report.format_version != (2 if options.source_format == "parquet" else 1)
                or report.writer != f"pyarrow {package_version('pyarrow')}"
                or report.tzdata != package_version("tzdata")
            ):
                return None
            if not store.verify(digest) or not store.verify(previous.parquet_sha256):
                raise ConflictError("dataset_changed", "Stored dataset failed its integrity check.")
            return previous.parquet_sha256, report
    return None


def _convert(directory: Path, options: DatasetImport) -> DatasetReport:
    (directory / "options.json").write_text(options.model_dump_json(), encoding="utf-8")
    result = run_worker(
        python_module_command("quantcompile.datasets.worker"),
        timeout=60,
        cancel_event=threading.Event(),
        cwd=directory,
    )
    if result.timed_out:
        raise InvalidRequestError("dataset_timeout", "Dataset conversion exceeded 60 seconds.")
    error = directory / "error.txt"
    if result.returncode == 2 and error.is_file():
        code, _, message = error.read_text(encoding="utf-8").partition("\n")
        raise InvalidRequestError(code, message)
    if result.returncode != 0:
        raise ConflictError("dataset_worker_failed", "The dataset converter stopped unexpectedly.")
    report = directory / "report.json"
    if report.stat().st_size > MAX_BYTES:
        raise InvalidRequestError("report_too_large", "The dataset contains too many gaps.")
    return DatasetReport.model_validate_json(report.read_bytes())


def import_dataset(
    workspace: Workspace, project_id: str, stream: BinaryIO, options: DatasetImport
) -> tuple[DatasetVersion, DatasetReport]:
    with workspace.sessions() as session:
        get_project(session, project_id)
    if not _IMPORT_LOCK.acquire(blocking=False):
        raise ConflictError("dataset_busy", "Another dataset is being imported. Try again shortly.")
    try:
        store = workspace.artifacts
        with tempfile.TemporaryDirectory(dir=workspace.settings.scratch_dir) as name:
            directory = Path(name)
            raw = directory / "source"
            options, digest = _stage(stream, raw, options)
            cached = _reuse(workspace, project_id, digest, options)
            if cached:
                normalized, report = cached
            else:
                report = _convert(directory, options)
                if store.put_staged(raw, MAX_PARQUET_BYTES).sha256 != digest:
                    raise ConflictError("dataset_changed", "The source changed during import.")
                normalized = store.put_staged(directory / "bars.parquet", 320 * 1024**2).sha256
            version = DatasetVersion(
                project_id=project_id,
                declaration=options.model_dump(),
                csv_sha256=digest,
                parquet_sha256=normalized,
                report_sha256=store.put_bytes(report.model_dump_json().encode()).sha256,
            )
        with workspace.sessions.begin() as session:
            get_project(session, project_id).updated_at = utc_now()
            session.add(version)
        return version, report
    except ArtifactTooLargeError as exc:
        raise InvalidRequestError("too_large", "The normalized dataset is too large.") from exc
    finally:
        _IMPORT_LOCK.release()
