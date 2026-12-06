"""S0-B spike: export the supported subset of a specification to an AlphaSpec 0.4 artifact.

The export is one-way and lossy by design. AlphaSpec has no fields for paper evidence, assumption
review, unknown inputs, research mode, warm-up or costs, so those are reported in ``dropped``.
Mappings whose meaning AlphaSpec does not pin down are reported in ``approximations``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from quantcompile_spikes.strategy_spec.validation import Spec, validate

CONTRACT_VERSION: Final = "0.4"
PRODUCER: Final = "quantcompile-spike-s0b@0.1"
_MARKETS: Final = {"crypto_spot": "crypto_spot"}
_OPERATORS: Final = {
    "crosses_above": "CROSS_UP",
    "crosses_below": "CROSS_DOWN",
    "greater_than": "GT",
    "less_than": "LT",
}
DROPPED_FIELDS: Final = (
    "research_mode",
    "source",
    "evidence",
    "assumptions",
    "missing_inputs",
    "unsupported_requirements",
    "approval",
    "costs",
    "warmup_bars",
    "data_requirements",
    "execution.conflict_policy",
    "parameters.*.origin",
    "parameters.*.evidence",
)
APPROXIMATIONS: Final = (
    "crosses_above/crosses_below define the equality case (a(t-1) <= b(t-1)); AlphaSpec's "
    "CROSS_UP/CROSS_DOWN boundary semantics are left to the runtime.",
    "fraction_of_cash maps to FIXED_PCT of equity; they coincide only because positions are "
    "long-only without pyramiding, so cash equals equity at every entry.",
)


class UnsupportedExportError(ValueError):
    """The specification uses something the AlphaSpec mapping does not cover."""


@dataclass(frozen=True, slots=True)
class AlphaSpecExport:
    artifact: dict[str, Any]
    dropped: tuple[str, ...]
    approximations: tuple[str, ...]


def _operand(operand: Mapping[str, Any], indicator_ids: set[str]) -> dict[str, Any]:
    if "feature" in operand and operand["feature"] in indicator_ids:
        return {"ind": operand["feature"]}
    if "parameter" in operand:
        return {"ref": operand["parameter"]}
    if "constant" in operand:
        return {"const": operand["constant"]}
    raise UnsupportedExportError(
        f"operand {dict(operand)} has no AlphaSpec equivalent in this mapping"
    )


def _rule(spec: Spec, side: str, indicator_ids: set[str]) -> dict[str, Any]:
    condition = spec["signals"][side].get("condition")
    if condition is None:
        raise UnsupportedExportError(f"the {side} rule has no machine-readable condition")
    return {
        "type": _OPERATORS[condition["operator"]],
        "left": _operand(condition["left"], indicator_ids),
        "right": _operand(condition["right"], indicator_ids),
    }


def to_alphaspec_artifact(spec: Spec) -> AlphaSpecExport:
    issues = validate(spec)
    if issues:
        raise UnsupportedExportError(
            f"the specification is not valid: {issues[0].code} at {issues[0].path}"
        )
    market = _MARKETS.get(spec["market"]["asset_class"])
    if market is None:
        raise UnsupportedExportError(
            f"no AlphaSpec market id for {spec['market']['asset_class']!r}"
        )

    parameters = spec["parameters"]
    used_parameters: dict[str, Any] = {}
    indicators: dict[str, Any] = {}
    for feature in spec["features"]:
        source = feature["inputs"]
        if feature["kind"] != "simple_moving_average" or source != [
            {"field": "close", "offset_bars": 0}
        ]:
            raise UnsupportedExportError(
                f"feature {feature['id']!r} is not an SMA of the current close"
            )
        window = feature["parameters"]["window"]
        used_parameters[window] = parameters[window]["value"]
        indicators[feature["id"]] = {"type": "SMA", "period": {"ref": window}}

    fraction = parameters[spec["execution"]["sizing"]["fraction_parameter"]]["value"]
    indicator_ids = set(indicators)
    artifact = {
        "contractVersion": CONTRACT_VERSION,
        "kind": "artifact",
        "title": spec["name"],
        "note": (
            f"Exported from QuantCompile specification {spec['spec_id']} revision "
            f"{spec['revision']}. Evidence, assumptions, costs and approval are not carried over."
        ),
        "market": market,
        "timeframe": spec["market"]["timeframe"],
        "dsl": {
            "version": 1,
            "params": used_parameters,
            "indicators": indicators,
            "entry": _rule(spec, "entry", indicator_ids),
            "exit": _rule(spec, "exit", indicator_ids),
        },
        "execution": {"fillTiming": "NEXT_OPEN"},
        "sizing": {"positionMode": "FIXED_PCT", "targetPctPerOrder": fraction * 100},
        "universe": {
            "mode": "SYMBOLS",
            "symbols": [symbol.replace("/", "") for symbol in spec["market"]["symbols"]],
        },
        "producer": {"kind": "HUMAN", "name": PRODUCER},
    }
    return AlphaSpecExport(artifact=artifact, dropped=DROPPED_FIELDS, approximations=APPROXIMATIONS)
