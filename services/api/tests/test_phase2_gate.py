"""Exercise preview, authorization, isolation, publication and recovery through the local API."""

from __future__ import annotations

import hashlib
import threading
import time
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.types import Message, Receive, Scope, Send

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.application import runs
from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings
from quantcompile.errors import ConflictError
from quantcompile.persistence.models import Approval, DatasetVersion, Job, Project
from quantcompile.strategies import signals
from quantcompile.workspace import Workspace


def test_writes_are_visible_before_the_success_response(
    workspace: Workspace, policy: AccessPolicy
) -> None:
    app = create_app(workspace, policy)
    visible: list[str] = []

    async def observe(scope: Scope, receive: Receive, send: Send) -> None:
        async def check(message: Message) -> None:
            if message["type"] == "http.response.start":
                with workspace.sessions() as other:
                    visible.extend(other.scalars(select(Project.name)))
            await send(message)

        await app(scope, receive, check)

    with TestClient(observe, base_url="http://127.0.0.1:8765") as browser:
        response = browser.post(
            "/api/v1/projects",
            headers={"Authorization": f"Bearer {policy.token}"},
            json={"name": "Immediately visible"},
        )
        assert response.status_code == 201
        assert visible == ["Immediately visible"]


def _approval(client: TestClient, url: str, request: dict[str, str]) -> dict[str, Any]:
    response = client.post(f"{url}/preview", json=request)
    assert response.status_code == 200, response.text
    preview = response.json()
    return {
        "request": request,
        "approval_id": preview["review"]["approval_id"],
        "expires_at": preview["review"]["expires_at"],
        "content_sha256": preview["content_sha256"],
        "approved_by": "Fixture reviewer",
    }


def _wait(client: TestClient, path: str) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(path).json()["job"]
        if job["state"] not in {"queued", "running"}:
            return job
        time.sleep(0.05)
    raise AssertionError("Backtest did not finish.")


def test_sample_approvals_determinism_and_recovery(
    client: TestClient,
    workspace: Workspace,
    settings: Settings,
    example_run: tuple[str, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")
    url, request = example_run
    approval = _approval(client, url, request)
    changed = {**approval, "request": {**request, "initial_cash": "5000"}}
    assert client.post(url, json=changed).json()["error"]["code"] == "stale_approval"
    expired = {**approval, "expires_at": "2000-01-01T00:00:00Z"}
    assert client.post(url, json=expired).json()["error"]["code"] == "expired_review"
    other = "/api/v1/projects/other/runs"
    assert client.post(f"{other}/preview", json=request).status_code == 404
    assert client.get(url).json()["total"] == 0
    submitted = client.post(url, json=approval)
    assert submitted.status_code == 202, submitted.text
    assert client.post(url, json=approval).json()["error"]["code"] == "used_review"
    run_id = submitted.json()["job"]["id"]
    path = f"{url}/{run_id}"
    assert _wait(client, path)["state"] == "succeeded"
    assert client.get(f"{other}/{run_id}/results").status_code == 404
    view = client.get(path).json()
    assert view["manifest"]["approval_sha256"] == approval["content_sha256"]
    assert view["manifest"]["bars"] == 731
    assert view["plan"]["execution"]["fee_bps"] == "10"
    assert view["plan"]["execution"]["slippage_bps"] == "5"
    assert view["plan"]["overrides"] == []
    response = client.get(f"{path}/results")
    assert response.status_code == 200, response.text[:200]
    digest = hashlib.sha256(response.content).hexdigest()
    assert view["manifest"]["results_sha256"] == digest
    portfolio = response.json()["strategy"]
    assert len(portfolio["trades"]) == 4
    assert len(portfolio["fills"]) == 9
    assert Decimal(portfolio["points"][-1]["equity"]).quantize(Decimal("0.01")) == Decimal(
        "14993.94"
    )
    assert response.json()["benchmark"]["fills"][0]["bar"] == 51
    repeated = client.post(url, json=_approval(client, url, request)).json()["job"]["id"]
    assert _wait(client, f"{url}/{repeated}")["state"] == "succeeded"
    assert client.get(f"{url}/{repeated}/results").content == response.content
    assert client.get(url, params={"limit": 1}).json()["total"] == 2
    with workspace.sessions() as session:
        assert session.scalar(select(Approval).where(Approval.artifact_id == run_id)) is not None
    workspace.close()
    restarted = open_application(settings)
    try:
        with restarted.sessions() as session:
            job = runs.get_run(session, view["job"]["project_id"], run_id)
            assert runs.results(restarted, job) == response.content
            restarted.artifacts.path(digest).write_bytes(b"corrupt")
            with pytest.raises(ConflictError, match="integrity"):
                runs.results(restarted, job)
    finally:
        restarted.close()


def test_changed_primary_evidence_prevents_serving_and_reusing_approval(
    client: TestClient, example_run: tuple[str, dict[str, str]], workspace: Workspace
) -> None:
    url, request = example_run
    approval = _approval(client, url, request)
    [paper] = client.get(url.removesuffix("/runs") + "/papers").json()["items"]
    workspace.artifacts.path(paper["sha256"]).write_bytes(b"damaged study")
    original = client.get(f"/api/v1/papers/{paper['id']}/file")
    assert original.json()["error"]["code"] == "paper_changed"
    assert client.post(url, json=approval).json()["error"]["code"] == "source_changed"
    assert client.get(url).json()["total"] == 0


def test_restricted_window_and_execution_overrides(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    workspace: Workspace,
) -> None:
    url, request = example_run
    partial = {
        **request,
        "start": "2020-02-01T00:00:00Z",
        "end": "2020-06-01T00:00:00Z",
        "fee_bps": "0",
        "position_fraction": "0.25",
        "missing_bar_policy": "stop",
    }
    approval = _approval(client, url, partial)
    run = client.post(url, json=approval).json()
    assert len(run["plan"]["overrides"]) == 2
    path = f"{url}/{run['job']['id']}"
    assert _wait(client, path)["state"] == "succeeded"
    points = client.get(f"{path}/results").json()["strategy"]["points"]
    assert points[0]["timestamp"] == partial["start"]
    assert points[-1]["timestamp"] == partial["end"]
    with workspace.sessions.begin() as session:
        data = session.get(DatasetVersion, request["dataset_id"])
        assert data is not None
        data.declaration = {**data.declaration, "symbol": "OTHER"}
    mismatch = client.post(f"{url}/preview", json=request)
    assert mismatch.json()["error"]["code"] == "market_mismatch"


def test_cancellation_and_failure_do_not_publish_results(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, request = example_run
    entered = threading.Event()

    def pause(source: str, spec: dict[str, Any], cancel: threading.Event) -> None:
        entered.set()
        assert cancel.wait(10)

    monkeypatch.setattr(signals, "preflight", pause)
    run = client.post(url, json=_approval(client, url, request)).json()
    job_id = run["job"]["id"]
    path = f"{url}/{job_id}"
    assert entered.wait(10)
    assert client.get(f"{path}/results").status_code == 409
    assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 200
    assert _wait(client, path)["state"] == "cancelled"
    assert client.post(f"/api/v1/jobs/{job_id}/retry").status_code == 409
    assert client.get(path).json()["manifest"] is None
    with workspace.sessions() as session:
        assert session.scalar(select(Job.result).where(Job.id == job_id)) is None
    short = {**request, "end": "2020-01-02T00:00:00Z"}
    failed = client.post(url, json=_approval(client, url, short)).json()
    path = f"{url}/{failed['job']['id']}"
    job = _wait(client, path)
    assert job["state"] == "failed"
    assert job["error_code"] == "insufficient_data"
    assert client.get(f"{path}/results").status_code == 409
    assert client.get(url).json()["total"] == 2


def test_approved_edits_never_use_the_offline_path(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, request = example_run
    strategies = url.removesuffix("/runs") + "/strategies"
    revision = client.get(strategies).json()["items"][0]["specification_revision_id"]
    edited = client.post(
        strategies,
        json={
            "specification_revision_id": revision,
            "base_version": 1,
            "source": signals.SMA_SOURCE + "# require the worker\n",
        },
    ).json()
    custom = {**request, "strategy_id": edited["id"]}
    assert client.post(f"{url}/preview", json=custom).status_code == 409
    preview = _approval(client, url, request)
    client.post(
        f"{strategies}/{edited['id']}/review",
        json={
            "reviewer": "Reviewer",
            "decision": "approved",
            "content_sha256": edited["content_sha256"],
        },
    )
    assert client.post(url, json=preview).status_code == 409
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")
    submitted = client.post(url, json=_approval(client, url, custom)).json()
    path = f"{url}/{submitted['job']['id']}"
    job = _wait(client, path)
    assert job["error_code"] == "docker_unavailable"
    assert client.get(f"{path}/results").status_code == 409
