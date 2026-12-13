"""The only worker output accepted by the accounting engine."""

from __future__ import annotations

import io
import json
import threading
from collections.abc import Iterable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib.resources import files
from itertools import batched, zip_longest
from typing import Any, NamedTuple

from quantcompile.datasets.models import Bar, Mark
from quantcompile.errors import InvalidRequestError
from quantcompile.jobs.manager import JobCancelledError
from quantcompile.strategies import docker, sma
from quantcompile_contracts.specification import canonical_json

SMA_SOURCE = (files("quantcompile.strategies") / "sma.py").read_text(encoding="utf-8")


class Signal(NamedTuple):
    entry: bool
    exit: bool


_FLAT = Signal(False, False)
_ENTER = Signal(True, False)
_EXIT = Signal(False, True)


def _inputs(bars: Sequence[Bar]) -> list[dict[str, str]]:
    return [
        {
            "timestamp": bar.timestamp.isoformat().replace("+00:00", "Z"),
            "open": format(bar.open, "f"),
            "high": format(bar.high, "f"),
            "low": format(bar.low, "f"),
            "close": format(bar.close, "f"),
            "volume": format(bar.volume, "f"),
        }
        for bar in bars
    ]


def _sma_inputs(bars: Sequence[Bar | Mark]) -> list[dict[str, str]]:
    return [
        {"timestamp": bar.timestamp.isoformat().replace("+00:00", "Z"), "close": str(bar.close)}
        for bar in bars
    ]


def _validated(raw: Iterable[object], inputs: list[dict[str, str]], warmup: int) -> list[Signal]:
    output: list[Signal] = []
    for i, (row, bar) in enumerate(zip_longest(raw, inputs)):
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 3
            or bar is None
            or row[0] != bar["timestamp"]
            or not isinstance(row[1], bool)
            or not isinstance(row[2], bool)
        ):
            raise InvalidRequestError(
                "invalid_signals", f"Expected one aligned timestamp and two booleans at bar {i}."
            )
        if row[1] and row[2]:
            raise InvalidRequestError("conflicting_signals", f"Conflicting signals at bar {i}.")
        if i < warmup and (row[1] or row[2]):
            raise InvalidRequestError("signal_during_warmup", f"Signal during warm-up at bar {i}.")
        output.append(_ENTER if row[1] else _EXIT if row[2] else _FLAT)
    return output


def generate(
    source: str, bars: Sequence[Bar], spec: dict[str, Any], cancel: threading.Event
) -> list[Signal]:
    if cancel.is_set():
        raise JobCancelledError
    params = {name: item["value"] for name, item in spec["parameters"].items()}
    warmup = spec["warmup_bars"]
    if source == SMA_SOURCE:
        # Call only the packaged function. No text supplied by the user runs on the host.
        inputs = _sma_inputs(bars)
        return _validated(sma.generate_signals(inputs, params, warmup), inputs, warmup)
    inputs = _inputs(bars)
    payload = canonical_json({"source": source, "bars": inputs, "params": params, "warmup": warmup})
    data = docker.isolated(payload, len(inputs), cancel)
    try:
        return _validated((json.loads(line) for line in io.BytesIO(data)), inputs, warmup)
    except (ValueError, RecursionError) as exc:
        raise InvalidRequestError("invalid_signals", "Invalid worker response.") from exc


def sma_batches[T: (Bar, Mark)](
    bars: Iterable[T], spec: dict[str, Any], size: int, cancel: threading.Event
) -> Iterator[tuple[tuple[T, ...], list[Signal]]]:
    """Run the installed example with enough trailing history for the previous spread."""
    params = {name: item["value"] for name, item in spec["parameters"].items()}
    slow = params["slow_window"]
    history: list[dict[str, str]] = []
    offset = 0
    for block in batched(bars, size, strict=False):
        if cancel.is_set():
            raise JobCancelledError
        inputs = history + _sma_inputs(block)
        warmup = max(slow, spec["warmup_bars"] - offset + len(history))
        flags = _validated(sma.generate_signals(inputs, params, warmup), inputs, warmup)
        yield block, flags[len(history) :]
        history = inputs[-slow:]
        offset += len(block)


def preflight(source: str, spec: dict[str, Any], cancel: threading.Event) -> None:
    """Exercise the contract on deterministic data before sharing any selected bars."""
    start = datetime(2000, 1, 1, tzinfo=UTC)
    bars = []
    for i in range(min(1024, spec["warmup_bars"] + 64)):
        value = Decimal(100 + i % 13)
        bars.append(Bar(start + timedelta(days=i), value, value, value, value, Decimal(100)))
    generate(source, bars, spec, cancel)
