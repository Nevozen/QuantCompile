"""Source declarations and the reproducible part of a dataset manifest."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

MAX_BYTES = 10 * 1024 * 1024
MAX_BARS = 100_000
MAX_PARQUET_BYTES = 128 * 1024 * 1024
MAX_PARQUET_BARS = 3_000_000
INTERVALS = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
    "1w": timedelta(weeks=1),
}
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class Bar(NamedTuple):
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class RecentWindow(NamedTuple):
    dataset_id: str
    sha256: str
    bars: tuple[Bar, ...]


class Mark(NamedTuple):
    """Only the fields needed to mark a portfolio and run the installed close SMA."""

    timestamp: datetime
    open: Decimal
    close: Decimal


class Columns(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: Label
    open: Label
    high: Label
    low: Label
    close: Label
    volume: Label


class DatasetImport(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Preserve the canonical JSON of existing CSV declarations and approved runs.
    source_format: Literal["csv", "parquet"] = Field(
        default_factory=lambda: "csv", exclude_if=lambda value: value == "csv"
    )
    symbol: Label
    venue: Label
    timeframe: Literal["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"]
    timezone: Label
    timestamp_convention: Literal["bar_open", "bar_close"]
    source: str = Field(min_length=1, max_length=500)
    license: str = Field(min_length=1, max_length=500)
    columns: Columns


class Gap(BaseModel):
    first_missing: AwareDatetime
    missing_bars: int


class PreviewBar(BaseModel):
    timestamp: AwareDatetime
    open: str
    high: str
    low: str
    close: str
    volume: str


class DatasetReport(BaseModel):
    format_version: Literal[1, 2]
    writer: str
    tzdata: str
    transformations: list[str]
    rows: int
    first_timestamp: AwareDatetime
    last_timestamp: AwareDatetime
    missing_bars: int
    gaps: list[Gap]
    preview: list[PreviewBar]
