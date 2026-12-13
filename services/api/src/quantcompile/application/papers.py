"""Paper library: import, extraction jobs, page evidence and the original PDF."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, BinaryIO, Final

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from quantcompile.application.projects import get_project
from quantcompile.errors import AppError, ConflictError, InvalidRequestError, NotFoundError
from quantcompile.jobs.manager import Handler, JobCancelledError, JobContext, JobFailedError
from quantcompile.papers.extraction import HEADER_WINDOW, MAX_TITLE_LENGTH, has_pdf_header
from quantcompile.papers.runner import python_module_command, run_worker
from quantcompile.persistence.models import Job, Paper, PaperPage
from quantcompile.persistence.types import utc_now
from quantcompile.storage.artifacts import ArtifactTooLargeError
from quantcompile.workspace import Workspace

EXTRACT_JOB: Final = "paper.extract"
WORKER_MODULE: Final = "quantcompile.papers.worker"
_ACTIVE_STATES: Final = frozenset({"queued", "running"})
_UNSAFE_FILENAME = re.compile(r"[^\w.\- ()\[\]]+")


class PayloadTooLargeError(AppError):
    status_code = 413


@dataclass(frozen=True, slots=True)
class Extraction:
    status: str
    job_id: str | None
    error_code: str | None
    error_message: str | None
    milestone: str | None


def safe_filename(name: str | None) -> str:
    """Reduce an uploaded file name to a short, printable base name for display."""
    base = PurePath((name or "").replace("\\", "/")).name
    base = unicodedata.normalize("NFC", base)
    base = _UNSAFE_FILENAME.sub("_", base).strip(" ._") or "paper.pdf"
    return base[:255]


def _title_from_filename(filename: str) -> str:
    stem = filename[:-4] if filename.lower().endswith(".pdf") else filename
    return " ".join(stem.replace("_", " ").split())[:MAX_TITLE_LENGTH] or "Untitled paper"


def get_paper(session: Session, paper_id: str) -> Paper:
    paper = session.get(Paper, paper_id)
    if paper is None:
        raise NotFoundError("paper_not_found", "the paper does not exist", {"paper_id": paper_id})
    return paper


def _extraction(job: Job | None) -> Extraction:
    if job is None:
        return Extraction("not_started", None, None, None, None)
    return Extraction(job.state, job.id, job.error_code, job.error_message, job.milestone)


def extraction_of(session: Session, paper: Paper) -> Extraction:
    return _extraction(
        session.get(Job, paper.extraction_job_id) if paper.extraction_job_id else None
    )


def list_papers(session: Session, project_id: str) -> list[tuple[Paper, Extraction]]:
    get_project(session, project_id)
    rows = session.execute(
        select(Paper, Job)
        .outerjoin(Job, Job.id == Paper.extraction_job_id)
        .where(Paper.project_id == project_id)
        .order_by(Paper.created_at.desc())
    )
    return [(paper, _extraction(job)) for paper, job in rows]


def import_paper(
    workspace: Workspace, project_id: str, filename: str | None, stream: BinaryIO
) -> str:
    """Store the original PDF, record the paper and queue its extraction; return the paper ID."""
    limit = workspace.settings.max_pdf_bytes
    with workspace.sessions() as session:
        get_project(session, project_id)
    head = stream.read(HEADER_WINDOW)
    if not has_pdf_header(head):
        raise InvalidRequestError("not_a_pdf", "the file is not a PDF document")
    stream.seek(0)
    try:
        stored = workspace.artifacts.put_stream(stream, max_bytes=limit)
    except ArtifactTooLargeError as exc:
        raise PayloadTooLargeError(
            "too_large", f"the PDF is larger than the {limit}-byte limit", {"limit": limit}
        ) from exc
    with workspace.sessions.begin() as session:
        get_project(session, project_id)
        existing = session.scalar(
            select(Paper).where(Paper.project_id == project_id, Paper.sha256 == stored.sha256)
        )
        if existing is not None:
            raise ConflictError(
                "duplicate_paper",
                "this PDF is already in the project",
                {"paper_id": existing.id, "title": existing.title},
            )
        name = safe_filename(filename)
        now = utc_now()
        paper = Paper(
            project_id=project_id,
            title=_title_from_filename(name),
            title_source="filename",
            original_filename=name,
            sha256=stored.sha256,
            size_bytes=stored.size,
            created_at=now,
            updated_at=now,
        )
        session.add(paper)
        session.flush()
        job = workspace.jobs.enqueue(
            session, job_type=EXTRACT_JOB, input={"paper_id": paper.id}, project_id=project_id
        )
        paper.extraction_job_id = job.id
        paper_id = paper.id
    workspace.jobs.notify()
    return paper_id


def rename_paper(session: Session, paper_id: str, title: str) -> Paper:
    paper = get_paper(session, paper_id)
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidRequestError("invalid_title", "the title cannot be empty")
    paper.title, paper.title_source, paper.updated_at = cleaned, "user", utc_now()
    session.flush()
    return paper


def delete_paper(workspace: Workspace, paper_id: str) -> None:
    with workspace.sessions() as session:
        job_id = get_paper(session, paper_id).extraction_job_id
        job = session.get(Job, job_id) if job_id else None
        active = job is not None and job.state in _ACTIVE_STATES
    if active and job_id:
        workspace.jobs.cancel(job_id)
    with workspace.sessions.begin() as session:
        session.delete(get_paper(session, paper_id))


def retry_extraction(workspace: Workspace, paper_id: str) -> Paper:
    with workspace.sessions.begin() as session:
        paper = get_paper(session, paper_id)
        if paper.extraction_job_id is None:
            job = workspace.jobs.enqueue(
                session,
                job_type=EXTRACT_JOB,
                input={"paper_id": paper.id},
                project_id=paper.project_id,
            )
        else:
            job = workspace.jobs.retry(session, paper.extraction_job_id)
        paper.extraction_job_id, paper.updated_at = job.id, utc_now()
    workspace.jobs.notify()
    return paper


def list_pages(session: Session, paper_id: str) -> Sequence[tuple[int, str | None, list[str], int]]:
    get_paper(session, paper_id)
    # The page picker only needs the character count. Extraction already strips NULs.
    return session.execute(
        select(PaperPage.number, PaperPage.label, PaperPage.warnings, func.length(PaperPage.text))
        .where(PaperPage.paper_id == paper_id)
        .order_by(PaperPage.number)
    ).all()


def get_page(session: Session, paper_id: str, number: int) -> PaperPage:
    paper = get_paper(session, paper_id)
    page = session.get(PaperPage, (paper_id, number))
    if page is None:
        raise NotFoundError(
            "page_not_found",
            f"page {number} is not available",
            {"paper_id": paper_id, "page": number, "page_count": paper.page_count},
        )
    return page


def referenced_artifacts(session: Session) -> set[str]:
    return set(session.scalars(select(Paper.sha256).distinct()))


def _parse_output(raw: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise JobFailedError("extraction_crashed", "the extraction output is unreadable") from exc
    if not isinstance(payload, dict):
        raise JobFailedError("extraction_crashed", "the extraction output is unreadable")
    return payload


def _validated_pages(payload: dict[str, Any], max_pages: int) -> list[PaperPage]:
    pages = payload.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= max_pages:
        raise JobFailedError("extraction_crashed", "the extraction output has no valid pages")
    result = []
    for index, page in enumerate(pages, start=1):
        label = page.get("label") if isinstance(page, dict) else None
        if (
            not isinstance(page, dict)
            or page.get("number") != index
            or not isinstance(page.get("text"), str)
            or not (label is None or (isinstance(label, str) and len(label) <= 64))
            or not isinstance(page.get("warnings"), list)
            or not all(isinstance(item, str) for item in page["warnings"])
        ):
            raise JobFailedError("extraction_crashed", f"page {index} of the output is invalid")
        result.append(
            PaperPage(number=index, label=label, text=page["text"], warnings=page["warnings"])
        )
    return result


def extraction_handler(workspace: Workspace) -> Handler:
    settings = workspace.settings

    def handle(context: JobContext) -> dict[str, Any]:
        paper_id = str(context.input["paper_id"])
        with workspace.sessions() as session:
            paper = session.get(Paper, paper_id)
            if paper is None:
                raise JobFailedError("paper_not_found", "the paper was deleted")
            sha256 = paper.sha256
        if not workspace.artifacts.exists(sha256):
            raise JobFailedError("artifact_missing", "the stored PDF is missing")
        settings.scratch_dir.mkdir(parents=True, exist_ok=True)
        output = settings.scratch_dir / f"extract-{context.job_id}.json"
        context.milestone("extracting text")
        try:
            outcome = run_worker(
                python_module_command(
                    WORKER_MODULE,
                    "--input",
                    str(workspace.artifacts.path(sha256)),
                    "--output",
                    str(output),
                    "--sha256",
                    sha256,
                    "--max-bytes",
                    str(settings.max_pdf_bytes),
                    "--max-pages",
                    str(settings.max_pdf_pages),
                    "--memory-bytes",
                    str(settings.extraction_memory_bytes),
                ),
                timeout=settings.extraction_timeout_seconds,
                cancel_event=context.cancel_event,
                cwd=settings.scratch_dir,
            )
            if outcome.cancelled:
                raise JobCancelledError
            if outcome.timed_out:
                raise JobFailedError(
                    "extraction_timeout",
                    f"extraction took longer than {settings.extraction_timeout_seconds:g} s",
                )
            exists = output.is_file()
            if exists and output.stat().st_size > settings.extraction_output_bytes:
                raise JobFailedError(
                    "extraction_output_too_large", "the extracted text is too large"
                )
            payload = _parse_output(output.read_bytes()) if exists else {}
        finally:
            output.unlink(missing_ok=True)
        if outcome.returncode == 2 and isinstance(error := payload.get("error"), dict):
            raise JobFailedError(str(error.get("code")), str(error.get("message")))
        if outcome.returncode != 0 or payload.get("ok") is not True:
            raise JobFailedError(
                "extraction_crashed",
                "the extraction process stopped unexpectedly; the PDF may exceed the memory limit",
            )
        pages = _validated_pages(payload, settings.max_pdf_pages)
        context.milestone("saving pages")
        context.check_cancelled()
        with workspace.sessions.begin() as session:
            paper = session.get(Paper, paper_id)
            if paper is None:
                return {"discarded": True}
            session.execute(delete(PaperPage).where(PaperPage.paper_id == paper_id))
            for page in pages:
                page.paper_id = paper_id
                session.add(page)
            paper.page_count = len(pages)
            paper.extractor = str(payload.get("extractor"))[:100]
            paper.needs_ocr = payload.get("needs_ocr") is True
            title = payload.get("title")
            if paper.title_source == "filename" and isinstance(title, str) and title.strip():
                paper.title, paper.title_source = title[:MAX_TITLE_LENGTH], "pdf_metadata"
            paper.updated_at = utc_now()
        return {"pages": len(pages), "needs_ocr": payload.get("needs_ocr") is True}

    return handle
