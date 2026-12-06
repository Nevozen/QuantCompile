"""Paper analysis contract, schema version 1: a structured, evidence-linked research record."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Any, Final

from jsonschema import Draft202012Validator

from quantcompile_contracts.specification import Issue, canonical_json, parse_specification

SCHEMA_PACKAGE: Final = "quantcompile_contracts.schemas"
SCHEMA_FILE: Final = "paper-analysis.v1.schema.json"
FINDING_KEYS: Final = (
    "objective",
    "hypothesis",
    "key_findings",
    "asset_universe",
    "dataset",
    "sampling_frequency",
    "sample_period",
    "features",
    "signal_construction",
    "entry_rules",
    "exit_rules",
    "position_sizing",
    "execution_assumptions",
    "evaluation_method",
    "reported_results",
    "baseline",
    "costs",
    "limitations",
    "prerequisites",
)

parse_analysis = parse_specification


@cache
def load_schema() -> dict[str, Any]:
    text = files(SCHEMA_PACKAGE).joinpath(SCHEMA_FILE).read_text(encoding="utf-8")
    schema: dict[str, Any] = json.loads(text)
    Draft202012Validator.check_schema(schema)
    return schema


def _pointer(parts: Any) -> str:
    return "".join(f"/{part}" for part in parts) or "/"


def validate(document: object) -> list[Issue]:
    validator = Draft202012Validator(load_schema())
    errors = sorted(
        validator.iter_errors(document),
        key=lambda error: (_pointer(error.absolute_path), error.message),
    )
    return [Issue("schema", _pointer(error.absolute_path), error.message) for error in errors]


def content_sha256(document: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(document)).hexdigest()


def evidence_locations(document: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    """Every evidence locator with its JSON pointer; call only on schema-valid documents."""
    locations: list[tuple[str, Mapping[str, Any]]] = []
    for key in FINDING_KEYS:
        for index, item in enumerate(document["findings"][key]["evidence"]):
            locations.append((f"/findings/{key}/evidence/{index}", item))
    for flag_index, flag in enumerate(document["flags"]):
        for index, item in enumerate(flag["evidence"]):
            locations.append((f"/flags/{flag_index}/evidence/{index}", item))
    return locations


def blank_analysis(title: str) -> dict[str, Any]:
    """A valid starting point in which every finding is explicitly unknown."""
    return {
        "schema_version": 1,
        "bibliography": {
            "title": title[:500] or "Untitled paper",
            "authors": [],
            "year": None,
            "venue": "",
            "identifier": "",
        },
        "findings": {
            key: {"status": "unknown", "text": "", "evidence": []} for key in FINDING_KEYS
        },
        "flags": [],
        "open_questions": [],
    }
