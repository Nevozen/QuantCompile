from __future__ import annotations

import copy
import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quantcompile_fixtures.catalog import SMA_CROSSOVER_PAPER
from quantcompile_fixtures.paths import PAPERS_DIR, SPECIFICATIONS_DIR

FIXTURE_PDF = PAPERS_DIR / SMA_CROSSOVER_PAPER.pdf_filename
FIXTURE_SPEC = SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json"


@pytest.fixture
def paper(client: TestClient) -> dict[str, Any]:
    project_id = client.post("/api/v1/projects", json={"name": "Research"}).json()["id"]
    created = client.post(
        f"/api/v1/projects/{project_id}/papers",
        files={"file": ("sma.pdf", FIXTURE_PDF.read_bytes(), "application/pdf")},
    ).json()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        current: dict[str, Any] = client.get(f"/api/v1/papers/{created['id']}").json()
        if current["extraction"]["status"] == "succeeded":
            return current
        time.sleep(0.05)
    raise AssertionError("extraction did not finish")


def _fixture_spec(paper: dict[str, Any]) -> dict[str, Any]:
    spec: dict[str, Any] = json.loads(FIXTURE_SPEC.read_text("utf-8"))
    spec["source"].update(paper_id=paper["id"], pdf_sha256=paper["sha256"])
    return spec


def _reviewed(spec: dict[str, Any]) -> dict[str, Any]:
    reviewed = copy.deepcopy(spec)
    for assumption in reviewed["assumptions"]:
        assumption["status"] = "approved"
    return reviewed


def _codes(items: list[dict[str, Any]]) -> list[str]:
    return [item["code"] for item in items]


def _create_spec(client: TestClient, paper: dict[str, Any], text: str | None = None) -> Any:
    body: dict[str, Any] = {"name": "SMA crossover", "paper_id": paper["id"]}
    if text is not None:
        body["content_text"] = text
    return client.post(f"/api/v1/projects/{paper['project_id']}/specifications", json=body)


def _save(client: TestClient, spec_id: str, content: dict[str, Any], base: int) -> Any:
    return client.post(
        f"/api/v1/specifications/{spec_id}/revisions",
        json={"content_text": json.dumps(content), "base_revision": base},
    )


def test_template_lists_what_the_paper_must_supply(
    client: TestClient, paper: dict[str, Any]
) -> None:
    created = _create_spec(client, paper)
    assert created.status_code == 201, created.text
    spec = created.json()
    assert (spec["latest_revision"], spec["approved_revision"]) == (1, None)
    revision = client.get(f"/api/v1/specifications/{spec['id']}/revisions/1").json()
    assert revision["status"] == "draft"
    assert revision["content"]["spec_id"] == spec["id"]
    assert revision["content"]["source"]["pdf_sha256"] == paper["sha256"]
    paths = {issue["path"] for issue in revision["issues"]}
    assert {"/market/asset_class", "/market/symbols", "/signals/entry/uses"} <= paths
    assert revision["approval_blockers"]


def test_revisions_are_immutable_and_approval_is_bound_to_the_hash(
    client: TestClient, paper: dict[str, Any]
) -> None:
    spec_id = _create_spec(client, paper).json()["id"]
    pending = _save(client, spec_id, _fixture_spec(paper), base=1).json()
    assert (pending["revision"], pending["issues"]) == (2, [])
    assert set(_codes(pending["approval_blockers"])) == {
        "unapproved_assumption",
        "unresolved_missing_input",
    }
    refused = client.post(
        f"/api/v1/specifications/{spec_id}/revisions/2/approve",
        json={"content_sha256": pending["content_sha256"], "approved_by": "Reviewer"},
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "not_approvable"

    stale = _save(client, spec_id, _reviewed(_fixture_spec(paper)), base=1)
    assert stale.status_code == 409
    assert stale.json()["error"]["details"]["latest_revision"] == 2

    reviewed = _save(client, spec_id, _reviewed(_fixture_spec(paper)), base=2).json()
    assert reviewed["approval_blockers"] == []
    wrong_hash = client.post(
        f"/api/v1/specifications/{spec_id}/revisions/3/approve",
        json={"content_sha256": pending["content_sha256"], "approved_by": "Reviewer"},
    )
    assert wrong_hash.status_code == 409
    assert wrong_hash.json()["error"]["code"] == "stale_approval"
    approved = client.post(
        f"/api/v1/specifications/{spec_id}/revisions/3/approve",
        json={"content_sha256": reviewed["content_sha256"], "approved_by": "Reviewer"},
    ).json()
    assert approved["status"] == "approved"
    assert approved["approved_by"] == "Reviewer"
    assert approved["content"]["approval"]["status"] == "approved"
    assert approved["content"]["approval"]["content_sha256"] == reviewed["content_sha256"]
    assert approved["content_sha256"] == reviewed["content_sha256"]
    assert approved["issues"] == []
    again = client.post(
        f"/api/v1/specifications/{spec_id}/revisions/3/approve",
        json={"content_sha256": reviewed["content_sha256"], "approved_by": "Reviewer"},
    )
    assert again.json()["error"]["code"] == "already_decided"

    edited = copy.deepcopy(approved["content"])
    edited["parameters"]["fast_window"]["value"] = 21
    fourth = _save(client, spec_id, edited, base=3).json()
    assert fourth["content"]["approval"] == {"status": "draft"}
    assert fourth["content"]["revision"] == 4
    client.post(
        f"/api/v1/specifications/{spec_id}/revisions/4/approve",
        json={"content_sha256": fourth["content_sha256"], "approved_by": "Reviewer"},
    )
    summary = client.get(f"/api/v1/specifications/{spec_id}").json()
    assert [(item["revision"], item["status"]) for item in summary["revisions"]] == [
        (4, "approved"),
        (3, "superseded"),
        (2, "draft"),
        (1, "draft"),
    ]
    third = client.get(f"/api/v1/specifications/{spec_id}/revisions/3").json()
    assert third["content"]["parameters"]["fast_window"]["value"] == 20


def test_evidence_and_source_are_checked_against_the_paper(
    client: TestClient, paper: dict[str, Any]
) -> None:
    spec = _fixture_spec(paper)
    spec["evidence"][2]["excerpt"] = "The fast average uses n = 10 days"
    spec["evidence"][0]["page"] = 9
    spec["source"]["pdf_sha256"] = "0" * 64
    created = _create_spec(client, paper, json.dumps(spec)).json()
    revision = client.get(f"/api/v1/specifications/{created['id']}/revisions/1").json()
    assert {(issue["code"], issue["path"]) for issue in revision["issues"]} == {
        ("source_mismatch", "/source/pdf_sha256"),
        ("evidence_page_out_of_range", "/evidence/0/page"),
        ("excerpt_not_found", "/evidence/2/excerpt"),
    }


@pytest.mark.parametrize(
    ("text", "code"),
    [
        pytest.param('{"name": "a", "name": "b"}', "invalid_json", id="duplicate-key"),
        pytest.param('{"warmup_bars": NaN}', "invalid_json", id="nan"),
        pytest.param("{", "invalid_json", id="truncated"),
    ],
)
def test_ambiguous_json_is_rejected(
    client: TestClient, paper: dict[str, Any], text: str, code: str
) -> None:
    response = _create_spec(client, paper, text)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


def test_validate_checks_text_without_saving(client: TestClient, paper: dict[str, Any]) -> None:
    spec_id = _create_spec(client, paper).json()["id"]
    result = client.post(
        "/api/v1/specifications/validate",
        json={
            "content_text": json.dumps(_reviewed(_fixture_spec(paper))),
            "specification_id": spec_id,
        },
    ).json()
    assert (result["issues"], result["approval_blockers"]) == ([], [])
    assert len(result["content_sha256"]) == 64
    assert client.get(f"/api/v1/specifications/{spec_id}").json()["latest_revision"] == 1


def test_specification_requires_a_paper_from_the_same_project(
    client: TestClient, paper: dict[str, Any]
) -> None:
    other = client.post("/api/v1/projects", json={"name": "Other"}).json()["id"]
    response = client.post(
        f"/api/v1/projects/{other}/specifications",
        json={"name": "x", "paper_id": paper["id"]},
    )
    assert response.json()["error"]["code"] == "paper_not_in_project"


def _analysis_with(paper_id: str, client: TestClient, excerpt: str) -> dict[str, Any]:
    content: dict[str, Any] = client.get(f"/api/v1/papers/{paper_id}/analyses/template").json()[
        "content"
    ]
    content["findings"]["entry_rules"] = {
        "status": "paper_stated",
        "text": "Buy at the next open after the fast SMA crosses above the slow SMA.",
        "evidence": [{"page": 2, "page_label": "13", "excerpt": excerpt, "confidence": "high"}],
    }
    content["findings"]["costs"] = {
        "status": "unknown",
        "text": "The paper states no costs.",
        "evidence": [],
    }
    return content


def test_manual_analysis_revisions_and_approval(client: TestClient, paper: dict[str, Any]) -> None:
    paper_id = paper["id"]
    template = client.get(f"/api/v1/papers/{paper_id}/analyses/template").json()["content"]
    assert template["bibliography"]["title"] == SMA_CROSSOVER_PAPER.title
    first = client.post(
        f"/api/v1/papers/{paper_id}/analyses",
        json={
            "content": _analysis_with(paper_id, client, "buys at the next open"),
            "base_revision": None,
        },
    ).json()
    assert (first["revision"], first["issue_count"]) == (1, 1)
    assert _codes(first["issues"]) == ["excerpt_not_found"]
    refused = client.post(
        f"/api/v1/analyses/{first['id']}/approve",
        json={"content_sha256": first["content_sha256"], "approved_by": "Reviewer"},
    )
    assert refused.json()["error"]["code"] == "not_approvable"

    stale = client.post(
        f"/api/v1/papers/{paper_id}/analyses",
        json={"content": template, "base_revision": None},
    )
    assert stale.status_code == 409

    excerpt = "the strategy buys at the open of day t+1"
    second = client.post(
        f"/api/v1/papers/{paper_id}/analyses",
        json={"content": _analysis_with(paper_id, client, excerpt), "base_revision": 1},
    ).json()
    assert second["issues"] == []
    approved = client.post(
        f"/api/v1/analyses/{second['id']}/approve",
        json={"content_sha256": second["content_sha256"], "approved_by": "Reviewer"},
    ).json()
    assert approved["status"] == "approved"
    listed = client.get(f"/api/v1/papers/{paper_id}/analyses").json()["items"]
    assert [(item["revision"], item["status"]) for item in listed] == [
        (2, "approved"),
        (1, "draft"),
    ]

    invalid = client.post(
        f"/api/v1/papers/{paper_id}/analyses",
        json={"content": {"schema_version": 1}, "base_revision": 2},
    ).json()
    assert invalid["issue_count"] > 0
    assert invalid["status"] == "draft"
