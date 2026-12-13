"""Project untrusted, ordered Parquet into typed OHLCV in the bounded import worker."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantcompile.datasets.models import (
    INTERVALS,
    MAX_PARQUET_BARS,
    MAX_PARQUET_BYTES,
    Bar,
    DatasetImport,
    DatasetReport,
    Gap,
    PreviewBar,
)
from quantcompile.errors import InvalidRequestError

STAMP = pa.timestamp("us", "UTC")
WIDE = pa.decimal128(38, 18)
COMPACT = pa.decimal128(18, 2)
GROUP_ROWS = 32_768
MAX_GAPS = 10_000
_US = timedelta(microseconds=1)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class _WideDecimalsRequiredError(Exception):
    """Restart with full scale if any batch cannot be represented exactly as cents."""


def _numbers(values: Any, compact: bool) -> Any:
    kind = values.type
    if not (pa.types.is_integer(kind) or pa.types.is_decimal(kind) or pa.types.is_floating(kind)):
        raise InvalidRequestError("invalid_number", "Use numeric Parquet columns for OHLCV.")
    if pa.types.is_floating(kind):
        if not pc.all(pc.is_finite(values)).as_py():
            raise InvalidRequestError("invalid_number", "OHLCV must be finite.")
        if compact and pa.types.is_float64(kind):
            # Within this range the spacing is below one cent. Require an exact binary
            # round trip, not a tolerance or an unconditional cast that rounds prices.
            scaled = pc.round(pc.multiply(values, 100.0))
            if (
                pc.max(pc.abs(scaled)).as_py() < 2**51
                and pc.all(pc.equal(pc.divide(scaled, 100.0), values)).as_py()
            ):
                return values.cast(COMPACT)
            raise _WideDecimalsRequiredError
        # A direct float -> decimal128(38,18) cast exposes the binary approximation.
        values = values.cast(pa.string())
    try:
        exact = values.cast(WIDE)
    except pa.ArrowInvalid as exc:
        raise InvalidRequestError(
            "invalid_number", "OHLCV must fit 20 whole and 18 fractional decimal digits."
        ) from exc
    if not compact:
        return exact
    try:
        return exact.cast(COMPACT)
    except pa.ArrowInvalid as exc:
        raise _WideDecimalsRequiredError from exc


def validate_ohlcv(columns: list[Any]) -> None:
    opening, high, low, close, volume = columns
    if (
        pc.any(pc.less_equal(low, 0)).as_py()
        or pc.any(pc.less(opening, low)).as_py()
        or pc.any(pc.less(close, low)).as_py()
        or pc.any(pc.greater(opening, high)).as_py()
        or pc.any(pc.greater(close, high)).as_py()
    ):
        raise InvalidRequestError("invalid_ohlc", "Invalid OHLC price bounds.")
    if pc.any(pc.less(volume, 0)).as_py():
        raise InvalidRequestError("negative_volume", "Volume cannot be negative.")


def ordered_gaps(ticks: Any, previous: int | None, interval: int, gaps: list[Gap]) -> None:
    def check(before: int, after: int) -> None:
        if before == after:
            raise InvalidRequestError("duplicate_timestamp", "Duplicate Parquet timestamp.")
        if before > after:
            raise InvalidRequestError("unsorted", "Sort the Parquet file by ascending timestamp.")
        steps, remainder = divmod(after - before, interval)
        if remainder:
            raise InvalidRequestError("off_interval", "Timestamp is off the declared interval.")
        if steps > 1:
            if len(gaps) == MAX_GAPS:
                raise InvalidRequestError("too_many_gaps", f"Import at most {MAX_GAPS} gaps.")
            gaps.append(
                Gap(first_missing=_EPOCH + (before + interval) * _US, missing_bars=steps - 1)
            )

    if previous is not None:
        check(previous, ticks[0].as_py())
    irregular = pc.not_equal(pc.pairwise_diff_checked(ticks), interval)
    for index in pc.indices_nonzero(irregular).to_pylist():
        check(ticks[index - 1].as_py(), ticks[index].as_py())


def _convert(
    source: Any, names: list[str], options: DatasetImport, output: Path, *, compact: bool
) -> DatasetReport:
    interval = INTERVALS[options.timeframe] // _US
    shift = options.timestamp_convention == "bar_close"
    fields = list(Bar._fields)
    schema = pa.schema(
        [(fields[0], STAMP), *((name, COMPACT if compact else WIDE) for name in fields[1:])]
    )
    encoding = {
        fields[0]: "DELTA_BINARY_PACKED",
        **dict.fromkeys(fields[1:], "DELTA_BINARY_PACKED" if compact else "BYTE_STREAM_SPLIT"),
    }
    steps = [
        "Map Parquet columns",
        "Read UTC timestamps",
        "Convert numeric values to exact decimals",
    ]
    if shift:
        steps.append(f"Subtract {options.timeframe} from bar closes")
    rows = 0
    last = None
    gaps: list[Gap] = []
    preview: list[PreviewBar] = []
    with pq.ParquetWriter(
        str(output),
        schema,
        version="2.6",
        compression="zstd",
        compression_level=1,
        use_dictionary=False,
        store_decimal_as_integer=True,
        column_encoding=encoding,
    ) as writer:
        for batch in source.iter_batches(batch_size=GROUP_ROWS, columns=names, use_threads=False):
            if not batch.num_rows:
                continue
            rows += batch.num_rows
            if rows > source.metadata.num_rows or any(c.null_count for c in batch.columns):
                raise InvalidRequestError(
                    "invalid_parquet", "Inconsistent row count or null OHLCV."
                )
            ticks = batch.column(names[0]).cast(STAMP).cast(pa.int64())
            if shift:
                ticks = pc.subtract_checked(ticks, interval)
            ordered_gaps(ticks, last, interval, gaps)
            last = ticks[-1].as_py()
            numbers = [_numbers(batch.column(name), compact) for name in names[1:]]
            validate_ohlcv(numbers)
            normalized = pa.RecordBatch.from_arrays([ticks.cast(STAMP), *numbers], schema=schema)
            writer.write_batch(normalized)
            for row in normalized.slice(0, max(0, 5 - len(preview))).to_pylist():
                preview.append(
                    PreviewBar(
                        timestamp=row["timestamp"],
                        **{
                            key: format(row[key], "f").rstrip("0").rstrip(".") for key in fields[1:]
                        },
                    )
                )
    if rows != source.metadata.num_rows or last is None:
        raise InvalidRequestError("invalid_parquet", "Incomplete Parquet dataset.")
    return DatasetReport(
        format_version=2,
        writer=f"pyarrow {pa.__version__}",
        tzdata=version("tzdata"),
        transformations=steps,
        rows=rows,
        first_timestamp=preview[0].timestamp,
        last_timestamp=_EPOCH + last * _US,
        gaps=gaps,
        missing_bars=sum(gap.missing_bars for gap in gaps),
        preview=preview,
    )


def normalize_parquet(path: Path, options: DatasetImport, output: Path) -> DatasetReport:
    if path.stat().st_size > MAX_PARQUET_BYTES:
        raise InvalidRequestError("too_large", "Import a Parquet file of at most 128 MiB.")
    names = [getattr(options.columns, key) for key in Bar._fields]
    if len(set(names)) != len(names):
        raise InvalidRequestError("invalid_mapping", "Map each field to a different column.")
    try:
        with pq.ParquetFile(
            str(path),
            pre_buffer=False,
            arrow_extensions_enabled=False,
            thrift_string_size_limit=1 << 20,
            thrift_container_size_limit=100_000,
            page_checksum_verification=True,
        ) as source:
            meta = source.metadata
            if not 0 < meta.num_rows <= MAX_PARQUET_BARS:
                raise InvalidRequestError("invalid_rows", f"Import 1 to {MAX_PARQUET_BARS} bars.")
            if meta.num_columns > 128 or meta.num_row_groups > 4096:
                raise InvalidRequestError("invalid_parquet", "Too many columns or row groups.")
            schema = source.schema_arrow
            if len(schema.names) != len(set(schema.names)) or any(
                pa.types.is_nested(kind) for kind in schema.types
            ):
                raise InvalidRequestError("invalid_header", "Use unique, flat Parquet columns.")
            for field, name in zip(Bar._fields, names, strict=True):
                if name not in schema.names:
                    raise InvalidRequestError(
                        "invalid_mapping", f"No matching Parquet column for {field}."
                    )
            stamp = schema.field(names[0]).type
            if (
                options.timezone != "UTC"
                or not pa.types.is_timestamp(stamp)
                or stamp.tz not in (None, "UTC")
            ):
                raise InvalidRequestError(
                    "invalid_timestamp", "Use a UTC Parquet timestamp column and UTC time zone."
                )
            for i in range(meta.num_row_groups):
                group = meta.row_group(i)
                if any(group.column(schema.get_field_index(name)).file_path for name in names):
                    raise InvalidRequestError(
                        "invalid_parquet", "External Parquet files are not supported."
                    )
            try:
                return _convert(source, names, options, output, compact=True)
            except _WideDecimalsRequiredError:
                return _convert(source, names, options, output, compact=False)
    except (OSError, ValueError, TypeError, OverflowError, NotImplementedError, KeyError) as exc:
        raise InvalidRequestError(
            "invalid_parquet", "Unable to read the Parquet bars without loss."
        ) from exc
