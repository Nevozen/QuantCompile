"""Load only the verified Parquet format emitted by QuantCompile (ADR-0012)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, NamedTuple

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantcompile.datasets.models import MAX_BARS, MAX_PARQUET_BARS, Bar
from quantcompile.datasets.parquet import COMPACT, STAMP, WIDE
from quantcompile.errors import InvalidRequestError

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_US = timedelta(microseconds=1)


@contextmanager
def _verified(data: bytes | Path, sha256: str) -> Iterator[Any]:
    # Use the same native handle for hashing and reading. Python adapters can start
    # an I/O thread even with use_threads=False, forbidden in the replay worker.
    try:
        with pa.BufferReader(data) if isinstance(data, bytes) else pa.OSFile(str(data)) as source:
            digest = hashlib.sha256()
            while chunk := source.read_buffer(1024 * 1024):
                digest.update(chunk)
            if digest.hexdigest() != sha256:
                raise InvalidRequestError(
                    "dataset_changed", "The Parquet data no longer matches its hash."
                )
            source.seek(0)
            with pq.ParquetFile(source, pre_buffer=False) as parquet:
                schema = parquet.schema_arrow
                if (
                    not 0 < parquet.metadata.num_rows <= MAX_PARQUET_BARS
                    or schema.names != list(Bar._fields)
                    or schema.types not in ([STAMP, *[WIDE] * 5], [STAMP, *[COMPACT] * 5])
                ):
                    raise InvalidRequestError("invalid_parquet", "Not a normalized OHLCV dataset.")
                yield parquet
    except (OSError, ValueError, OverflowError) as exc:
        raise InvalidRequestError("invalid_parquet", "Unable to read stored OHLCV data.") from exc


def _batches(
    parquet: Any, start: datetime | None, end: datetime | None, *, time_only: bool = False
) -> Iterator[Any]:
    lo = (start - _EPOCH) // _US if start else None
    hi = (end - _EPOCH) // _US if end else None
    groups = []
    for i in range(parquet.num_row_groups):
        stats = parquet.metadata.row_group(i).column(0).statistics
        if (
            stats
            and stats.has_min_max
            and ((lo is not None and stats.max_raw < lo) or (hi is not None and stats.min_raw > hi))
        ):
            continue
        groups.append(i)
    for batch in parquet.iter_batches(
        batch_size=16_384,
        row_groups=groups,
        columns=["timestamp"] if time_only else None,
        use_threads=False,
    ):
        if any(column.null_count for column in batch.columns):
            raise InvalidRequestError("invalid_parquet", "Unexpected null in OHLCV data.")
        ticks = batch.column(0).cast(pa.int64())
        first = pc.sum(pc.less(ticks, lo)).as_py() if lo is not None else 0
        stop = pc.sum(pc.less_equal(ticks, hi)).as_py() if hi is not None else len(ticks)
        if stop > first:
            yield batch.slice(first, stop - first)


def iter_bars(
    data: bytes | Path, sha256: str, start: datetime | None = None, end: datetime | None = None
) -> Iterator[Bar]:
    with _verified(data, sha256) as parquet:
        for batch in _batches(parquet, start, end):
            ticks = batch.column(0).cast(pa.int64()).to_pylist()
            times = (_EPOCH + tick * _US for tick in ticks)
            # Normalize compact storage to the same scale as v1, including trailing
            # zeros: the strategy contract and the exact engine JSON depend on it.
            values = [
                map(Decimal, col.cast(WIDE).cast(pa.string()).to_pylist())
                for col in batch.columns[1:]
            ]
            yield from map(Bar, times, *values)


def read_bars(
    data: bytes | Path, sha256: str, start: datetime | None = None, end: datetime | None = None
) -> list[Bar]:
    bars: list[Bar] = []
    for bar in iter_bars(data, sha256, start, end):
        if len(bars) >= MAX_BARS:
            raise InvalidRequestError(
                "window_too_large", "Choose a window of at most 100,000 bars."
            )
        bars.append(bar)
    return bars


class Timeline(NamedTuple):
    rows: int
    split: int
    development_end: datetime | None


def read_timeline(
    data: Path, sha256: str, start: datetime, end: datetime, holdout: datetime
) -> Timeline:
    """Freeze an exact holdout without materializing a single price or volume."""
    with _verified(data, sha256) as parquet:
        times = pa.chunked_array(
            [b.column(0) for b in _batches(parquet, start, end, time_only=True)], type=STAMP
        )
        if not len(times) or times[0].as_py() != start or times[-1].as_py() != end:
            raise InvalidRequestError(
                "missing_endpoint", "Choose existing UTC bar opens as endpoints."
            )
        split = pc.index(times, pa.scalar(holdout, type=STAMP)).as_py()
        return Timeline(len(times), split, times[split - 1].as_py() if split > 0 else None)
