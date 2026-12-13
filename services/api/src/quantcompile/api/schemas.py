"""Typed request and response contracts of the local HTTP API (version 1)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from quantcompile.datasets.models import DatasetImport, DatasetReport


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
    max_csv_bytes: int
    max_csv_rows: int
    max_parquet_bytes: int
    max_parquet_rows: int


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


Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
RevisionStatus = Literal["draft", "approved", "superseded"]


class DatasetVersion(Response):
    id: str
    project_id: str
    declaration: DatasetImport
    csv_sha256: Sha256 = Field(description="Original source digest (CSV or Parquet; v1 field name)")
    parquet_sha256: Sha256
    report_sha256: Sha256
    created_at: datetime


class DatasetList(BaseModel):
    items: list[DatasetVersion]


class DatasetDetail(BaseModel):
    version: DatasetVersion
    report: DatasetReport


class Issue(BaseModel):
    code: str
    path: str = Field(description="JSON Pointer into the document")
    message: str


class ApprovalRequest(Request):
    content_sha256: Sha256 = Field(description="Hash of the exact revision being approved")
    approved_by: str = Field(min_length=1, max_length=200)


class AnalysisSummary(Response):
    id: str
    paper_id: str
    revision: int
    origin: str
    status: RevisionStatus
    content_sha256: str
    issue_count: int
    created_at: datetime
    approved_by: str | None
    approved_at: datetime | None


class AnalysisList(BaseModel):
    items: list[AnalysisSummary]


class Analysis(AnalysisSummary):
    content: Any
    issues: list[Issue]


class AnalysisCreate(Request):
    content: Any = Field(description="A paper analysis document, schema version 1")
    base_revision: int | None = Field(description="Latest revision when editing began")


class AnalysisTemplate(BaseModel):
    content: dict[str, Any]


class SpecificationRevisionSummary(Response):
    id: str
    specification_id: str
    revision: int
    schema_version: int | None
    status: RevisionStatus
    content_sha256: str
    issue_count: int
    created_at: datetime
    approved_by: str | None
    approved_at: datetime | None


class Specification(Response):
    id: str
    project_id: str
    paper_id: str | None
    name: str
    created_at: datetime
    updated_at: datetime
    latest_revision: int
    approved_revision: int | None
    revisions: list[SpecificationRevisionSummary]


class SpecificationList(BaseModel):
    items: list[Specification]


class SpecificationCreate(Request):
    name: str = Field(min_length=1, max_length=200)
    paper_id: str
    content_text: str | None = Field(
        default=None, description="Initial document as JSON text; omit to start from a template"
    )


class SpecificationRevision(SpecificationRevisionSummary):
    content: Any
    issues: list[Issue]
    approval_blockers: list[Issue]


class RevisionCreate(Request):
    content_text: str = Field(description="The full document as JSON text")
    base_revision: int = Field(ge=1, description="Latest revision when editing began")


class ValidationRequest(Request):
    content_text: str
    specification_id: str | None = None


class ValidationResult(BaseModel):
    issues: list[Issue]
    approval_blockers: list[Issue]
    content_sha256: str | None


class StrategyEnvironment(BaseModel):
    docker_ready: bool
    message: str
    image: str
    sma_source: str


class StrategyCreate(Request):
    specification_revision_id: str
    base_version: int = Field(ge=0)
    source: str = Field(min_length=1, max_length=65536)


class StrategyReview(Request):
    content_sha256: Sha256
    reviewer: str = Field(min_length=1, max_length=200)
    decision: Literal["approved", "rejected"]


class StrategyVersion(Response):
    id: str
    project_id: str
    specification_revision_id: str
    version: int
    origin: Literal["manual", "agent"]
    runtime: Literal["builtin_sma", "docker"]
    source_sha256: Sha256
    content_sha256: Sha256
    status: Literal["draft", "approved", "superseded", "rejected"]
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None


class StrategyDetail(StrategyVersion):
    source: str
    diff: str


class StrategyList(BaseModel):
    items: list[StrategyVersion]
