"""Normalize continuous OHLCV bars without repairing data or rounding decimals (ADR-0005)."""

from __future__ import annotations

import csv
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib.metadata import version
from importlib.resources import files
from itertools import pairwise
from operator import itemgetter
from pathlib import Path
from typing import Any, TextIO
from zoneinfo import ZoneInfo

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.csv as pacsv  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantcompile.datasets.models import (
    INTERVALS,
    MAX_BARS,
    MAX_BYTES,
    Bar,
    DatasetImport,
    DatasetReport,
    Gap,
    PreviewBar,
)
from quantcompile.datasets.parquet import STAMP, WIDE, ordered_gaps, validate_ohlcv
from quantcompile.errors import InvalidRequestError

_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?)?"
)
_DECIMAL = re.compile(r"[+-]?[0-9]{1,20}(?:\.[0-9]{1,18})?")


def _zone(key: str) -> ZoneInfo:
    # Use the same rules on Windows and Unix, independent of the host's zone database.
    package = files("tzdata")
    if key not in (package / "zones").read_text(encoding="ascii").splitlines():
        raise InvalidRequestError("invalid_timezone", "Use an IANA time zone, e.g. Asia/Jakarta.")
    with (package / "zoneinfo" / key).open("rb") as stream:
        return ZoneInfo.from_file(stream, key)


def _timestamp(text: str, zone: ZoneInfo, shift: timedelta, line: int) -> datetime:
    try:
        if not _TIMESTAMP.fullmatch(text):
            raise ValueError
        value = datetime.fromisoformat(text)
        if zone.key == "UTC":
            # UTC has no folds or gaps; an explicit offset must still agree.
            if value.tzinfo is None:
                value = value.replace(tzinfo=UTC)
            elif value.tzinfo != UTC:
                raise InvalidRequestError(
                    "invalid_timestamp",
                    f"Line {line}: offset does not match the declared time zone.",
                )
            return value - shift
        wall = value.replace(tzinfo=None)
        if value.tzinfo is None:
            value = wall.replace(tzinfo=zone)
            if value.utcoffset() != value.replace(fold=1).utcoffset():
                raise InvalidRequestError(
                    "invalid_timestamp", f"Line {line}: ambiguous or nonexistent local time."
                )
        utc = value.astimezone(UTC)
        if utc.astimezone(zone).replace(tzinfo=None) != wall:
            raise InvalidRequestError(
                "invalid_timestamp", f"Line {line}: offset does not match the declared time zone."
            )
        return utc - shift
    except (ValueError, OverflowError) as exc:
        raise InvalidRequestError(
            "invalid_timestamp", f"Line {line}: expected an ISO 8601 timestamp."
        ) from exc


def _number(text: str, column: str, line: int) -> Decimal:
    if not _DECIMAL.fullmatch(text):
        raise InvalidRequestError(
            "invalid_number",
            f"Line {line}: {column} must be decimal (max 20 whole and 18 fractional digits).",
        )
    return Decimal(text)


def _read(stream: TextIO, options: DatasetImport, shift: timedelta) -> list[Bar]:
    zone = _zone(options.timezone)
    reader = csv.reader(stream, strict=True)
    headers = [name.strip() for name in next(reader, [])]
    if not headers or not all(headers) or len(set(headers)) != len(headers):
        raise InvalidRequestError("invalid_header", "Expected unique, non-empty CSV headers.")
    names = options.columns.model_dump()
    if len(set(names.values())) != len(names):
        raise InvalidRequestError("invalid_mapping", "Map each field to a different column.")
    for field, name in names.items():
        if name not in headers:
            raise InvalidRequestError("invalid_mapping", f"No matching CSV column for {field}.")
    indices = [headers.index(names[field]) for field in Bar._fields]
    bars: list[Bar] = []
    seen: set[datetime] = set()
    for row in reader:
        line = reader.line_num
        if len(bars) >= MAX_BARS:
            raise InvalidRequestError("too_many_rows", f"Import at most {MAX_BARS} bars.")
        if len(row) != len(headers):
            raise InvalidRequestError("invalid_row", f"Line {line}: wrong number of columns.")
        stamp, *values = (row[i].strip() for i in indices)
        timestamp = _timestamp(stamp, zone, shift, line)
        if timestamp in seen:
            raise InvalidRequestError("duplicate_timestamp", f"Line {line}: duplicate timestamp.")
        seen.add(timestamp)
        opening, high, low, close, volume = (
            _number(text, field, line) for text, field in zip(values, Bar._fields[1:], strict=True)
        )
        if not 0 < low <= min(opening, close) <= max(opening, close) <= high:
            raise InvalidRequestError("invalid_ohlc", f"Line {line}: invalid OHLC price bounds.")
        if volume < 0:
            raise InvalidRequestError("negative_volume", f"Line {line}: volume cannot be negative.")
        bars.append(Bar(timestamp, opening, high, low, close, volume))
    if not bars:
        raise InvalidRequestError("empty_dataset", "The CSV has no data rows.")
    return bars


def _gaps(bars: list[Bar], interval: timedelta) -> list[Gap]:
    gaps = []
    for before, after in pairwise(bars):
        steps, remainder = divmod(after.timestamp - before.timestamp, interval)
        if remainder:
            raise InvalidRequestError(
                "off_interval", f"{after.timestamp.isoformat()} is off the declared interval."
            )
        if steps > 1:
            gaps.append(Gap(first_missing=before.timestamp + interval, missing_bars=steps - 1))
    return gaps


def _table(bars: list[Bar]) -> Any:
    arrays = [
        pa.array([bar[i] for bar in bars], type=STAMP if i == 0 else WIDE)
        for i in range(len(Bar._fields))
    ]
    return pa.Table.from_arrays(arrays, names=list(Bar._fields))


def _ordered_utc(text: str, options: DatasetImport) -> tuple[Any, list[Bar], list[Gap]] | None:
    """Fast path for plain six-column UTC exports; defer everything else to the CSV reader."""
    names = [getattr(options.columns, key) for key in Bar._fields]
    header = text[:1024].partition("\n")[0].removesuffix("\r").split(",")
    if (
        not 65536 <= len(text) <= MAX_BYTES
        or len(header) != 6
        or len(set(names)) != 6
        or set(header) != set(names)
        or '"' in text
        or not text.isascii()
        or text.count("\n") > MAX_BARS + 1
    ):
        return None
    try:
        raw = pacsv.read_csv(
            pa.BufferReader(text.encode("ascii")),
            read_options=pacsv.ReadOptions(use_threads=False, block_size=len(text) + 1),
            parse_options=pacsv.ParseOptions(ignore_empty_lines=False),
            convert_options=pacsv.ConvertOptions(
                column_types=dict.fromkeys(names, pa.string()), include_columns=names
            ),
        )
        if not 0 < raw.num_rows <= MAX_BARS:
            return None
        stamp, *fields = (column.combine_chunks() for column in raw.columns)
        utc = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
        if not pc.all(pc.match_substring_regex(stamp, utc)).as_py() or not all(
            pc.all(pc.match_substring_regex(c, f"^{_DECIMAL.pattern}$")).as_py() for c in fields
        ):
            return None
        times = stamp.cast(STAMP)
        gaps: list[Gap] = []
        interval = INTERVALS[options.timeframe] // timedelta(microseconds=1)
        ordered_gaps(times.cast(pa.int64()), None, interval, gaps)
        numbers = [column.cast(WIDE) for column in fields]
        validate_ohlcv(numbers)
        table = pa.Table.from_arrays([times, *numbers], names=list(Bar._fields))
        preview = [
            Bar(times[i].as_py(), *(Decimal(c[i].as_py()) for c in fields))
            for i in range(min(5, raw.num_rows))
        ]
        return table, preview, gaps
    except (pa.ArrowInvalid, InvalidRequestError, OverflowError):
        # Preserve sorting, line numbers and the v1 error codes on the general path.
        return None


def normalize(stream: TextIO, options: DatasetImport, output: Path) -> DatasetReport:
    interval = INTERVALS[options.timeframe]
    shift = interval if options.timestamp_convention == "bar_close" else timedelta()
    steps = ["Map CSV columns", "Convert timestamps to UTC"]
    if shift:
        steps.append(f"Subtract {options.timeframe} from bar closes")
    try:
        ordered = None
        if options.timezone == "UTC" and not shift and stream.seekable():
            start = stream.tell()
            ordered = _ordered_utc(stream.read(MAX_BYTES + 1), options)
            if ordered is None:
                stream.seek(start)
        if ordered is not None:
            table, preview, gaps = ordered
        else:
            bars = _read(stream, options, shift)
            if any(a.timestamp > b.timestamp for a, b in pairwise(bars)):
                bars.sort(key=itemgetter(0))
                steps.append("Sort by ascending timestamp")
            gaps = _gaps(bars, interval)
            table, preview = _table(bars), bars[:5]
    except (UnicodeDecodeError, csv.Error) as exc:
        raise InvalidRequestError("invalid_csv", "Expected a comma-separated UTF-8 file.") from exc

    pq.write_table(
        table, output, version="2.6", compression="NONE", use_dictionary=False, row_group_size=65536
    )
    return DatasetReport(
        format_version=1,
        writer=f"pyarrow {pa.__version__}",
        tzdata=version("tzdata"),
        transformations=steps,
        rows=table.num_rows,
        first_timestamp=preview[0].timestamp,
        last_timestamp=table.column(0)[-1].as_py(),
        missing_bars=sum(gap.missing_bars for gap in gaps),
        gaps=gaps,
        preview=[
            PreviewBar(
                timestamp=bar.timestamp,
                open=format(bar.open, "f"),
                high=format(bar.high, "f"),
                low=format(bar.low, "f"),
                close=format(bar.close, "f"),
                volume=format(bar.volume, "f"),
            )
            for bar in preview
        ],
    )
