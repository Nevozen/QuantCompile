"""Load only the verified Parquet format emitted by QuantCompile (ADR-0012)."""

from __future__ import annotations

import hashlib

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantcompile.datasets.models import MAX_BARS, Bar
from quantcompile.errors import InvalidRequestError


def read_bars(data: bytes, sha256: str) -> list[Bar]:
    if hashlib.sha256(data).hexdigest() != sha256:
        raise InvalidRequestError("dataset_changed", "The Parquet data no longer matches its hash.")
    try:
        # Python file adapters can start an I/O thread even with use_threads=False.
        # Use Arrow's native buffer so replay works under Linux's no-child limit.
        with pq.ParquetFile(pa.BufferReader(data)) as parquet:
            schema = parquet.schema_arrow
            if (
                not 0 < parquet.metadata.num_rows <= MAX_BARS
                or schema.names != list(Bar._fields)
                or schema.types != [pa.timestamp("us", "UTC"), *[pa.decimal128(38, 18)] * 5]
            ):
                raise InvalidRequestError("invalid_parquet", "Not a v1 OHLCV dataset.")
            bars: list[Bar] = []
            for batch in parquet.iter_batches(batch_size=8192, use_threads=False):
                if any(column.null_count for column in batch.columns):
                    raise InvalidRequestError("invalid_parquet", "Unexpected null in OHLCV data.")
                bars.extend(
                    Bar(*row) for row in zip(*(c.to_pylist() for c in batch.columns), strict=True)
                )
            return bars
    except (OSError, ValueError, OverflowError) as exc:
        raise InvalidRequestError("invalid_parquet", "Unable to read stored OHLCV data.") from exc
