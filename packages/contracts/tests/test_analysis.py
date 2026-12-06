from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from quantcompile_contracts.analysis import (
    FINDING_KEYS,
    blank_analysis,
    content_sha256,
    evidence_locations,
    validate,
)
from quantcompile_contracts.evidence import PageText, check_evidence
from quantcompile_contracts.specification import parse_specification
from quantcompile_fixtures.paths import PAPERS_DIR, SPECIFICATIONS_DIR

MANIFEST = json.loads((PAPERS_DIR / "synthetic-sma-crossover.manifest.json").read_text("utf-8"))


def _pages() -> dict[int, PageText]:
    texts: dict[int, list[str]] = {1: [], 2: [], 3: []}
    for anchor in MANIFEST["anchors"]:
        texts[anchor["page"]].append(anchor["text"].replace(" ", "\n", 3))
    return {
        number: PageText(number, MANIFEST["page_labels"][number - 1], "\n\n".join(parts))
        for number, parts in texts.items()
    }


def _stated(page: int, excerpt: str, label: str | None = None) -> dict[str, Any]:
    evidence: dict[str, Any] = {"page": page, "excerpt": excerpt, "confidence": "high"}
    if label is not None:
        evidence["page_label"] = label
    return {"status": "paper_stated", "text": "stated", "evidence": [evidence]}


def test_blank_analysis_is_valid_and_every_finding_is_unknown() -> None:
    document = blank_analysis("A paper")
    assert validate(document) == []
    assert {document["findings"][key]["status"] for key in FINDING_KEYS} == {"unknown"}


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        pytest.param(
            lambda d: d["findings"]["objective"].update(status="paper_stated", text="x"),
            "/findings/objective/evidence",
            id="stated-without-evidence",
        ),
        pytest.param(
            lambda d: d["findings"]["costs"].update(
                evidence=[{"page": 1, "excerpt": "x", "confidence": "low"}]
            ),
            "/findings/costs/evidence",
            id="unknown-with-evidence",
        ),
        pytest.param(
            lambda d: d["findings"]["dataset"].update(status="inferred"),
            "/findings/dataset/text",
            id="inferred-without-text",
        ),
        pytest.param(lambda d: d["findings"].pop("costs"), "/findings", id="missing-finding"),
        pytest.param(lambda d: d.update(score=0.9), "/", id="unknown-field"),
        pytest.param(
            lambda d: d["flags"].append({"kind": "guess", "description": "x", "evidence": []}),
            "/flags/0/kind",
            id="flag-kind",
        ),
        pytest.param(
            lambda d: d["findings"]["dataset"].update(
                status="paper_stated",
                text="x",
                evidence=[{"page": 0, "excerpt": "x", "confidence": "high"}],
            ),
            "/findings/dataset/evidence/0/page",
            id="page-zero",
        ),
    ],
)
def test_schema_rejects_malformed_analyses(mutate: Any, path: str) -> None:
    document = blank_analysis("A paper")
    mutate(document)
    issues = validate(document)
    assert path in {issue.path for issue in issues}


def test_evidence_must_quote_the_cited_page() -> None:
    document = blank_analysis("A paper")
    findings = document["findings"]
    findings["sampling_frequency"] = _stated(
        2, "Each bar has open, high, low,   close and volume fields.", "13"
    )
    findings["exit_rules"] = _stated(3, "the strategy sells its entire position")
    findings["costs"] = _stated(3, "does not state transaction costs", "13")
    findings["baseline"] = _stated(9, "buy-and-hold")
    assert validate(document) == []
    issues = check_evidence(evidence_locations(document), _pages())
    assert [(issue.code, issue.path) for issue in issues] == [
        ("excerpt_not_found", "/findings/exit_rules/evidence/0/excerpt"),
        ("evidence_page_out_of_range", "/findings/baseline/evidence/0/page"),
        ("evidence_label_mismatch", "/findings/costs/evidence/0/page_label"),
    ]


def test_fixture_specification_evidence_matches_the_fixture_paper() -> None:
    text = (SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json").read_text("utf-8")
    spec = parse_specification(text)
    locations = [(f"/evidence/{index}", item) for index, item in enumerate(spec["evidence"])]
    assert check_evidence(locations, _pages()) == []


def test_content_hash_ignores_key_order() -> None:
    document = blank_analysis("A paper")
    reordered = json.loads(json.dumps(document, sort_keys=True))
    assert content_sha256(document) == content_sha256(reordered)
    changed = copy.deepcopy(document)
    changed["bibliography"]["year"] = 2020
    assert content_sha256(changed) != content_sha256(document)
