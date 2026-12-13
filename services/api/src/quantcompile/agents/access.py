"""A local MCP process proves possession of a random key. Clients see only its fingerprint."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

from quantcompile.errors import ConflictError, NotFoundError
from quantcompile.persistence.types import new_id, utc_now

MCP_PATH = "/api/v1/mcp/call"
CALLS = 64
TTL = timedelta(minutes=15)


class Scope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)
    paper_id: str | None = None
    first_page: int = Field(default=1, ge=1)
    last_page: int = Field(default=1, ge=1)
    revision_id: str | None = None
    dataset_id: str | None = None
    run_id: str | None = None
    allow_proposals: bool = Field(default=False, strict=True)


class Pairing(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")
    scope: Scope
    approved_by: str = Field(min_length=1, max_length=200)


class Grant(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str
    project_id: str
    scope: Scope
    expires_at: datetime
    remaining: int = CALLS


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class Connections:
    """In memory only. Expiry, disconnection or restarting the API revokes access."""

    def __init__(self) -> None:
        self._grants: dict[str, Grant] = {}
        self._pending: set[str] = set()
        self._lock = threading.Lock()

    def _expire(self) -> None:
        now = utc_now()
        self._grants = {
            key: grant
            for key, grant in self._grants.items()
            if grant.expires_at > now and grant.remaining > 0
        }

    @contextmanager
    def issue(self, project: str, pairing: Pairing) -> Iterator[Grant]:
        """Do not publish the grant until its scope check and audit transaction commit."""
        key = pairing.fingerprint
        with self._lock:
            self._expire()
            if key in self._grants or key in self._pending:
                raise ConflictError("already_paired", "Disconnect the previous scope first.")
            self._pending.add(key)
        try:
            grant = Grant(
                id=new_id(), project_id=project, scope=pairing.scope, expires_at=utc_now() + TTL
            )
            yield grant
            with self._lock:
                self._grants[key] = grant
        finally:
            with self._lock:
                self._pending.remove(key)

    def active(self, project: str) -> list[Grant]:
        with self._lock:
            self._expire()
            return [item for item in self._grants.values() if item.project_id == project]

    def revoke(self, project: str, grant_id: str) -> None:
        with self._lock:
            for key, grant in self._grants.items():
                if grant.project_id == project and grant.id == grant_id:
                    del self._grants[key]
                    return
        raise NotFoundError("not_paired", "No active connection with this project.")

    def authorize(self, header: str) -> Grant | None:
        scheme, _, key = header.partition(" ")
        if scheme != "MCP" or len(key) != 43 or not key.isascii():
            return None
        with self._lock:
            self._expire()
            digest = fingerprint(key)
            grant = self._grants.get(digest)
            if grant:
                self._grants[digest] = grant.model_copy(update={"remaining": grant.remaining - 1})
            return grant
