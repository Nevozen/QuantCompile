"""Typed request and response contracts of the local HTTP API (version 1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any]
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Health(BaseModel):
    status: Literal["ok"]
    version: str


class Limits(BaseModel):
    max_pdf_bytes: int
    max_pdf_pages: int


class SystemSettings(BaseModel):
    version: str
    data_dir: str
    database_path: str
    schema_revision: str | None
    telemetry: Literal["off"]
    limits: Limits


class ProjectCreate(Request):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


class ProjectUpdate(Request):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    archived: bool | None = None


class Project(Response):
    id: str
    name: str
    description: str
    archived: bool
    created_at: datetime
    updated_at: datetime


class ProjectList(BaseModel):
    items: list[Project]
    total: int
    limit: int
    offset: int


JobState = Literal["queued", "running", "succeeded", "failed", "cancelled", "interrupted"]


class Job(Response):
    id: str
    project_id: str | None
    type: str
    state: JobState
    milestone: str | None
    error_code: str | None
    error_message: str | None
    attempt: int
    retry_of: str | None
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


ExtractionStatus = Literal[
    "not_started", "queued", "running", "succeeded", "failed", "cancelled", "interrupted"
]


class PaperExtraction(BaseModel):
    status: ExtractionStatus
    job_id: str | None
    error_code: str | None
    error_message: str | None
    milestone: str | None


class Paper(BaseModel):
    id: str
    project_id: str
    title: str
    title_source: Literal["filename", "pdf_metadata", "user"]
    original_filename: str
    sha256: str
    size_bytes: int
    page_count: int | None
    extractor: str | None
    needs_ocr: bool
    extraction: PaperExtraction
    created_at: datetime
    updated_at: datetime


class PaperList(BaseModel):
    items: list[Paper]


class PaperUpdate(Request):
    title: str = Field(min_length=1, max_length=500)


class PageSummary(Response):
    number: int
    label: str | None
    warnings: list[str]
    characters: int


class PageList(BaseModel):
    paper_id: str
    items: list[PageSummary]


class Page(Response):
    paper_id: str
    number: int
    label: str | None
    text: str
    warnings: list[str]
