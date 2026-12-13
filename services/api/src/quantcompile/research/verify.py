"""Offline verification worker. Never import, compile or run the source in the archive."""

from __future__ import annotations

import hashlib
import io
import sys
import threading
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from quantcompile.backtesting.engine import evaluate
from quantcompile.backtesting.models import RESULTS
from quantcompile.backtesting.plans import RunManifest, RunReview
from quantcompile.datasets.models import Bar, Columns
from quantcompile.datasets.normalize import normalize
from quantcompile.datasets.parquet import normalize_parquet
from quantcompile.datasets.reader import Timeline, read_bars
from quantcompile.errors import AppError
from quantcompile.jobs.manager import JobContext
from quantcompile.papers.limits import limit_current_process
from quantcompile.research.archive import can_include, digest, unpack
from quantcompile.research.bindings import check_inputs, check_validation
from quantcompile.research.report import normalized_csv, result_files
from quantcompile.storage.artifacts import ArtifactStore
from quantcompile.strategies import signals
from quantcompile.validation.evaluate import execute
from quantcompile.validation.protocol import derive
from quantcompile_contracts.specification import parse_specification

FAILURE = 2
MISSING_DATA = 3
CUSTOM = 4
MISMATCH = 5


def _inputs(raw: bytes) -> tuple[RunManifest, RunReview, dict[str, Any], dict[str, bytes]]:
    manifest, members = unpack(raw)
    review = RunReview.model_validate_json(members["run-config.json"])
    spec = parse_specification(members["specification.json"].decode())
    check_inputs(review, manifest, spec, members["strategy.py"].decode())
    check_validation(members["validation.json"], manifest)
    metadata = parse_specification(members["dataset-manifest.json"].decode())
    environment = parse_specification(members["environment.lock"].decode())
    plan = review.plan
    if (
        metadata["included"] is not ("dataset.csv" in members)
        or metadata["declaration"] != plan.dataset.model_dump(mode="json")
        or metadata["parquet_sha256"] != plan.parquet_sha256
        or metadata["csv_sha256"] != plan.csv_sha256
        or metadata["report_sha256"] != plan.report_sha256
        or ("dataset.csv" in members and not can_include(plan.dataset, plan.csv_sha256))
        or environment
        != {
            "versions": manifest.versions,
            "engine": plan.engine,
            "runtime": plan.runtime,
            "worker_image": plan.worker_image,
        }
    ):
        raise ValueError
    return manifest, review, spec, members


def _bars(review: RunReview, included: bytes | None, original: bytes | None) -> list[Bar]:
    plan = review.plan
    declaration = plan.dataset
    normalized = Path("normalized.parquet")
    if declaration.source_format == "parquet":
        source = Path("original.parquet")
        with source.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != plan.csv_sha256:
                raise ValueError
        quality = normalize_parquet(source, declaration, normalized)
        if digest(quality.model_dump_json().encode()) != plan.report_sha256:
            raise ValueError
        return read_bars(normalized, plan.parquet_sha256, plan.start, plan.end)
    if original is not None:
        if digest(original) != plan.csv_sha256:
            raise ValueError
        csv = original
    elif included is not None:
        csv = included
        declaration = declaration.model_copy(
            update={
                "timezone": "UTC",
                "timestamp_convention": "bar_open",
                "columns": Columns.model_validate({key: key for key in Bar._fields}),
            }
        )
    else:
        raise ValueError
    with io.StringIO(csv.decode("utf-8-sig"), newline="") as stream:
        quality = normalize(stream, declaration, normalized)
    if original is not None and digest(quality.model_dump_json().encode()) != plan.report_sha256:
        raise ValueError
    series = read_bars(normalized, plan.parquet_sha256)
    if included is not None and normalized_csv(series) != included:
        raise ValueError
    bars = [bar for bar in series if plan.start <= bar.timestamp <= plan.end]
    if not bars or bars[0].timestamp != plan.start or bars[-1].timestamp != plan.end:
        raise ValueError
    return bars


def _replay(
    manifest: RunManifest,
    review: RunReview,
    spec: dict[str, Any],
    members: dict[str, bytes],
) -> int:
    plan = review.plan
    if plan.runtime != "builtin_sma" or members["strategy.py"] != signals.SMA_SOURCE.encode():
        return CUSTOM
    supplied = Path("original.csv")
    original = supplied.read_bytes() if supplied.is_file() else None
    parquet = Path("original.parquet").is_file()
    if parquet != (plan.dataset.source_format == "parquet"):
        return MISSING_DATA
    if not parquet and original is None and "dataset.csv" not in members:
        return MISSING_DATA
    bars = _bars(review, members.get("dataset.csv"), original)
    if (
        not bars
        or len(bars) != manifest.bars
        or bars[0].timestamp != plan.start
        or bars[-1].timestamp != plan.end
    ):
        return MISMATCH
    stop = threading.Event()
    # Only the installed, reviewed function is callable. In particular there is no Docker
    # fallback or execution path for a supplied strategy here.
    source = signals.SMA_SOURCE
    if study := review.protocol:
        split = next(
            (i for i, bar in enumerate(bars) if bar.timestamp == study.experiment.holdout_start), -1
        )
        timeline = Timeline(len(bars), split, bars[split - 1].timestamp if split > 0 else None)
        if derive(plan, timeline, study.experiment, prior_exposure=study.prior_exposure) != study:
            return MISMATCH
        context = JobContext(
            manifest.run_id, "replay", plan.project_id, {}, 1, stop, lambda *_: None
        )
        store = ArtifactStore(Path("recomputed"))
        full, evidence = execute(context, store, plan, study, review.digest(), bars, source, spec)
        if full != manifest.results_sha256 or evidence != manifest.validation:
            return MISMATCH
        results = RESULTS.validate_json(store.read_bytes(full))
    else:
        flags = signals.generate(source, bars, spec, stop)
        results = evaluate(bars, flags, plan.execution)
        if digest(RESULTS.dump_json(results)) != manifest.results_sha256:
            return MISMATCH
    if any(members[key] != data for key, data in result_files(results).items()):
        return MISMATCH
    return 0


def main() -> int:
    limit_current_process(3 * 1024**3)
    try:
        args = _inputs(Path("research.zip").read_bytes())
        if "--replay" in sys.argv[1:]:
            return _replay(*args)
        return 0
    except (AppError, BadZipFile, ValueError, TypeError, KeyError, RecursionError, ArithmeticError):
        return FAILURE


if __name__ == "__main__":
    raise SystemExit(main())
