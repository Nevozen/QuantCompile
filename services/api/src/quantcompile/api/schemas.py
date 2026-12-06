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
