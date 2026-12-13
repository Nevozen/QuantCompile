"""Freeze before access; distinguish completed diagnostics from scientific conclusions."""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quantcompile.application import runs
from quantcompile.application.bootstrap import open_application
from quantcompile.backtesting.models import Metric
from quantcompile.backtesting.plans import RunPlan
from quantcompile.config import Settings
from quantcompile.datasets.models import Bar
from quantcompile.errors import ConflictError
from quantcompile.strategies import signals
from quantcompile.validation.evaluate import compare_claim
from quantcompile.validation.models import PaperClaim
from quantcompile.workspace import Workspace

EXPERIMENT = {
    "hypothesis": "Does the frozen crossover beat hold?",
    "holdout_start": "2021-01-01T00:00:00Z",
}


def _approval(client: TestClient, url: str, request: dict[str, Any]) -> dict[str, Any]:
    res = client.post(f"{url}/preview", json=request)
    assert res.status_code == 200, res.text
    data = res.json()
    return {
        "request": request,
        "approval_id": data["review"]["approval_id"],
        "expires_at": data["review"]["expires_at"],
        "content_sha256": data["content_sha256"],
        "approved_by": "Protocol fixture",
    }


def _wait(client: TestClient, url: str) -> dict[str, Any]:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        attempt: dict[str, Any] = client.get(url).json()
        if attempt["job"]["state"] not in {"queued", "running"}:
            return attempt
        time.sleep(0.05)
    raise AssertionError("experiment did not finish")


def test_holdout_is_reset_and_cost_grid_is_replayable(
    client: TestClient,
    example_run: tuple[str, dict[str, str]],
    settings: Settings,
    workspace: Workspace,
) -> None:
    url, inputs = example_run
    request = {**inputs, "experiment": EXPERIMENT}
    approval = _approval(client, url, request)
    other = _approval(client, url, request)
    changed = {**request, "experiment": {**EXPERIMENT, "holdout_start": "2021-02-01T00:00:00Z"}}
    result = client.post(url, json={**approval, "request": changed})
    assert result.json()["error"]["code"] == "stale_approval"
    response = client.post(url, json=approval)
    assert response.status_code == 202, response.text
    first = response.json()
    path = url + "/" + first["job"]["id"]
    assert first["protocol"]["development_bars"] == 366
    assert first["protocol"]["holdout_bars"] == 365
    assert not first["protocol"]["prior_exposure"]
    assert client.post(url, json=other).json()["error"]["code"] == "stale_approval"
    assert client.post(url, json=approval).json()["error"]["code"] == "used_review"
    finished = _wait(client, path)
    assert finished["job"]["state"] == "succeeded", finished["job"]
    report = client.get(path + "/validation").json()
    statuses = {row["name"]: row["status"] for row in report["checks"]}
    assert statuses["Paper comparison"] == "inconclusive"
    assert not report["comparison"]["comparable"]
    assert statuses["Prefix invariance"] == statuses["Determinism"] == "passed"
    assert statuses["Future-data source screen"] == "passed"
    assert report["tested_prefixes"] == [208, 366, 548, 730]
    development, holdout, zero, stress = report["outcomes"]
    assert [case["scenario"] for case in report["outcomes"]] == [
        "development",
        "holdout",
        "frictionless",
        "stress",
    ]
    assert development["end"] == "2020-12-31T00:00:00Z"
    assert holdout["start"] == EXPERIMENT["holdout_start"]
    assert [Decimal(x["fee_bps"]) for x in (holdout, zero, stress)] == [10, 0, 20]
    assert [Decimal(x["slippage_bps"]) for x in (holdout, zero, stress)] == [5, 0, 10]
    assert (
        Decimal(zero["strategy"]["total_return"]["value"])
        > Decimal(holdout["strategy"]["total_return"]["value"])
        > Decimal(stress["strategy"]["total_return"]["value"])
    )
    assert Decimal(zero["strategy"]["total_fees"]["value"]) == 0
    for row in report["outcomes"]:
        data = client.get(path + "/validation/" + row["scenario"])
        assert hashlib.sha256(data.content).hexdigest() == row["results_sha256"]
        result_body = data.json()
        assert result_body["strategy"]["metrics"] == row["strategy"]
        assert result_body["benchmark"]["metrics"] == row["benchmark"]
        for name in ("strategy", "benchmark"):
            start = result_body[name]["points"][0]
            assert Decimal(start["equity"]) == 10000
            assert Decimal(start["position"]) == 0
            assert all(fill["bar"] > 0 for fill in result_body[name]["fills"])
    assert len(client.get(path + "/results").json()["strategy"]["points"]) == 731
    # The holdout starts with history for signals but not a new 50-bar warm-up.
    held = client.get(path + "/validation/holdout").json()
    assert held["strategy"]["points"][1]["period_return"] is not None
    assert held["benchmark"]["fills"][0]["bar"] == 1
    assert held["strategy"]["metrics"]["cagr"]["reason"] == "insufficient_duration"
    repeat = client.post(url, json=_approval(client, url, request)).json()
    assert repeat["protocol"]["prior_exposure"] is True
    assert _wait(client, url + "/" + repeat["job"]["id"])["job"]["state"] == "succeeded"
    workspace.close()
    restarted = open_application(settings)
    try:
        with restarted.sessions() as session:
            job = runs.get_run(session, first["plan"]["project_id"], first["job"]["id"])
            assert (
                runs.validation(restarted, job).full_results_sha256 == report["full_results_sha256"]
            )
            assert runs.scenario_results(restarted, job, "holdout")
            artifact = finished["manifest"]["validation"]["report_sha256"]
            restarted.artifacts.path(artifact).write_bytes(b"damaged")
            with pytest.raises(ConflictError, match="evidence"):
                runs.validation(restarted, job)
    finally:
        restarted.close()


def test_ordinary_and_rejected_attempts_are_accounted_for(
    client: TestClient, example_run: tuple[str, dict[str, str]]
) -> None:
    url, inputs = example_run
    request = {**inputs, "experiment": EXPERIMENT}
    for when in ("2020-01-02T00:00:00Z", "2021-04-04T00:01:00Z", "2021-12-31T00:00:00Z"):
        bad = {**inputs, "experiment": {**EXPERIMENT, "holdout_start": when}}
        assert client.post(url + "/preview", json=bad).json()["error"]["code"] == "invalid_split"
    decision = _approval(client, url, request)
    denied = client.post(url, json={**decision, "decision": "rejected"}).json()
    assert denied["job"]["milestone"] == "rejected"
    assert denied["job"]["started_at"] is None
    assert denied["manifest"] is None
    assert client.post(url, json=decision).status_code == 409
    assert client.post(f"/api/v1/jobs/{denied['job']['id']}/retry").status_code == 409
    pending = client.post(url + "/preview", json=request).json()["review"]["protocol"]
    assert not pending["prior_exposure"]
    ordinary = client.post(url, json=_approval(client, url, inputs)).json()
    path = url + "/" + ordinary["job"]["id"]
    assert _wait(client, path)["job"]["state"] == "succeeded"
    assert client.get(path + "/validation").json()["error"]["code"] == "validation_not_run"
    assert client.post(url + "/preview", json=request).json()["review"]["protocol"][
        "prior_exposure"
    ]
    assert client.get(url).json()["total"] == 2


def test_leaking_signal_fixture_is_flagged_even_if_repeatable(
    client: TestClient, example_run: tuple[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    url, inputs = example_run
    observed: list[int] = []

    def lookahead(
        source: str, bars: Sequence[Bar], spec: dict[str, Any], cancel: threading.Event
    ) -> list[signals.Signal]:
        if bars[0].timestamp.year == 2020:
            observed.append(len(bars))
        # Deliberately leak the last index: a disappearing end marker on truncation.
        return [signals.Signal(i == len(bars) - 1, False) for i in range(len(bars))]

    monkeypatch.setattr(signals, "generate", lookahead)
    job = client.post(
        url, json=_approval(client, url, {**inputs, "experiment": EXPERIMENT})
    ).json()["job"]
    path = url + "/" + job["id"]
    assert _wait(client, path)["job"]["state"] == "succeeded"
    report = client.get(path + "/validation").json()
    assert observed[:2] == [366, 731]
    assert report["first_changed_signal"] == 207
    status = {item["name"]: item["status"] for item in report["checks"]}
    assert status["Determinism"] == "passed"
    assert status["Prefix invariance"] == "failed"


def test_no_invented_paper_claim_or_success_by_numeric_equality(
    client: TestClient, example_run: tuple[str, dict[str, str]]
) -> None:
    url, inputs = example_run
    claim = PaperClaim(
        metric="total_return",
        value=Decimal("20"),
        page=2,
        excerpt="The fast average uses n = 20 days",
        market="same",
        data="different",
        costs="unknown",
        period="same",
        methodology="same",
        notes="No returns in this fixture.",
    )
    experiment = {**EXPERIMENT, "claim": claim.model_dump(mode="json")}
    res = client.post(url + "/preview", json={**inputs, "experiment": experiment})
    assert res.json()["error"]["code"] == "unverified_claim"
    plan = RunPlan.model_validate(
        client.post(url + "/preview", json=inputs).json()["review"]["plan"]
    )
    compared = compare_claim(claim, plan, {"total_return": Metric(Decimal("0.2"))}, True)
    assert compared.difference == 0
    assert not compared.comparable
    assert "data: different" in compared.reason
