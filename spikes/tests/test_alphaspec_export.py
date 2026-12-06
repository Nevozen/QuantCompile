from __future__ import annotations

from typing import Any

import alphaspec
import pytest

from quantcompile_fixtures.paths import SPECIFICATIONS_DIR
from quantcompile_spikes.strategy_spec.alphaspec_export import (
    DROPPED_FIELDS,
    UnsupportedExportError,
    to_alphaspec_artifact,
)
from quantcompile_spikes.strategy_spec.validation import parse_specification

SPEC_PATH = SPECIFICATIONS_DIR / "synthetic-sma-crossover.spec.json"


def _crypto_spec() -> dict[str, Any]:
    spec = parse_specification(SPEC_PATH.read_text(encoding="utf-8"))
    assert isinstance(spec, dict)
    spec["research_mode"] = "adaptation"
    spec["market"].update(asset_class="crypto_spot", symbols=["BTC/USDT"], venue="example")
    return spec


def test_export_passes_alphaspec_schema_and_lint_rules() -> None:
    report = alphaspec.validate(to_alphaspec_artifact(_crypto_spec()).artifact)
    assert report.ok
    assert report.issues == []


def test_export_preserves_parameters_rules_and_execution_timing() -> None:
    artifact = to_alphaspec_artifact(_crypto_spec()).artifact
    assert artifact["contractVersion"] == "0.4"
    assert artifact["market"] == "crypto_spot"
    assert artifact["dsl"]["params"] == {"fast_window": 20, "slow_window": 50}
    assert artifact["dsl"]["indicators"] == {
        "sma_fast": {"type": "SMA", "period": {"ref": "fast_window"}},
        "sma_slow": {"type": "SMA", "period": {"ref": "slow_window"}},
    }
    assert artifact["dsl"]["entry"]["type"] == "CROSS_UP"
    assert artifact["dsl"]["exit"]["type"] == "CROSS_DOWN"
    assert artifact["execution"] == {"fillTiming": "NEXT_OPEN"}
    assert artifact["sizing"] == {"positionMode": "FIXED_PCT", "targetPctPerOrder": 100.0}
    assert artifact["universe"] == {"mode": "SYMBOLS", "symbols": ["BTCUSDT"]}


def test_export_reports_what_alphaspec_cannot_carry() -> None:
    exported = to_alphaspec_artifact(_crypto_spec())
    assert {"evidence", "assumptions", "costs", "warmup_bars", "research_mode"} <= set(
        exported.dropped
    )
    assert exported.dropped == DROPPED_FIELDS
    assert any("CROSS_UP" in note for note in exported.approximations)


def test_synthetic_market_has_no_alphaspec_equivalent() -> None:
    spec = parse_specification(SPEC_PATH.read_text(encoding="utf-8"))
    with pytest.raises(UnsupportedExportError, match="no AlphaSpec market id"):
        to_alphaspec_artifact(spec)


def test_rule_without_condition_cannot_be_exported() -> None:
    spec = _crypto_spec()
    del spec["signals"]["exit"]["condition"]
    with pytest.raises(UnsupportedExportError, match="no machine-readable condition"):
        to_alphaspec_artifact(spec)


def test_feature_outside_the_mapping_cannot_be_exported() -> None:
    spec = _crypto_spec()
    spec["features"][1]["kind"] = "exponential_moving_average"
    with pytest.raises(UnsupportedExportError, match="not an SMA"):
        to_alphaspec_artifact(spec)


def test_invalid_specification_is_not_exported() -> None:
    spec = _crypto_spec()
    spec["execution"]["leverage"] = 3
    with pytest.raises(UnsupportedExportError, match="not valid"):
        to_alphaspec_artifact(spec)
