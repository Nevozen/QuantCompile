from __future__ import annotations

import csv
import json
import subprocess
import threading
from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from quantcompile.application import strategies
from quantcompile.datasets.models import Bar
from quantcompile.errors import ConflictError, InvalidRequestError
from quantcompile.jobs.manager import JobCancelledError
from quantcompile.persistence.models import Approval, SpecificationRevision
from quantcompile.strategies import docker, signals
from quantcompile.workspace import Workspace
from quantcompile_fixtures.paths import SPECIFICATIONS_DIR, SYNTHETIC_DATASETS_DIR

SPEC = json.loads((SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json").read_bytes())


def test_review_binds_source_and_revision(
    client: TestClient, approved_example: tuple[str, str], workspace: Workspace
) -> None:
    project, revision = approved_example
    url = f"/api/v1/projects/{project}/strategies"
    body = {"specification_revision_id": revision, "base_version": 0, "source": signals.SMA_SOURCE}
    assert client.post("/api/v1/projects/other/strategies", json=body).status_code == 404
    created = client.post(url, json=body)
    assert created.status_code == 201, created.text
    first = created.json()
    assert first["runtime"] == "builtin_sma"
    assert client.post(url, json=body).status_code == 409
    action = f"{url}/{first['id']}/review"
    review = {"reviewer": "Alice", "content_sha256": "0" * 64, "decision": "approved"}
    assert client.post(action, json=review).status_code == 409
    review["content_sha256"] = first["content_sha256"]
    assert client.post(action, json=review).json()["status"] == "approved"
    assert client.post(action, json=review).status_code == 409
    assert client.get(f"/api/v1/projects/other/strategies/{first['id']}").status_code == 404

    edited = {**body, "base_version": 1, "source": f"{signals.SMA_SOURCE}# changed\n"}
    second = client.post(url, json=edited).json()
    assert second["runtime"] == "docker"
    assert second["status"] == "draft"
    item = f"{url}/{second['id']}"
    assert "+# changed" in client.get(item).json()["diff"]
    assert client.post(f"{item}/review", json=review).status_code == 409
    review["content_sha256"] = second["content_sha256"]
    assert client.post(f"{item}/review", json=review).json()["status"] == "approved"
    assert client.get(f"{url}/{first['id']}").json()["status"] == "superseded"
    with workspace.sessions() as session:
        approvals = session.scalars(select(Approval).where(Approval.artifact_type == "strategy"))
        assert {a.artifact_id for a in approvals} == {first["id"], second["id"]}
        row = strategies.get_version(session, project, second["id"])
        row.source += "# changed again"
        with pytest.raises(ConflictError, match="runtime changed"):
            strategies.verify(session, row)
    with workspace.sessions.begin() as session:
        spec = session.get(SpecificationRevision, revision)
        assert spec is not None
        spec.status = "superseded"
        with pytest.raises(ConflictError, match="approved"):
            strategies.stage(session, project, revision, signals.SMA_SOURCE, 2)


def _sample() -> list[Bar]:
    with (SYNTHETIC_DATASETS_DIR / "syn-usd-1d.csv").open(encoding="utf-8") as stream:
        return [
            Bar(datetime.fromisoformat(stamp), *(Decimal(v) for v in values))
            for stamp, *values in list(csv.reader(stream))[1:]
        ]


@pytest.mark.parametrize("size", [7, 50, 63, 128])
def test_streaming_preserves_sma_crossings_and_warmup(size: int) -> None:
    bars = _sample()
    spec = {**SPEC, "warmup_bars": 81}
    stop = threading.Event()
    expected = signals.generate(signals.SMA_SOURCE, bars, spec, stop)
    actual = [flag for _, flags in signals.sma_batches(bars, spec, size, stop) for flag in flags]
    assert actual == expected
    stop.set()
    with pytest.raises(JobCancelledError):
        next(signals.sma_batches(bars, spec, size, stop))


def test_builtin_is_offline_but_any_edit_needs_local_docker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")
    bars = _sample()
    event = threading.Event()
    rows = signals.generate(signals.SMA_SOURCE, bars, SPEC, event)
    assert [i for i, signal in enumerate(rows) if signal.entry] == [158, 191, 320, 493, 642]
    assert [i for i, signal in enumerate(rows) if signal.exit] == [112, 177, 275, 413, 608]
    with pytest.raises(InvalidRequestError, match="local Docker"):
        signals.generate(signals.SMA_SOURCE + "\n", bars, SPEC, event)
    event.set()
    with pytest.raises(JobCancelledError):
        signals.generate("pass", bars, SPEC, event)


@pytest.mark.parametrize(
    "row",
    [
        [],
        ["wrong", False, False],
        ["stamp", 1, False],
        ["stamp", True, True],
        ["stamp", True, False],
        {"equity": "42"},
    ],
)
def test_untrusted_output_validation(row: object) -> None:
    with pytest.raises(InvalidRequestError):
        signals._validated([row], [{"timestamp": "stamp"}], 1)


def test_container_contract_on_the_pinned_image() -> None:
    try:
        engine = docker.local_engine(check_image=False)
    except InvalidRequestError:
        pytest.skip("needs a local Linux Docker engine")
    try:
        docker.local_engine()
    except InvalidRequestError:
        subprocess.run([*engine, "pull", docker.IMAGE], check=True)  # noqa: S603 - pinned image
    event = threading.Event()
    bars = _sample()
    expected = signals.generate(signals.SMA_SOURCE, bars, SPEC, event)
    assert signals.generate(signals.SMA_SOURCE + "\n", bars, SPEC, event) == expected
    with pytest.raises(InvalidRequestError, match="allowed imports"):
        signals.generate("import pandas", bars, SPEC, event)
    with pytest.raises(InvalidRequestError, match="output limits"):
        signals.generate("print('x' * 100000)", bars[:1], SPEC, event)
