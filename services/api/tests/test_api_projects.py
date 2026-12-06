from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from quantcompile.persistence.database import head_revision


def _create(client: TestClient, name: str, description: str = "") -> dict[str, Any]:
    response = client.post("/api/v1/projects", json={"name": name, "description": description})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def test_project_lifecycle(client: TestClient) -> None:
    created = _create(client, "  Momentum   replication ", "Daily crypto study")
    assert created["name"] == "Momentum replication"
    assert created["archived"] is False
    assert created["created_at"].endswith("Z")

    project_id = created["id"]
    assert client.get(f"/api/v1/projects/{project_id}").json() == created

    renamed = client.patch(f"/api/v1/projects/{project_id}", json={"name": "Momentum v2"}).json()
    assert renamed["name"] == "Momentum v2"
    assert renamed["description"] == "Daily crypto study"
    assert renamed["updated_at"] >= created["updated_at"]

    archived = client.patch(f"/api/v1/projects/{project_id}", json={"archived": True}).json()
    assert archived["archived"] is True
    assert client.get("/api/v1/projects").json()["total"] == 0
    listed = client.get("/api/v1/projects", params={"include_archived": True}).json()
    assert [item["id"] for item in listed["items"]] == [project_id]

    refused = client.delete(f"/api/v1/projects/{project_id}", params={"confirm_name": "wrong"})
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "confirmation_mismatch"
    deleted = client.delete(
        f"/api/v1/projects/{project_id}", params={"confirm_name": "Momentum v2"}
    )
    assert deleted.status_code == 204
    missing = client.get(f"/api/v1/projects/{project_id}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "project_not_found"


def test_projects_are_listed_newest_first_with_pagination(client: TestClient) -> None:
    ids = [_create(client, f"Project {index}")["id"] for index in range(3)]
    page = client.get("/api/v1/projects", params={"limit": 2}).json()
    assert page["total"] == 3
    assert [item["id"] for item in page["items"]] == ids[::-1][:2]
    rest = client.get("/api/v1/projects", params={"limit": 2, "offset": 2}).json()
    assert [item["id"] for item in rest["items"]] == [ids[0]]


def test_invalid_project_requests_are_explained(client: TestClient) -> None:
    for body in ({"name": ""}, {"name": "x" * 201}, {"name": "ok", "owner": "x"}, {}):
        response = client.post("/api/v1/projects", json=body)
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "invalid_request"
        assert error["details"]["errors"]
    blank = client.post("/api/v1/projects", json={"name": "   "})
    assert blank.json()["error"]["code"] == "invalid_name"
    assert client.get("/api/v1/projects", params={"limit": 0}).status_code == 422


def test_settings_report_storage_and_limits(client: TestClient) -> None:
    settings = client.get("/api/v1/settings").json()
    assert settings["telemetry"] == "off"
    assert settings["schema_revision"] == head_revision()
    assert settings["data_dir"]
    assert settings["limits"]["max_pdf_pages"] == 1000


def test_unknown_job_is_not_found(client: TestClient) -> None:
    response = client.get("/api/v1/jobs/unknown")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "job_not_found"
