"""S0-B spike: validate QuantCompile strategy specifications (schema version 1 draft).

Validation has two layers, like AlphaSpec's validator: the JSON Schema checks structure and the
single supported execution model; semantic checks cover what a schema cannot express (references,
warm-up, value ranges and approval gates). Semantic checks run only on schema-valid documents.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from importlib.resources import files
from typing import Any, Final

from jsonschema import Draft202012Validator

SCHEMA_PACKAGE: Final = "quantcompile_spikes.strategy_spec"
SCHEMA_FILE: Final = "strategy-specification.v1.schema.json"
WINDOWED_KINDS: Final = frozenset(
    {
        "simple_moving_average",
        "exponential_moving_average",
        "rolling_max",
        "rolling_min",
        "rate_of_change",
    }
)
Spec = Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class Issue:
    code: str
    path: str
    message: str


class SpecificationNotApprovableError(Exception):
    def __init__(self, issues: Sequence[Issue]) -> None:
        super().__init__("; ".join(f"{issue.code} at {issue.path}" for issue in issues))
        self.issues = tuple(issues)


@cache
def load_schema() -> dict[str, Any]:
    text = files(SCHEMA_PACKAGE).joinpath(SCHEMA_FILE).read_text(encoding="utf-8")
    schema: dict[str, Any] = json.loads(text)
    Draft202012Validator.check_schema(schema)
    return schema


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _reject_constant(name: str) -> None:
    raise ValueError(f"non-finite JSON number {name} is not allowed")


def parse_specification(text: str) -> Any:
    """Parse JSON strictly: duplicate keys and NaN or Infinity literals are errors."""
    return json.loads(
        text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant
    )


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def content_sha256(spec: Spec) -> str:
    """Hash every field except ``approval``, so recording an approval does not change the hash."""
    body = {key: value for key, value in spec.items() if key != "approval"}
    return hashlib.sha256(canonical_json(body)).hexdigest()


def _pointer(parts: Iterable[object]) -> str:
    return "".join(f"/{part}" for part in parts) or "/"


def schema_issues(spec: object) -> list[Issue]:
    validator = Draft202012Validator(load_schema())
    errors = sorted(
        validator.iter_errors(spec),
        key=lambda error: (_pointer(error.absolute_path), error.message),
    )
    return [Issue("schema", _pointer(error.absolute_path), error.message) for error in errors]


def required_warmup_bars(spec: Spec) -> int | None:
    """Bars of history needed before the first signal, or None when a window is unknown.

    The result adds one bar because rules may compare a feature with its previous value, as
    crossovers do; that makes the estimate conservative for rules that do not.
    """
    lookback: dict[str, int] = {}
    for feature in spec["features"]:
        if feature["kind"] == "custom":
            return None
        own = 0
        if feature["kind"] in WINDOWED_KINDS:
            parameter = spec["parameters"].get(feature["parameters"].get("window", ""))
            window = parameter["value"] if parameter else None
            if not isinstance(window, int) or isinstance(window, bool) or window < 1:
                return None
            own = window if feature["kind"] == "rate_of_change" else window - 1
        deepest = 0
        for source in feature["inputs"]:
            upstream = lookback.get(source["feature"], 0) if "feature" in source else 0
            deepest = max(deepest, upstream + source["offset_bars"])
        lookback[feature["id"]] = own + deepest
    return max(lookback.values(), default=-1) + 1


def approval_blockers(spec: Spec) -> list[Issue]:
    """Everything that prevents approving the specification for execution."""
    issues = [
        Issue("unknown_parameter", f"/parameters/{name}", f"parameter {name!r} has no known value")
        for name, parameter in spec["parameters"].items()
        if parameter["origin"] == "unknown"
    ]
    referenced = {p["assumption"] for p in spec["parameters"].values() if "assumption" in p}
    statuses = {item["id"]: item["status"] for item in spec["assumptions"]}
    for index, item in enumerate(spec["assumptions"]):
        if (item["blocking"] or item["id"] in referenced) and item["status"] != "approved":
            issues.append(
                Issue(
                    "unapproved_assumption",
                    f"/assumptions/{index}",
                    f"assumption {item['id']!r} is {item['status']}",
                )
            )
    for index, item in enumerate(spec["missing_inputs"]):
        resolved = bool(item["resolved_by"]) and all(
            statuses.get(ref) == "approved" for ref in item["resolved_by"]
        )
        if item["blocking"] and not resolved:
            issues.append(
                Issue(
                    "unresolved_missing_input",
                    f"/missing_inputs/{index}",
                    f"missing input {item['id']!r} is not resolved by approved assumptions",
                )
            )
    issues.extend(
        Issue("unsupported_requirement", f"/unsupported_requirements/{index}", item["description"])
        for index, item in enumerate(spec["unsupported_requirements"])
    )
    return issues


class _SemanticChecker:
    def __init__(self, spec: Spec) -> None:
        self.spec = spec
        self.issues: list[Issue] = []
        self.evidence_ids = {item["id"] for item in spec["evidence"]}
        self.assumption_ids = {item["id"] for item in spec["assumptions"]}
        self.parameters: Mapping[str, Any] = spec["parameters"]
        self.feature_ids = {item["id"] for item in spec["features"]}
        self.fields = set(spec["data_requirements"]["fields"])

    def run(self) -> list[Issue]:
        self._unique_ids()
        self._parameters()
        self._features()
        self._signals()
        self._execution_and_costs()
        self._open_items()
        required = required_warmup_bars(self.spec)
        if required is not None and self.spec["warmup_bars"] < required:
            self._add(
                "insufficient_warmup",
                "/warmup_bars",
                f"{self.spec['warmup_bars']} bars is less than the {required} the features need",
            )
        if self.spec["approval"]["status"] == "approved":
            self.issues.extend(approval_blockers(self.spec))
            if self.spec["approval"]["content_sha256"] != content_sha256(self.spec):
                self._add(
                    "approval_hash_mismatch",
                    "/approval/content_sha256",
                    "the specification changed after it was approved",
                )
        return self.issues

    def _add(self, code: str, path: str, message: str) -> None:
        self.issues.append(Issue(code, path, message))

    def _evidence(self, refs: Sequence[str], path: str) -> None:
        for index, ref in enumerate(refs):
            if ref not in self.evidence_ids:
                self._add(
                    "unresolved_evidence", f"{path}/{index}", f"evidence {ref!r} is undefined"
                )

    def _parameter_exists(self, name: str, path: str) -> bool:
        if name not in self.parameters:
            self._add("unresolved_parameter", path, f"parameter {name!r} is not defined")
            return False
        return True

    def _unique_ids(self) -> None:
        collections = ("evidence", "features", "assumptions", "missing_inputs")
        for collection in (*collections, "unsupported_requirements"):
            seen: set[str] = set()
            for index, item in enumerate(self.spec[collection]):
                if item["id"] in seen:
                    self._add(
                        "duplicate_id", f"/{collection}/{index}/id", f"{item['id']!r} repeats"
                    )
                seen.add(item["id"])

    def _parameters(self) -> None:
        for name, parameter in self.parameters.items():
            path = f"/parameters/{name}"
            self._evidence(parameter["evidence"], f"{path}/evidence")
            assumption = parameter.get("assumption")
            if assumption is not None and assumption not in self.assumption_ids:
                self._add(
                    "unresolved_assumption", f"{path}/assumption", f"{assumption!r} undefined"
                )
            value = parameter["value"]
            if value is None or isinstance(value, bool):
                continue
            if value < parameter.get("minimum", value) or value > parameter.get("maximum", value):
                self._add("out_of_range", f"{path}/value", f"{value} is outside the declared range")

    def _features(self) -> None:
        declared: set[str] = set()
        for index, feature in enumerate(self.spec["features"]):
            path = f"/features/{index}"
            self._evidence(feature["evidence"], f"{path}/evidence")
            for argument, name in feature["parameters"].items():
                self._parameter_exists(name, f"{path}/parameters/{argument}")
            window = feature["parameters"].get("window")
            if feature["kind"] in WINDOWED_KINDS and (
                window is None or self.parameters.get(window, {}).get("type") != "integer"
            ):
                self._add("invalid_window", f"{path}/parameters", "needs an integer 'window'")
            for input_index, source in enumerate(feature["inputs"]):
                input_path = f"{path}/inputs/{input_index}"
                if "field" in source and source["field"] not in self.fields:
                    self._add("undeclared_field", input_path, f"{source['field']!r} not required")
                if "feature" in source and source["feature"] not in declared:
                    self._add(
                        "forward_feature_reference",
                        input_path,
                        f"feature {source['feature']!r} must be defined earlier in the list",
                    )
            declared.add(feature["id"])

    def _signals(self) -> None:
        for side in ("entry", "exit"):
            rule = self.spec["signals"][side]
            path = f"/signals/{side}"
            self._evidence(rule["evidence"], f"{path}/evidence")
            for index, feature in enumerate(rule["uses"]):
                if feature not in self.feature_ids:
                    self._add(
                        "unresolved_feature", f"{path}/uses/{index}", f"{feature!r} undefined"
                    )
            condition = rule.get("condition")
            for operand_side in ("left", "right") if condition else ():
                operand = condition[operand_side]
                operand_path = f"{path}/condition/{operand_side}"
                if "feature" in operand and operand["feature"] not in rule["uses"]:
                    self._add("condition_not_in_uses", operand_path, "list the feature in 'uses'")
                if "parameter" in operand:
                    self._parameter_exists(operand["parameter"], operand_path)
                if "field" in operand and operand["field"] not in self.fields:
                    self._add(
                        "undeclared_field", operand_path, f"{operand['field']!r} not required"
                    )

    def _execution_and_costs(self) -> None:
        self._evidence(self.spec["market"]["evidence"], "/market/evidence")
        self._evidence(self.spec["execution"]["evidence"], "/execution/evidence")
        if "open" not in self.fields:
            self._add(
                "undeclared_field", "/data_requirements/fields", "next-open fills need 'open'"
            )
        sizing = self.spec["execution"]["sizing"]["fraction_parameter"]
        self._numeric("/execution/sizing/fraction_parameter", sizing, "fraction", upper=1.0)
        costs = self.spec["costs"]
        self._numeric("/costs/fee_bps_parameter", costs["fee_bps_parameter"], "bps")
        self._numeric("/costs/slippage_bps_parameter", costs["slippage_bps_parameter"], "bps")

    def _numeric(self, path: str, name: str, unit: str, upper: float | None = None) -> None:
        if not self._parameter_exists(name, path):
            return
        parameter = self.parameters[name]
        if parameter["type"] != "number" or parameter.get("unit") != unit:
            self._add("invalid_reference", path, f"{name!r} must be a number with unit {unit!r}")
            return
        value = parameter["value"]
        if value is None:
            return
        positive_fraction = unit != "fraction" or value > 0
        if value < 0 or not positive_fraction or (upper is not None and value > upper):
            self._add("out_of_range", f"/parameters/{name}/value", f"{value} is not allowed here")

    def _open_items(self) -> None:
        for index, item in enumerate(self.spec["missing_inputs"]):
            path = f"/missing_inputs/{index}"
            self._evidence(item["evidence"], f"{path}/evidence")
            for ref_index, ref in enumerate(item["resolved_by"]):
                if ref not in self.assumption_ids:
                    self._add("unresolved_assumption", f"{path}/resolved_by/{ref_index}", ref)
        for index, item in enumerate(self.spec["unsupported_requirements"]):
            self._evidence(item["evidence"], f"/unsupported_requirements/{index}/evidence")


def validate(spec: object) -> list[Issue]:
    """Return every schema issue, or, for schema-valid documents, every semantic issue."""
    issues = schema_issues(spec)
    if issues or not isinstance(spec, Mapping):
        return issues
    return _SemanticChecker(spec).run()


def approve(spec: Spec, *, approved_by: str, approved_at: datetime) -> dict[str, Any]:
    """Return an approved copy bound to the content hash, or raise if anything blocks approval."""
    issues = validate(spec)
    if not issues:
        issues = approval_blockers(spec)
    if issues:
        raise SpecificationNotApprovableError(issues)
    if approved_at.tzinfo is None:
        raise ValueError("approved_at must be timezone-aware")
    approved = copy.deepcopy(dict(spec))
    approved["approval"] = {
        "status": "approved",
        "approved_by": approved_by,
        "approved_at": approved_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "content_sha256": content_sha256(spec),
    }
    return approved
