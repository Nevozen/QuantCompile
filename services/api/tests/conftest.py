from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings
from quantcompile.workspace import Workspace

TOKEN = "test-launch-token"
BASE_URL = "http://127.0.0.1:8765"
DEV_ORIGIN = "http://localhost:5173"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", job_workers=1)


@pytest.fixture
def workspace(settings: Settings) -> Iterator[Workspace]:
    opened = open_application(settings)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def policy() -> AccessPolicy:
    return AccessPolicy.for_local(
        token=TOKEN, host="127.0.0.1", port=8765, extra_origins=[DEV_ORIGIN]
    )


@pytest.fixture
def client(workspace: Workspace, policy: AccessPolicy) -> Iterator[TestClient]:
    app = create_app(workspace, policy)
    with TestClient(
        app, base_url=BASE_URL, headers={"Authorization": f"Bearer {TOKEN}"}
    ) as test_client:
        yield test_client


@pytest.fixture
def approved_example(client: TestClient) -> tuple[str, str]:
    """Project and specification revision IDs after explicit review of the example's costs."""
    project_id = client.post("/api/v1/projects/sample").json()["id"]
    [spec] = client.get(f"/api/v1/projects/{project_id}/specifications").json()["items"]
    url = f"/api/v1/specifications/{spec['id']}/revisions"
    document = client.get(f"{url}/1").json()["content"]
    for assumption in document["assumptions"]:
        assumption["status"] = "approved"
    revision = client.post(url, json={"content_text": json.dumps(document), "base_revision": 1})
    approval = client.post(
        f"{url}/2/approve",
        json={"content_sha256": revision.json()["content_sha256"], "approved_by": "Fixture"},
    )
    assert approval.status_code == 200, approval.text
    return project_id, approval.json()["id"]
