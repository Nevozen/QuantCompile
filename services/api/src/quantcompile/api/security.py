"""Local access control for the loopback HTTP API (PLAN.md §6.2).

Every request must carry an allowed ``Host`` header, which defeats DNS rebinding, and any
``Origin`` header must belong to the QuantCompile UI, which blocks cross-site requests. API routes
require the per-launch secret as a bearer token, except health and the separately authenticated
MCP call endpoint. Browsers cannot attach the authorization header
cross-origin without a CORS preflight, which this server never approves, so the token also acts
as CSRF protection.
"""

from __future__ import annotations

import hmac
import json
import logging
import re
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from quantcompile.agents.access import MCP_PATH, Connections
from quantcompile.datasets.models import MAX_PARQUET_BYTES

logger = logging.getLogger(__name__)
API_PREFIX: Final = "/api/"
REQUEST_OVERHEAD_BYTES: Final = 1024 * 1024
_DATASET_UPLOAD = re.compile(r"/api/v1/projects/[^/]+/datasets")
PUBLIC_API_PATHS: Final = frozenset({"/api/v1/health"})
UI_CONTENT_SECURITY_POLICY: Final = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data: blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "frame-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


def new_launch_token() -> str:
    return secrets.token_urlsafe(32)


def error_body(
    code: str, message: str, request_id: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": request_id,
        }
    }


@dataclass(frozen=True, slots=True)
class AccessPolicy:
    token: str
    allowed_hosts: frozenset[str]
    allowed_origins: frozenset[str]
    public_paths: frozenset[str] = field(default=PUBLIC_API_PATHS)

    @classmethod
    def for_local(
        cls, *, token: str, host: str, port: int, extra_origins: Iterable[str] = ()
    ) -> AccessPolicy:
        names = {host, "localhost"} if host == "127.0.0.1" else {host}
        hosts = {f"[{name}]:{port}" if ":" in name else f"{name}:{port}" for name in names}
        origins = {f"http://{value}" for value in hosts} | {
            origin.rstrip("/") for origin in extra_origins
        }
        return cls(token=token, allowed_hosts=frozenset(hosts), allowed_origins=frozenset(origins))

    def token_matches(self, authorization: str) -> bool:
        scheme, _, credential = authorization.partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(
            credential.strip().encode(), self.token.encode()
        )


class LocalAccessMiddleware:
    def __init__(
        self, app: ASGIApp, policy: AccessPolicy, max_body_bytes: int, connections: Connections
    ) -> None:
        self.app = app
        self.policy = policy
        self.max_body_bytes = max_body_bytes
        self.connections = connections

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        headers = Headers(scope=scope)
        path: str = scope["path"]
        is_api = path.startswith(API_PREFIX)
        rejection = self._check(headers, path, is_api, scope.get("method"))
        if rejection is None and path == MCP_PATH:
            grant = self.connections.authorize(headers.get("authorization", ""))
            if grant is None:
                rejection = 401, "not_paired", "Pair this client in Agent review."
            else:
                scope["state"]["grant"] = grant

        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                response_headers = MutableHeaders(scope=message)
                response_headers["x-request-id"] = request_id
                response_headers["x-content-type-options"] = "nosniff"
                response_headers["referrer-policy"] = "no-referrer"
                response_headers["cross-origin-opener-policy"] = "same-origin"
                response_headers["cross-origin-resource-policy"] = "same-origin"
                if is_api:
                    response_headers["cache-control"] = "no-store"
                    response_headers.setdefault(
                        "content-security-policy", "default-src 'none'; frame-ancestors 'none'"
                    )
                else:
                    response_headers["content-security-policy"] = UI_CONTENT_SECURITY_POLICY
                    response_headers["x-frame-options"] = "DENY"
            await send(message)

        if rejection is None:
            try:
                await self.app(scope, receive, send_with_headers)
                return
            except Exception:
                # Starlette's outer error handler re-raises exceptions to the server logger.
                # Neither exception strings nor SQL parameters belong in application logs.
                logger.error("Unhandled application error for request %s", request_id)
                if started:
                    raise RuntimeError("Response interrupted") from None
                rejection = 500, "internal_error", "an unexpected error occurred"
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        status, code, message = rejection
        body = json.dumps(error_body(code, message, request_id)).encode()
        await send_with_headers(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    def _check(
        self, headers: Headers, path: str, is_api: bool, method: str | None
    ) -> tuple[int, str, str] | None:
        if headers.get("host", "").lower() not in self.policy.allowed_hosts:
            return 400, "invalid_host", "the request was sent to an unexpected host name"
        origin = headers.get("origin")
        if origin is not None and origin.rstrip("/") not in self.policy.allowed_origins:
            return 403, "invalid_origin", "requests from other sites are not allowed"
        if headers.get("sec-fetch-site") == "cross-site":
            return 403, "invalid_origin", "requests from other sites are not allowed"
        if (
            is_api
            and path != MCP_PATH
            and path not in self.policy.public_paths
            and not self.policy.token_matches(headers.get("authorization", ""))
        ):
            return 401, "unauthorized", "Open QuantCompile from the current start-up link."
        length = headers.get("content-length", "0")
        if not length.isascii() or not length.isdigit() or len(length) > 12:
            return 400, "invalid_length", "Invalid request length."
        if "transfer-encoding" in headers or (path == MCP_PATH and not int(length)):
            return 400, "invalid_length", "A fixed-length request is required."
        limit = 512 * 1024 if path == MCP_PATH else self.max_body_bytes
        if (
            method == "POST"
            and _DATASET_UPLOAD.fullmatch(path)
            and headers.get("content-type", "").partition(";")[0].lower() == "multipart/form-data"
        ):
            limit = MAX_PARQUET_BYTES + REQUEST_OVERHEAD_BYTES
        if int(length) > limit:
            return 413, "too_large", f"requests are limited to {limit} bytes"
        return None
