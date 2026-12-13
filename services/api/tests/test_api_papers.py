from __future__ import annotations

import io
import time
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings
from quantcompile.workspace import Workspace
from quantcompile_fixtures.catalog import SMA_CROSSOVER_PAPER
from quantcompile_fixtures.paths import PAPERS_DIR

FIXTURE_PDF = PAPERS_DIR / SMA_CROSSOVER_PAPER.pdf_filename
BASE_URL = "http://127.0.0.1:8765"
TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}


def _project(client: TestClient, name: str = "Paper study") -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201
    project_id: str = response.json()["id"]
    return project_id


def _upload(
    client: TestClient, project_id: str, data: bytes, name: str = "sma crossover.pdf"
) -> Any:
    return client.post(
        f"/api/v1/projects/{project_id}/papers",
        files={"file": (name, data, "application/pdf")},
    )


def _wait(client: TestClient, paper_id: str, timeout: float = 30) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        paper: dict[str, Any] = client.get(f"/api/v1/papers/{paper_id}").json()
        if paper["extraction"]["status"] in TERMINAL:
            return paper
        time.sleep(0.05)
    raise AssertionError("extraction did not finish")


def _encrypted_pdf() -> bytes:
    writer = PdfWriter(clone_from=io.BytesIO(FIXTURE_PDF.read_bytes()))
    writer.encrypt(user_password="secret", algorithm="AES-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_import_extracts_pages_with_labels_and_keeps_the_original(client: TestClient) -> None:
    project_id = _project(client)
    pdf = FIXTURE_PDF.read_bytes()
    response = _upload(client, project_id, pdf, name="..\\..\\evil/sma crossover.pdf")
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["original_filename"] == "sma crossover.pdf"
    assert created["title"] == "sma crossover"
    assert created["extraction"]["status"] in {"queued", "running", "succeeded"}

    paper = _wait(client, created["id"])
    assert paper["extraction"]["status"] == "succeeded"
    assert paper["page_count"] == 3
    assert paper["needs_ocr"] is False
    assert paper["extractor"].startswith("pypdf ")
    assert paper["title"] == SMA_CROSSOVER_PAPER.title
    assert paper["title_source"] == "pdf_metadata"
    assert paper["size_bytes"] == len(pdf)

    pages = client.get(f"/api/v1/papers/{created['id']}/pages").json()["items"]
    assert [(page["number"], page["label"]) for page in pages] == [(1, "12"), (2, "13"), (3, "14")]
    page = client.get(f"/api/v1/papers/{created['id']}/pages/2").json()
    assert pages[1]["characters"] == len(page["text"])
    assert "The fast average uses n = 20 days" in " ".join(page["text"].split())
    missing = client.get(f"/api/v1/papers/{created['id']}/pages/4")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "page_not_found"
    assert client.get(f"/api/v1/papers/{created['id']}/pages/0").status_code == 422

    original = client.get(f"/api/v1/papers/{created['id']}/file")
    assert original.content == pdf
    assert "content-encoding" not in original.headers
    assert original.headers["content-type"] == "application/pdf"
    assert original.headers["content-disposition"].startswith("inline")
    assert "sandbox" in original.headers["content-security-policy"]

    listed = client.get(f"/api/v1/projects/{project_id}/papers").json()["items"]
    assert [item["id"] for item in listed] == [created["id"]]
    assert listed[0]["extraction"] == paper["extraction"]


def test_duplicate_pdf_is_detected_within_a_project_only(client: TestClient) -> None:
    project_id = _project(client)
    pdf = FIXTURE_PDF.read_bytes()
    first = _upload(client, project_id, pdf).json()
    duplicate = _upload(client, project_id, pdf, name="copy.pdf")
    assert duplicate.status_code == 409
    error = duplicate.json()["error"]
    assert error["code"] == "duplicate_paper"
    assert error["details"]["paper_id"] == first["id"]
    other = _upload(client, _project(client, "Other"), pdf)
    assert other.status_code == 201


@pytest.mark.parametrize(
    ("data", "status", "code"),
    [
        pytest.param(b"not a pdf at all", 422, "not_a_pdf", id="not-a-pdf"),
        pytest.param(b"", 422, "not_a_pdf", id="empty"),
    ],
)
def test_invalid_uploads_are_rejected_before_storage(
    client: TestClient, workspace: Workspace, data: bytes, status: int, code: str
) -> None:
    response = _upload(client, _project(client), data, name="paper.pdf")
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert list(workspace.artifacts.digests()) == []


def test_oversized_upload_is_rejected(settings: Settings) -> None:
    small = replace(settings, max_pdf_bytes=4096)
    workspace = open_application(small)
    policy = AccessPolicy.for_local(token="t", host="127.0.0.1", port=8765)
    try:
        app = create_app(workspace, policy)
        with TestClient(app, base_url=BASE_URL, headers={"Authorization": "Bearer t"}) as client:
            project_id = _project(client)
            response = _upload(client, project_id, FIXTURE_PDF.read_bytes())
            assert response.status_code == 413
            assert response.json()["error"]["code"] == "too_large"
            huge = client.post(
                f"/api/v1/projects/{project_id}/papers",
                content=b"x" * (4096 + 2 * 1024 * 1024),
                headers={"Content-Type": "multipart/form-data; boundary=x"},
            )
            assert huge.status_code == 413
        assert list(workspace.artifacts.digests()) == []
    finally:
        workspace.close()


def test_encrypted_pdf_fails_extraction_and_can_be_retried(client: TestClient) -> None:
    paper = _upload(client, _project(client), _encrypted_pdf()).json()
    finished = _wait(client, paper["id"])
    assert finished["extraction"]["status"] == "failed"
    assert finished["extraction"]["error_code"] == "encrypted_pdf"
    assert finished["page_count"] is None
    assert client.get(f"/api/v1/papers/{paper['id']}/pages").json()["items"] == []

    retried = client.post(f"/api/v1/papers/{paper['id']}/extraction")
    assert retried.status_code == 202
    assert retried.json()["extraction"]["job_id"] != finished["extraction"]["job_id"]
    again = _wait(client, paper["id"])
    assert again["extraction"]["error_code"] == "encrypted_pdf"
    job = client.get(f"/api/v1/jobs/{again['extraction']['job_id']}").json()
    assert job["attempt"] == 2


def test_scanned_pdf_is_flagged_as_needing_ocr(client: TestClient) -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    paper = _wait(client, _upload(client, _project(client), buffer.getvalue()).json()["id"])
    assert paper["extraction"]["status"] == "succeeded"
    assert paper["needs_ocr"] is True
    pages = client.get(f"/api/v1/papers/{paper['id']}/pages").json()["items"]
    assert pages[0]["warnings"] == ["no_text_layer"]


def test_rename_and_delete(client: TestClient) -> None:
    paper = _wait(client, _upload(client, _project(client), FIXTURE_PDF.read_bytes()).json()["id"])
    renamed = client.patch(f"/api/v1/papers/{paper['id']}", json={"title": "  SMA   paper "})
    assert renamed.json()["title"] == "SMA paper"
    assert renamed.json()["title_source"] == "user"
    assert client.delete(f"/api/v1/papers/{paper['id']}").status_code == 204
    assert client.get(f"/api/v1/papers/{paper['id']}").status_code == 404
    assert client.get(f"/api/v1/papers/{paper['id']}/pages/1").status_code == 404


def test_papers_survive_restart_and_orphans_are_reconciled(settings: Settings) -> None:
    policy = AccessPolicy.for_local(token="t", host="127.0.0.1", port=8765)
    headers = {"Authorization": "Bearer t"}
    workspace = open_application(settings)
    with TestClient(create_app(workspace, policy), base_url=BASE_URL, headers=headers) as client:
        project_id = _project(client)
        kept = _wait(client, _upload(client, project_id, FIXTURE_PDF.read_bytes()).json()["id"])
        removed = _wait(client, _upload(client, project_id, _encrypted_pdf()).json()["id"])
        assert client.delete(f"/api/v1/papers/{removed['id']}").status_code == 204
    assert len(list(workspace.artifacts.digests())) == 2
    workspace.close()

    reopened = open_application(settings)
    try:
        assert list(reopened.artifacts.digests()) == [kept["sha256"]]
        with TestClient(create_app(reopened, policy), base_url=BASE_URL, headers=headers) as client:
            paper = client.get(f"/api/v1/papers/{kept['id']}").json()
            assert paper["page_count"] == 3
            assert paper["extraction"]["status"] == "succeeded"
            assert client.get(f"/api/v1/papers/{kept['id']}/pages/3").json()["label"] == "14"
    finally:
        reopened.close()
