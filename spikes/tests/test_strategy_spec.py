from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from quantcompile_fixtures.catalog import SMA_CROSSOVER_PAPER
from quantcompile_fixtures.paths import PAPERS_DIR, SPECIFICATIONS_DIR
from quantcompile_spikes.paper_extraction import DEFAULT_LIMITS, extract_with_pypdf
from quantcompile_spikes.strategy_spec.validation import (
    SpecificationNotApprovableError,
    approval_blockers,
    approve,
    canonical_json,
    content_sha256,
    parse_specification,
    required_warmup_bars,
    validate,
)

SPEC_PATH = SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json"
PAPER_PATH = PAPERS_DIR / SMA_CROSSOVER_PAPER.pdf_filename
APPROVED_AT = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
Mutation = Callable[[dict[str, Any]], None]


def _spec() -> dict[str, Any]:
    spec = parse_specification(SPEC_PATH.read_text(encoding="utf-8"))
    assert isinstance(spec, dict)
    return spec


def _mutated(mutate: Mutation) -> dict[str, Any]:
    spec = _spec()
    mutate(spec)
    return spec


def _reviewed(spec: dict[str, Any]) -> dict[str, Any]:
    reviewed = copy.deepcopy(spec)
    for assumption in reviewed["assumptions"]:
        assumption["status"] = "approved"
    return reviewed


def _normalize(text: str) -> str:
    return " ".join(text.split())


def test_fixture_specification_is_valid() -> None:
    assert validate(_spec()) == []


def test_fixture_cites_the_paper_it_was_drafted_from() -> None:
    spec = _spec()
    pdf = PAPER_PATH.read_bytes()
    assert spec["source"]["pdf_sha256"] == hashlib.sha256(pdf).hexdigest()
    pages = {page.number: page for page in extract_with_pypdf(pdf, DEFAULT_LIMITS).pages}
    for item in spec["evidence"]:
        page = pages[item["page"]]
        assert page.label == item["page_label"], item["id"]
        assert _normalize(item["excerpt"]) in _normalize(page.text), item["id"]


def test_paper_omissions_remain_unknown_or_explicit_assumptions() -> None:
    spec = _spec()
    costs = [spec["parameters"][name] for name in ("fee_bps", "slippage_bps")]
    assert all(cost["origin"] == "user_assumption" for cost in costs)
    assert {item["status"] for item in spec["assumptions"]} == {"pending_review"}
    assert spec["approval"]["status"] == "needs_review"


def test_required_warmup_follows_the_slow_window() -> None:
    assert required_warmup_bars(_spec()) == 50


def test_pending_assumptions_block_approval() -> None:
    spec = _spec()
    assert [(issue.code, issue.path) for issue in approval_blockers(spec)] == [
        ("unapproved_assumption", "/assumptions/0"),
        ("unapproved_assumption", "/assumptions/1"),
        ("unresolved_missing_input", "/missing_inputs/0"),
    ]
    with pytest.raises(SpecificationNotApprovableError):
        approve(spec, approved_by="reviewer", approved_at=APPROVED_AT)


def test_reviewed_specification_is_approved_and_bound_to_its_content() -> None:
    approved = approve(_reviewed(_spec()), approved_by="reviewer", approved_at=APPROVED_AT)
    assert approved["approval"] == {
        "status": "approved",
        "approved_by": "reviewer",
        "approved_at": "2026-12-06T12:00:00Z",
        "content_sha256": content_sha256(approved),
    }
    assert validate(approved) == []


def test_editing_an_approved_specification_invalidates_the_approval() -> None:
    approved = approve(_reviewed(_spec()), approved_by="reviewer", approved_at=APPROVED_AT)
    approved["parameters"]["fast_window"]["value"] = 21
    assert [issue.code for issue in validate(approved)] == ["approval_hash_mismatch"]


def test_claiming_approval_without_review_is_rejected() -> None:
    spec = _spec()
    spec["approval"] = {
        "status": "approved",
        "approved_by": "reviewer",
        "approved_at": "2026-12-06T12:00:00Z",
        "content_sha256": content_sha256(spec),
    }
    codes = [issue.code for issue in validate(spec)]
    assert codes.count("unapproved_assumption") == 2
    assert "unresolved_missing_input" in codes


def test_unknown_parameter_is_a_valid_draft_but_blocks_approval() -> None:
    spec = _reviewed(_spec())
    spec["parameters"]["slow_window"].update(origin="unknown", value=None, evidence=[])
    assert validate(spec) == []
    assert [issue.code for issue in approval_blockers(spec)] == ["unknown_parameter"]


def test_unsupported_requirement_blocks_approval() -> None:
    spec = _reviewed(_spec())
    spec["unsupported_requirements"].append(
        {"id": "u_stops", "description": "Intrabar stop-loss orders", "evidence": ["ev_exit"]}
    )
    assert [issue.code for issue in approval_blockers(spec)] == ["unsupported_requirement"]


def _set(path: tuple[Any, ...], value: Any) -> Mutation:
    def mutate(spec: dict[str, Any]) -> None:
        target: Any = spec
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _delete(path: tuple[Any, ...]) -> Mutation:
    def mutate(spec: dict[str, Any]) -> None:
        target: Any = spec
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return mutate


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        pytest.param(_set(("execution", "leverage"), 2), "/execution/leverage", id="leverage"),
        pytest.param(
            _set(("execution", "position_mode"), "long_short"),
            "/execution/position_mode",
            id="shorting",
        ),
        pytest.param(
            _set(("execution", "fill_time"), "bar_close"),
            "/execution/fill_time",
            id="same-bar-fill",
        ),
        pytest.param(
            _set(("execution", "pyramiding"), True), "/execution/pyramiding", id="pyramid"
        ),
        pytest.param(
            _set(("features", 0, "inputs", 0, "offset_bars"), -1),
            "/features/0/inputs/0/offset_bars",
            id="future-bar-input",
        ),
        pytest.param(_set(("future_return_horizon",), 5), "/", id="unknown-top-level-field"),
        pytest.param(
            _set(("execution", "short_borrow_rate"), 0.01), "/execution", id="later-version-field"
        ),
        pytest.param(_set(("schema_version",), 2), "/schema_version", id="schema-version"),
        pytest.param(
            _set(("market", "symbols"), ["SYN/USD", "ALT/USD"]), "/market/symbols", id="two-assets"
        ),
        pytest.param(
            _set(("parameters", "fast_window", "value"), "20"),
            "/parameters/fast_window/value",
            id="window-as-string",
        ),
        pytest.param(
            _set(("parameters", "fast_window", "value"), 20.5),
            "/parameters/fast_window/value",
            id="fractional-window",
        ),
        pytest.param(
            _delete(("parameters", "fast_window", "origin")),
            "/parameters/fast_window",
            id="missing-origin",
        ),
        pytest.param(
            _set(("parameters", "fast_window", "evidence"), []),
            "/parameters/fast_window/evidence",
            id="stated-without-evidence",
        ),
        pytest.param(
            _set(("parameters", "fast_window", "origin"), "unknown"),
            "/parameters/fast_window/value",
            id="unknown-with-value",
        ),
        pytest.param(
            _delete(("parameters", "fee_bps", "assumption")),
            "/parameters/fee_bps",
            id="assumption-not-recorded",
        ),
        pytest.param(
            _set(("parameters", "fast_window", "lookahead"), True),
            "/parameters/fast_window",
            id="unknown-parameter-field",
        ),
        pytest.param(_set(("approval", "status"), "approved"), "/approval", id="approval-unsigned"),
    ],
)
def test_schema_rejects_unsupported_or_malformed_documents(mutate: Mutation, path: str) -> None:
    issues = validate(_mutated(mutate))
    assert issues
    assert {issue.code for issue in issues} == {"schema"}
    assert path in {issue.path for issue in issues}


def _append_duplicate_evidence(spec: dict[str, Any]) -> None:
    spec["evidence"].append(copy.deepcopy(spec["evidence"][0]))


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        pytest.param(
            _set(("signals", "entry", "evidence"), ["ev_missing"]), "unresolved_evidence", id="ev"
        ),
        pytest.param(
            _set(("features", 0, "parameters", "window"), "medium_window"),
            "unresolved_parameter",
            id="feature-parameter",
        ),
        pytest.param(
            _set(("features", 0, "inputs"), [{"feature": "sma_slow", "offset_bars": 0}]),
            "forward_feature_reference",
            id="forward-feature",
        ),
        pytest.param(
            _set(("features", 0, "inputs", 0, "field"), "high"), "undeclared_field", id="field"
        ),
        pytest.param(
            _set(("data_requirements", "fields"), ["close"]), "undeclared_field", id="no-open"
        ),
        pytest.param(_set(("warmup_bars",), 49), "insufficient_warmup", id="warmup"),
        pytest.param(_set(("parameters", "fast_window", "value"), 0), "out_of_range", id="window"),
        pytest.param(_set(("parameters", "fee_bps", "value"), -1), "out_of_range", id="neg-fee"),
        pytest.param(
            _set(("parameters", "position_fraction", "value"), 0.0), "out_of_range", id="no-size"
        ),
        pytest.param(
            _set(("parameters", "fee_bps", "unit"), "fraction"), "invalid_reference", id="unit"
        ),
        pytest.param(_append_duplicate_evidence, "duplicate_id", id="duplicate-evidence"),
        pytest.param(
            _set(("signals", "entry", "uses"), ["sma_fast"]), "condition_not_in_uses", id="uses"
        ),
        pytest.param(
            _set(("signals", "exit", "uses"), ["sma_fast", "sma_medium"]),
            "unresolved_feature",
            id="rule-feature",
        ),
        pytest.param(
            _set(("parameters", "fee_bps", "assumption"), "a_missing"),
            "unresolved_assumption",
            id="assumption",
        ),
    ],
)
def test_semantic_checks_reject_inconsistent_documents(mutate: Mutation, code: str) -> None:
    assert code in [issue.code for issue in validate(_mutated(mutate))]


def test_adaptation_to_a_crypto_market_is_valid() -> None:
    spec = _spec()
    spec["research_mode"] = "adaptation"
    spec["market"].update(asset_class="crypto_spot", symbols=["BTC/USDT"], venue="example")
    assert validate(spec) == []


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('{"name": "a", "name": "b"}', id="duplicate-key"),
        pytest.param('{"warmup_bars": NaN}', id="nan"),
        pytest.param('{"warmup_bars": Infinity}', id="infinity"),
    ],
)
def test_strict_parser_rejects_ambiguous_json(text: str) -> None:
    with pytest.raises(ValueError, match=r"duplicate JSON key|non-finite"):
        parse_specification(text)


def test_content_hash_ignores_formatting_key_order_and_approval() -> None:
    spec = _spec()
    reordered = json.loads(json.dumps(spec, indent=4, sort_keys=True))
    assert content_sha256(reordered) == content_sha256(spec)
    spec["approval"] = {"status": "rejected"}
    assert content_sha256(spec) == content_sha256(reordered)
    spec["parameters"]["slow_window"]["value"] = 55
    assert content_sha256(spec) != content_sha256(reordered)


def test_canonical_round_trip_preserves_content_and_validity() -> None:
    spec = _spec()
    round_tripped = parse_specification(canonical_json(spec).decode("utf-8"))
    assert round_tripped == spec
    assert validate(round_tripped) == []
    assert canonical_json(round_tripped) == canonical_json(spec)
