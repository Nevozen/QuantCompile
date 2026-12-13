"""Phase 1 gate (PLAN.md §10): create a project, import a PDF, inspect page text, manually create
a versioned specification, restart the application and recover all data."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from typing import Any

from fastapi.testclient import TestClient

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings
from quantcompile.persistence.models import Job
from quantcompile_fixtures.paths import PAPERS_DIR, SPECIFICATIONS_DIR, SYNTHETIC_DATASETS_DIR

BASE_URL = "http://127.0.0.1:8765"
POLICY = AccessPolicy.for_local(token="t", host="127.0.0.1", port=8765)
PDF = PAPERS_DIR / "synthetic-sma-crossover.pdf"
SPEC = SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json"


@contextmanager
def running(settings: Settings) -> Iterator[TestClient]:
    """One application lifetime: open the data directory, serve, shut down."""
    workspace = open_application(settings)
    try:
        app = create_app(workspace, POLICY)
        with TestClient(app, base_url=BASE_URL, headers={"Authorization": "Bearer t"}) as client:
            yield client
    finally:
        workspace.close()


def _wait(client: TestClient, paper_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        paper: dict[str, Any] = client.get(f"/api/v1/papers/{paper_id}").json()
        if paper["extraction"]["status"] not in {"queued", "running"}:
            return paper
        time.sleep(0.05)
    raise AssertionError("extraction did not finish")


def test_bundled_sample_matches_the_fixtures() -> None:
    sample = files("quantcompile.sample")
    assert sample.joinpath(PDF.name).read_bytes() == PDF.read_bytes()
    assert sample.joinpath(SPEC.name).read_bytes() == SPEC.read_bytes()
    csv = SYNTHETIC_DATASETS_DIR / "syn-usd-1d.csv"
    assert sample.joinpath(csv.name).read_bytes() == csv.read_bytes()


def test_sample_project_works_offline(settings: Settings) -> None:
    with running(settings) as client:
        created = client.post("/api/v1/projects/sample")
        assert created.status_code == 201, created.text
        project = created.json()
        assert project["name"].startswith("Example")
        [dataset] = client.get(f"/api/v1/projects/{project['id']}/datasets").json()["items"]
        assert dataset["declaration"]["symbol"] == "SYN/USD"
        [paper] = client.get(f"/api/v1/projects/{project['id']}/papers").json()["items"]
        assert (paper["extraction"]["status"], paper["page_count"]) == ("succeeded", 3)
        [spec] = client.get(f"/api/v1/projects/{project['id']}/specifications").json()["items"]
        revision = client.get(f"/api/v1/specifications/{spec['id']}/revisions/1").json()
        assert revision["issues"] == []
        assert {issue["code"] for issue in revision["approval_blockers"]} == {
            "unapproved_assumption",
            "unresolved_missing_input",
        }


def test_phase1_workflow_survives_a_restart(settings: Settings) -> None:
    with running(settings) as client:
        project_id = client.post(
            "/api/v1/projects", json={"name": "Gate", "description": "Phase 1 gate"}
        ).json()["id"]
        paper_id = client.post(
            f"/api/v1/projects/{project_id}/papers",
            files={"file": (PDF.name, PDF.read_bytes(), "application/pdf")},
        ).json()["id"]
        paper = _wait(client, paper_id)
        page = client.get(f"/api/v1/papers/{paper_id}/pages/2").json()
        assert page["label"] == "13"

        spec = json.loads(SPEC.read_text("utf-8"))
        spec["source"]["paper_id"] = paper_id
        spec_id = client.post(
            f"/api/v1/projects/{project_id}/specifications",
            json={"name": "Gate spec", "paper_id": paper_id, "content_text": json.dumps(spec)},
        ).json()["id"]
        for assumption in spec["assumptions"]:
            assumption["status"] = "approved"
        second = client.post(
            f"/api/v1/specifications/{spec_id}/revisions",
            json={"content_text": json.dumps(spec), "base_revision": 1},
        ).json()
        client.post(
            f"/api/v1/specifications/{spec_id}/revisions/2/approve",
            json={"content_sha256": second["content_sha256"], "approved_by": "Gate"},
        )
        template = client.get(f"/api/v1/papers/{paper_id}/analyses/template").json()["content"]
        analysis = client.post(
            f"/api/v1/papers/{paper_id}/analyses",
            json={"content": template, "base_revision": None},
        ).json()
        before = {
            "project": client.get(f"/api/v1/projects/{project_id}").json(),
            "paper": client.get(f"/api/v1/papers/{paper_id}").json(),
            "page": page,
            "spec": client.get(f"/api/v1/specifications/{spec_id}").json(),
            "revision": client.get(f"/api/v1/specifications/{spec_id}/revisions/2").json(),
            "analysis": client.get(f"/api/v1/analyses/{analysis['id']}").json(),
            "pdf": client.get(f"/api/v1/papers/{paper_id}/file").content,
        }
    assert before["paper"] == paper

    with running(settings) as client:
        after = {
            "project": client.get(f"/api/v1/projects/{project_id}").json(),
            "paper": client.get(f"/api/v1/papers/{paper_id}").json(),
            "page": client.get(f"/api/v1/papers/{paper_id}/pages/2").json(),
            "spec": client.get(f"/api/v1/specifications/{spec_id}").json(),
            "revision": client.get(f"/api/v1/specifications/{spec_id}/revisions/2").json(),
            "analysis": client.get(f"/api/v1/analyses/{analysis['id']}").json(),
            "pdf": client.get(f"/api/v1/papers/{paper_id}/file").content,
        }
    assert after == before
    assert after["revision"]["status"] == "approved"
    assert after["pdf"] == PDF.read_bytes()


def test_extraction_cut_off_by_a_crash_is_interrupted_and_can_be_retried(
    settings: Settings,
) -> None:
    with running(settings) as client:
        project_id = client.post("/api/v1/projects", json={"name": "Crash"}).json()["id"]
        paper = client.post(
            f"/api/v1/projects/{project_id}/papers",
            files={"file": (PDF.name, PDF.read_bytes(), "application/pdf")},
        ).json()
        _wait(client, paper["id"])

    crashed = open_application(settings)
    with crashed.sessions.begin() as session:
        job = session.get(Job, paper["extraction"]["job_id"])
        assert job is not None
        job.state, job.finished_at = "running", None
    crashed.engine.dispose()

    with running(settings) as client:
        current = client.get(f"/api/v1/papers/{paper['id']}").json()
        assert current["extraction"]["status"] == "interrupted"
        assert current["extraction"]["error_code"] == "interrupted"
        client.post(f"/api/v1/papers/{paper['id']}/extraction")
        retried = _wait(client, paper["id"])
        assert retried["extraction"]["status"] == "succeeded"
        job = client.get(f"/api/v1/jobs/{retried['extraction']['job_id']}").json()
        assert job["attempt"] == 2
