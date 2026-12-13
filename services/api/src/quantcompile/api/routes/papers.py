"""Papers: PDF import, extraction status, page evidence and the original file."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, File, Path, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from quantcompile.api import schemas
from quantcompile.api.dependencies import SessionDep, WorkspaceDep
from quantcompile.application import papers
from quantcompile.errors import ConflictError
from quantcompile.persistence.models import Paper

router = APIRouter(tags=["papers"])

PageNumber = Annotated[int, Path(ge=1, description="1-based PDF page index")]


def _paper(
    session: Session, paper: Paper, extraction: papers.Extraction | None = None
) -> schemas.Paper:
    return schemas.Paper(
        id=paper.id,
        project_id=paper.project_id,
        title=paper.title,
        title_source=paper.title_source,  # type: ignore[arg-type]
        original_filename=paper.original_filename,
        sha256=paper.sha256,
        size_bytes=paper.size_bytes,
        page_count=paper.page_count,
        extractor=paper.extractor,
        needs_ocr=paper.needs_ocr,
        extraction=schemas.PaperExtraction(
            **asdict(extraction or papers.extraction_of(session, paper))
        ),
        created_at=paper.created_at,
        updated_at=paper.updated_at,
    )


@router.post("/projects/{project_id}/papers", status_code=status.HTTP_201_CREATED)
def import_paper(
    project_id: str,
    workspace: WorkspaceDep,
    file: Annotated[UploadFile, File(description="A text-based PDF")],
) -> schemas.Paper:
    """Store the PDF, detect duplicates by SHA-256 and queue text extraction."""
    paper_id = papers.import_paper(workspace, project_id, file.filename, file.file)
    with workspace.sessions() as session:
        return _paper(session, papers.get_paper(session, paper_id))


@router.get("/projects/{project_id}/papers")
def list_papers(project_id: str, session: SessionDep) -> schemas.PaperList:
    return schemas.PaperList(
        items=[
            _paper(session, paper, status)
            for paper, status in papers.list_papers(session, project_id)
        ]
    )


@router.get("/papers/{paper_id}")
def read_paper(paper_id: str, session: SessionDep) -> schemas.Paper:
    return _paper(session, papers.get_paper(session, paper_id))


@router.patch("/papers/{paper_id}")
def update_paper(paper_id: str, body: schemas.PaperUpdate, session: SessionDep) -> schemas.Paper:
    return _paper(session, papers.rename_paper(session, paper_id, body.title))


@router.delete("/papers/{paper_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_paper(paper_id: str, workspace: WorkspaceDep) -> Response:
    papers.delete_paper(workspace, paper_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/papers/{paper_id}/extraction", status_code=status.HTTP_202_ACCEPTED)
def retry_extraction(paper_id: str, workspace: WorkspaceDep) -> schemas.Paper:
    """Queue a new extraction attempt after a failed, cancelled or interrupted one."""
    papers.retry_extraction(workspace, paper_id)
    with workspace.sessions() as session:
        return _paper(session, papers.get_paper(session, paper_id))


@router.get("/papers/{paper_id}/pages")
def list_pages(paper_id: str, session: SessionDep) -> schemas.PageList:
    items = [
        schemas.PageSummary(number=number, label=label, warnings=warnings, characters=count)
        for number, label, warnings, count in papers.list_pages(session, paper_id)
    ]
    return schemas.PageList(paper_id=paper_id, items=items)


@router.get("/papers/{paper_id}/pages/{page}")
def read_page(paper_id: str, page: PageNumber, session: SessionDep) -> schemas.Page:
    return schemas.Page.model_validate(papers.get_page(session, paper_id, page))


@router.get(
    "/papers/{paper_id}/file",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}},
)
def read_original(paper_id: str, session: SessionDep, workspace: WorkspaceDep) -> FileResponse:
    """The original PDF exactly as imported."""
    paper = papers.get_paper(session, paper_id)
    if not workspace.artifacts.verify(paper.sha256):
        raise ConflictError("paper_changed", "The stored PDF is missing or its hash has changed.")
    return FileResponse(
        workspace.artifacts.path(paper.sha256),
        media_type="application/pdf",
        filename=paper.original_filename,
        content_disposition_type="inline",
        headers={"content-security-policy": "sandbox; default-src 'none'"},
    )
