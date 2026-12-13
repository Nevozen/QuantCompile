"""An adapter can propose text but cannot approve, run or replace research artifacts."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quantcompile.agents import bridge, proposals
from quantcompile.errors import InvalidRequestError
from quantcompile.jobs.manager import JobCancelledError, JobContext, JobFailedError
from quantcompile.workspace import Workspace


def _finish(client: TestClient, path: str) -> dict[str, Any]:
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        result: dict[str, Any] = client.get(path).json()
        if result["job"]["state"] not in {"queued", "running"}:
            return result
        time.sleep(0.04)
    raise AssertionError("agent session did not finish")


def _request(client: TestClient, root: str, task: str, target: str) -> tuple[str, dict[str, Any]]:
    res = client.post(f"{root}/agents", json={"task": task, "target_id": target})
    assert res.status_code == 202, res.text
    path = f"{root}/agents/{res.json()['job']['id']}"
    result = _finish(client, path)
    assert result["job"]["state"] == "succeeded", result["job"]
    return path, result


def _review(client: TestClient, path: str, sha: str, decision: str = "stage") -> dict[str, Any]:
    result: dict[str, Any] = client.post(
        f"{path}/review", json={"reviewer": "Test", "decision": decision, "content_sha256": sha}
    ).json()
    return result


def test_local_adapter_through_review_and_run_explanation(
    client: TestClient, example_run: tuple[str, dict[str, str]]
) -> None:
    runs, config = example_run
    root = runs.removesuffix("/runs")
    [paper] = client.get(f"{root}/papers").json()["items"]
    [spec] = client.get(f"{root}/specifications").json()["items"]
    revision = next(row for row in spec["revisions"] if row["status"] == "approved")
    assert client.get("/api/v1/providers").json()["example_sha256"] == paper["sha256"]
    path, proposal = _request(client, root, "analysis", paper["id"])
    evidence = json.loads(proposal["candidate"]["text"])["findings"]["entry_rules"]["evidence"]
    assert evidence[0]["page"] == 2
    assert not client.get(f"/api/v1/papers/{paper['id']}/analyses").json()["items"]
    assert _review(client, path, "0" * 64)["error"]["code"] == "stale_proposal"
    reviewed = _review(client, path, proposal["content_sha256"])
    analysis = client.get(f"/api/v1/analyses/{reviewed['artifact_id']}").json()
    assert (analysis["status"], analysis["origin"], analysis["issues"]) == ("draft", "agent", [])
    assert _review(client, path, proposal["content_sha256"])["error"]["code"] == "already_decided"
    path, proposal = _request(client, root, "specification", paper["id"])
    assert "unapproved_assumption" in proposal["candidate"]["blockers"]
    saved = _review(client, path, proposal["content_sha256"])
    draft = client.get(f"/api/v1/specifications/{saved['artifact_id']}/revisions/1").json()
    assert draft["status"] == "draft"
    assert draft["approval_blockers"]
    path, proposal = _request(client, root, "code", revision["id"])
    assert client.get(path.replace(root, "/api/v1/projects/elsewhere")).status_code == 404
    assert len(client.get(f"{root}/strategies").json()["items"]) == 1
    saved = _review(client, path, proposal["content_sha256"])
    code = client.get(f"{root}/strategies/{saved['artifact_id']}").json()
    assert (code["version"], code["status"], code["origin"]) == (2, "draft", "agent")
    assert client.get(runs).json()["total"] == 0
    preview = client.post(f"{runs}/preview", json=config).json()
    review = preview["review"]
    run = client.post(
        runs,
        json={
            "approval_id": review["approval_id"],
            "expires_at": review["expires_at"],
            "content_sha256": preview["content_sha256"],
            "approved_by": "Test",
            "request": config,
        },
    ).json()["job"]
    _finish(client, f"{runs}/{run['id']}")
    _, result = _request(client, root, "explanation", run["id"])
    assert "buy and hold" in result["candidate"]["text"]
    assert (
        result["binding"]["target_sha256"]
        == client.get(f"{runs}/{run['id']}").json()["manifest"]["results_sha256"]
    )
    assert len(client.get(f"{root}/agents").json()["items"]) == 4
    events = client.get(f"{root}/agents/events").json()["items"]
    after = client.get(f"{root}/agents/events", params={"after": events[2]["cursor"]})
    assert after.json()["items"] == events[3:]
    assert "SMA(" not in after.text


def test_rejected_stale_or_invalid_output_cannot_change_history(
    client: TestClient,
    workspace: Workspace,
    approved_example: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, revision = approved_example
    root = f"/api/v1/projects/{project}"
    [paper] = client.get(f"{root}/papers").json()["items"]
    path, candidate = _request(client, root, "code", revision)
    other, second = _request(client, root, "code", revision)
    _review(client, path, candidate["content_sha256"])
    assert _review(client, other, second["content_sha256"])["error"]["code"] == "stale_target"
    assert _review(client, other, second["content_sha256"], "dismiss")["decision"] == "dismiss"
    assert len(client.get(f"{root}/strategies").json()["items"]) == 1
    with workspace.sessions() as session:
        body = proposals.AgentRequest(task="specification", target_id=paper["id"])
        bound = proposals.bind(session, project, body, "fixture")
        [spec] = client.get(f"{root}/specifications").json()["items"]
        obj = client.get(f"/api/v1/specifications/{spec['id']}/revisions/1").json()["content"]
        obj["assumptions"][0]["status"] = "approved"
        with pytest.raises(InvalidRequestError, match="decisions"):
            proposals.validate(session, project, bound, obj)
    monkeypatch.setattr(bridge, "invoke", lambda *_: {"approval": {"status": "approved"}})
    job = client.post(f"{root}/agents", json=body.model_dump()).json()["job"]
    failed = _finish(client, f"{root}/agents/{job['id']}")
    assert failed["job"]["error_code"] == "invalid_evidence_or_schema"
    assert failed["candidate"] is None
    assert len(client.get(f"{root}/specifications").json()["items"]) == 1


@pytest.mark.parametrize("mode", ["cancel", "truncated", "oversize", "timeout", "wrong_id"])
def test_bridge_lifecycle(tmp_path: Path, mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    event = threading.Event()
    job = JobContext("task", "agent", "p", {}, 1, event, lambda *_: None)
    script = tmp_path / "probe.mts"
    monkeypatch.setattr(bridge, "SCRIPT", script)
    started = "console.log(JSON.stringify({version:1,id:'task',event:'session_started'}));"
    script.write_text(
        {
            "truncated": started,
            "oversize": "console.log('x'.repeat(300000));",
            "wrong_id": started.replace("task", "other"),
            "timeout": "setTimeout(()=>{},30000);",
            "cancel": started + "setTimeout(()=>{},30000);",
        }[mode],
        encoding="utf-8",
    )
    if mode == "cancel":
        with pytest.raises(JobCancelledError):
            bridge.invoke(job, "analysis", {}, lambda _: event.set())
    else:
        if mode == "timeout":
            monkeypatch.setattr(bridge, "TIMEOUT", 0.25)
        with pytest.raises(JobFailedError) as error:
            bridge.invoke(job, "analysis", {}, lambda _: None)
        assert error.value.code == ("bridge_timeout" if mode == "timeout" else "bridge_protocol")
