from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.workspace import Workspace

BASE_URL = "http://127.0.0.1:8765"
DEV_ORIGIN = "http://localhost:5173"


def _error_code(response: object) -> str:
    code: str = response.json()["error"]["code"]  # type: ignore[attr-defined]
    return code


def test_health_is_public_and_minimal(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Authorization": ""})
    assert response.status_code == 200
    assert set(response.json()) == {"status", "version"}


@pytest.mark.parametrize(
    "authorization",
    ["", "Bearer wrong", "Basic test-launch-token", "test-launch-token"],
)
def test_api_requires_the_launch_token(client: TestClient, authorization: str) -> None:
    response = client.get("/api/v1/projects", headers={"Authorization": authorization})
    assert response.status_code == 401
    assert _error_code(response) == "unauthorized"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


@pytest.mark.parametrize("host", ["evil.example:8765", "127.0.0.1:9999", "attacker.localhost"])
def test_unexpected_host_headers_are_rejected(client: TestClient, host: str) -> None:
    response = client.get("/api/v1/health", headers={"Host": host})
    assert response.status_code == 400
    assert _error_code(response) == "invalid_host"


def test_localhost_alias_is_accepted(client: TestClient) -> None:
    assert client.get("/api/v1/projects", headers={"Host": "localhost:8765"}).status_code == 200


@pytest.mark.parametrize("origin", ["https://evil.example", "http://127.0.0.1:9999", "null"])
def test_foreign_origins_are_rejected(client: TestClient, origin: str) -> None:
    response = client.post("/api/v1/projects", json={"name": "x"}, headers={"Origin": origin})
    assert response.status_code == 403
    assert _error_code(response) == "invalid_origin"
    assert client.get("/api/v1/projects").json()["total"] == 0


def test_cross_site_fetch_metadata_is_rejected(client: TestClient) -> None:
    response = client.get("/api/v1/projects", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


@pytest.mark.parametrize("origin", [BASE_URL, "http://localhost:8765", DEV_ORIGIN])
def test_app_and_development_origins_are_accepted(client: TestClient, origin: str) -> None:
    response = client.post("/api/v1/projects", json={"name": "x"}, headers={"Origin": origin})
    assert response.status_code == 201


def test_cors_preflight_is_never_approved(client: TestClient) -> None:
    response = client.options(
        "/api/v1/projects",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers


def test_api_responses_carry_protective_headers(client: TestClient) -> None:
    response = client.get("/api/v1/projects")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_reject_unknown_length_upload_before_parsing(client: TestClient) -> None:
    response = client.post(
        "/api/v1/projects",
        content=iter([b'{"name":', b'"example"}']),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert _error_code(response) == "invalid_length"
    assert client.get("/api/v1/projects").json()["total"] == 0


def test_unexpected_request_failure_keeps_private_values_out_of_logs(
    workspace: Workspace, policy: AccessPolicy, caplog: pytest.LogCaptureFixture
) -> None:
    app = create_app(workspace, policy)

    @app.get("/api/v1/problem")
    def fail() -> None:
        raise RuntimeError("private research contents")

    with TestClient(app, base_url=BASE_URL) as browser:
        response = browser.get(
            "/api/v1/problem", headers={"Authorization": f"Bearer {policy.token}"}
        )
    assert response.status_code == 500
    assert _error_code(response) == "internal_error"
    assert response.headers["x-request-id"] in caplog.text
    assert "private research contents" not in response.text + caplog.text
    assert policy.token not in response.text + caplog.text
    assert response.headers["cache-control"] == "no-store"


def test_interactive_docs_and_schema_are_not_served(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_unknown_api_routes_return_the_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/nothing-here")
    assert response.status_code == 404
    assert _error_code(response) == "not_found"


def test_ui_is_served_with_spa_fallback_and_without_traversal(
    workspace: Workspace, policy: AccessPolicy, tmp_path: Path
) -> None:
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<!doctype html><title>QuantCompile</title>")
    (ui / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("secret")
    app = create_app(workspace, policy, ui_dir=ui)
    with TestClient(app, base_url=BASE_URL) as client:
        asset = client.get("/assets/app.js")
        assert asset.text == "console.log(1)"
        page = client.get("/projects/123")
        assert "QuantCompile" in page.text
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["x-frame-options"] == "DENY"
        assert "secret" not in client.get("/../secret.txt").text
        assert "secret" not in client.get("/%2e%2e/secret.txt").text
        assert client.get("/api/v1/missing").status_code == 401
