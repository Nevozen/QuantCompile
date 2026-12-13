"""Exercise preview, authorization, isolation, publication and recovery through the local API."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.types import Message, Receive, Scope, Send

from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.application import runs
from quantcompile.application.bootstrap import open_application
from quantcompile.backtesting.engine import evaluate
from quantcompile.backtesting.models import RESULTS
from quantcompile.backtesting.plans import RunPlan
from quantcompile.cli import main
from quantcompile.config import Settings
from quantcompile.errors import ConflictError, InvalidRequestError
from quantcompile.persistence.models import (
    Approval,
    DatasetVersion,
    Job,
    Project,
    SpecificationRevision,
)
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


def _wait(client: TestClient, path: str, timeout: float = 20) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(path).json()["job"]
        if job["state"] not in {"queued", "running"}:
            return job
        time.sleep(0.05)
    raise AssertionError("Backtest did not finish.")


def test_indexed_execution_streams_exact_results_and_verifies_requested_pages(
    client: TestClient,
    workspace: Workspace,
    example_run: tuple[str, dict[str, str]],
    tmp_path: Path,
) -> None:
    url, inputs = example_run
    datasets = url.removesuffix("/runs") + "/datasets"
    [example] = client.get(datasets).json()["items"]
    n = 100_009
    origin = datetime(1970, 1, 1, tzinfo=UTC)
    # A discontinuity on a batch boundary and another inside the following result page.
    days = [i + (2 if i >= 16_384 else 0) + (1 if i >= 16_500 else 0) for i in range(n)]
    table = pa.table(
        {
            "timestamp": pa.array([d * 86400000 for d in days], pa.timestamp("ms", "UTC")),
            "open": [100.0] * n,
            "high": [102.0] * n,
            "low": [99.0] * n,
            "close": [100.0 + (i % 89) / 100 for i in range(n)],
            "volume": [5.0] * n,
        }
    )
    source = tmp_path / "history.parquet"
    pq.write_table(table, source, compression="zstd", row_group_size=4000)
    with source.open("rb") as stream:
        imported = client.post(
            datasets,
            files={"file": ("history.parquet", stream)},
            data={"declaration": json.dumps(example["declaration"])},
        )
    assert imported.status_code == 201
    request = {**inputs, "dataset_id": imported.json()["version"]["id"]}
    holdout = {"hypothesis": "Bounded trial", "holdout_start": "1995-01-01T00:00:00Z"}
    rejected = client.post(f"{url}/preview", json={**request, "experiment": holdout})
    assert rejected.json()["error"]["code"] == "window_too_large"
    gap = (origin + timedelta(days=16_385)).isoformat()
    rejected = client.post(f"{url}/preview", json={**request, "start": gap})
    assert rejected.json()["error"]["code"] == "missing_endpoint"

    submitted = client.post(url, json=_approval(client, url, request)).json()
    path = f"{url}/{submitted['job']['id']}"
    assert submitted["plan"]["observed_bars"] == n
    assert _wait(client, path, timeout=120)["state"] == "succeeded"
    manifest = client.get(path).json()["manifest"]
    assert manifest["bars"] == n
    overview = client.get(f"{path}/overview", headers={"Accept-Encoding": "gzip"})
    summary = overview.json()
    assert overview.headers["content-encoding"] == "gzip"
    assert int(overview.headers["content-length"]) < 64 * 1024
    first_page = client.get(f"{path}/ledger?side=strategy&table=fills").json()
    assert summary["first_fills"] == first_page
    assert len(first_page["fills"]) == 25
    assert len(summary["benchmark"]["equity"]) <= 642
    assert "points" not in summary["strategy"]
    assert "missing_bar" in summary["strategy"]["warning_codes"]
    assert summary["strategy"]["metrics"]["sharpe"]["reason"] == "irregular_intervals"
    assert client.get(f"{path}/points/{n - 1}").json()["strategy"] == summary["strategy"]["final"]
    warnings = client.get(f"{path}/ledger?side=benchmark&table=warnings").json()
    for bar in (16_384, 16_500):
        assert {"bar": bar, "code": "missing_bar"} in warnings["warnings"]
        stamp = origin + timedelta(days=days[bar])
        assert datetime.fromisoformat(warnings["timestamps"][str(bar)]) == stamp
        point = client.get(f"{path}/points/{bar}").json()["benchmark"]
        assert datetime.fromisoformat(point["timestamp"]) == stamp
    assert client.get(f"{path}/points/{n}").status_code == 422
    assert client.get(f"{path}/ledger?side=strategy&table=trades&offset=-1").status_code == 422
    assert (
        client.get(path.replace(submitted["plan"]["project_id"], "other") + "/overview").status_code
        == 404
    )
    package = client.post(f"{path}/export", json={"results_sha256": manifest["results_sha256"]})
    assert package.json()["error"]["code"] == "package_too_large"
    with workspace.sessions() as session:
        assert set(manifest["storage"].values()) <= runs.referenced_artifacts(session)
        job = runs.get_run(session, submitted["plan"]["project_id"], submitted["job"]["id"])
        metrics, warnings = runs.agent_metrics(workspace, job)
        assert metrics["strategy"] == summary["strategy"]["metrics"]
        assert warnings == summary["strategy"]["counts"]["warnings"]
    assert not list(workspace.settings.scratch_dir.iterdir())

    # A regular subwindow uses the same archive but must also reproduce the v1 risk ratios,
    # every order and every decimal byte, including a partial final batch.
    smaller = {**request, "end": (origin + timedelta(days=15_010)).isoformat()}
    item = client.post(url, json=_approval(client, url, smaller)).json()
    path = f"{url}/{item['job']['id']}"
    assert _wait(client, path, timeout=60)["state"] == "succeeded"
    plan = RunPlan.model_validate(item["plan"])
    with workspace.sessions() as session:
        revision = session.get(SpecificationRevision, plan.specification_revision_id)
        assert revision is not None
        spec = revision.content
    bars = runs.read_window(workspace, plan)
    flags = signals.generate(signals.SMA_SOURCE, bars, spec, threading.Event())
    expected = RESULTS.dump_json(evaluate(bars, flags, plan.execution))
    actual = client.get(f"{path}/results", headers={"Accept-Encoding": "identity"})
    assert actual.content == expected
    manifest = client.get(path).json()["manifest"]
    assert hashlib.sha256(expected).hexdigest() == manifest["results_sha256"]
    stored = [workspace.artifacts.path(key) for key in manifest["storage"].values()]
    assert sum(p.stat().st_size for p in stored) < len(expected) // 20
    portfolio = actual.json()["strategy"]
    for i in (0, 1_024, 8_191, 8_192, 15_010):
        assert client.get(f"{path}/points/{i}").json()["strategy"] == portfolio["points"][i]
    page = client.get(f"{path}/ledger?side=strategy&table=trades&offset=80").json()
    assert page["trades"] == portfolio["trades"][80:105]
    for trade in page["trades"]:
        for bar in (trade["entry_bar"], trade["exit_bar"]):
            assert page["timestamps"][str(bar)] == portfolio["points"][bar]["timestamp"]
    archive = tmp_path / "review.zip"
    archive.write_bytes(
        client.post(f"{path}/export", json={"results_sha256": manifest["results_sha256"]}).content
    )
    assert main(["verify", str(archive), "--replay", "--parquet", str(source)]) == 0

    with workspace.artifacts.path(manifest["storage"]["data_sha256"]).open("r+b") as data:
        data.write(b"changed")
    assert client.get(f"{path}/points/0").status_code == 409
    assert client.get(f"{path}/results").status_code == 409
    with workspace.artifacts.path(manifest["storage"]["index_sha256"]).open("ab") as index:
        index.write(b"changed")
    assert client.get(f"{path}/overview").status_code == 409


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


def test_short_reviews_reuse_only_intact_bars(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    workspace: Workspace,
) -> None:
    url, request = example_run
    preview = f"{url}/preview"
    invalid = client.post(preview, json={**request, "start": "2020-02-01T00:00:01Z"})
    assert invalid.json()["error"]["code"] == "missing_endpoint"
    plan = RunPlan.model_validate(client.post(preview, json=request).json()["review"]["plan"])
    bars = runs.read_window(workspace, plan)
    inner = plan.model_copy(update={"start": bars[100].timestamp, "end": bars[200].timestamp})
    expected = bars[100:201]
    bars.clear()
    assert runs.read_window(workspace, inner) == expected
    # A change outside this slice must still invalidate a hit, even at unchanged file size.
    with workspace.artifacts.path(plan.parquet_sha256).open("r+b") as stored:
        stored.write(b"EDIT")
    with pytest.raises(InvalidRequestError, match="hash"):
        runs.read_window(workspace, inner)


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
