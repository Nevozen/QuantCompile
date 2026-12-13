"""Lossless, independently verifiable result pages and a bounded browser projection."""

from __future__ import annotations

import hashlib
import json
from bisect import bisect_right
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import IO, Any, Literal

import pyarrow as pa  # type: ignore[import-untyped]
from pydantic import BaseModel, Field, TypeAdapter

from quantcompile.backtesting.frames import FRAME, POINTS, SIDES, Encoder, Frame, Side, Trace
from quantcompile.backtesting.models import Execution, Fill, Metric, Notice, Point, Portfolio, Trade
from quantcompile.backtesting.plans import ResultStorage, RunManifest
from quantcompile.datasets.models import Mark
from quantcompile.errors import ConflictError, InvalidRequestError
from quantcompile.storage.artifacts import ArtifactStore

type Ledger = Literal["fills", "trades", "warnings"]
_LEDGERS: dict[Ledger, TypeAdapter[Any]] = {
    "fills": TypeAdapter(list[Fill]),
    "trades": TypeAdapter(list[Trade]),
    "warnings": TypeAdapter(list[Notice]),
}
_METRICS = TypeAdapter(dict[str, Metric])
_DECIMAL = TypeAdapter(Decimal)
_CODEC = pa.Codec("zstd", compression_level=1)
_PAGE = 1024
_LOG_PAGE = 25
_HEAD = b'{"strategy":{"points":['


class PortfolioView(BaseModel):
    metrics: dict[str, Metric]
    final: Point
    counts: dict[Ledger, int]
    warning_codes: list[str]
    # Epoch milliseconds and display-only coordinates. Inspection always uses exact points.
    equity: list[tuple[int, float]]
    drawdown: list[tuple[int, float]]


class PointPair(BaseModel):
    bar: int
    strategy: Point
    benchmark: Point


class LogPage(BaseModel):
    fills: list[Fill] = []
    trades: list[Trade] = []
    warnings: list[Notice] = []
    timestamps: dict[int, datetime] = {}


class Overview(BaseModel):
    bars: int
    start: datetime
    strategy: PortfolioView
    benchmark: PortfolioView
    excess_total_return: Decimal
    # Join the first visible ledger page on read; do not duplicate it in the stored index.
    first_fills: LogPage | None = Field(default=None, exclude_if=lambda value: value is None)


class Block(BaseModel, frozen=True):
    first: int
    offset: int
    size: int
    raw_size: int
    sha256: str


type Directory = dict[Side, dict[Ledger, list[Block]]]


class Index(BaseModel):
    format_version: Literal[1] = 1
    results_sha256: str
    data_sha256: str
    size: int
    view: Overview
    frames: list[Block]
    blocks: Directory


def _changed() -> ConflictError:
    return ConflictError("results_changed", "The run failed its integrity check.")


def _write(stream: IO[bytes], first: int, raw: bytes) -> Block:
    encoded = _CODEC.compress(raw, asbytes=True)
    block = Block(
        first=first,
        offset=stream.tell(),
        size=len(encoded),
        raw_size=len(raw),
        sha256=hashlib.sha256(encoded).hexdigest(),
    )
    stream.write(encoded)
    return block


def _read(stream: IO[bytes], block: Block) -> bytes:
    stream.seek(block.offset)
    encoded = stream.read(block.size)
    if hashlib.sha256(encoded).hexdigest() != block.sha256:
        raise _changed()
    return bytes(_CODEC.decompress(encoded, block.raw_size, asbytes=True))


def _items(pages: Iterator[bytes]) -> Iterator[bytes]:
    for i, raw in enumerate(pages):
        if i:
            yield b","
        yield raw[1:-1]


def _tail(
    stream: IO[bytes], view: Overview, blocks: Directory, benchmark: Iterator[bytes]
) -> Iterator[bytes]:
    """Continue RESULTS.dump_json after the strategy points, in canonical field order."""
    for side in SIDES:
        if side == "benchmark":
            yield b',"benchmark":{"points":['
            yield from _items(benchmark)
        yield b"],"
        for section in _LEDGERS:
            yield f'"{section}":['.encode()
            yield from _items(_read(stream, block) for block in blocks[side][section])
            yield b"],"
        metrics = view.strategy.metrics if side == "strategy" else view.benchmark.metrics
        yield b'"metrics":' + _METRICS.dump_json(metrics) + b"}"
    yield b',"excess_total_return":' + _DECIMAL.dump_json(view.excess_total_return) + b"}"


class Writer:
    def __init__(self, stream: IO[bytes], temporary: IO[bytes], policy: Execution) -> None:
        self.stream = stream
        self.temporary = temporary
        self.first_return = policy.warmup_bars + 1
        self.interval = policy.bar_interval_seconds
        self.encoders = {s: Encoder(policy.initial_cash, policy.initial_cash) for s in SIDES}
        self.rows = 0
        self.frames: list[Block] = []
        self.blocks: Directory = {s: {part: [] for part in _LEDGERS} for s in SIDES}
        self.counts = {s: dict.fromkeys(_LEDGERS, 0) for s in SIDES}
        self.strategy_hash = hashlib.sha256(_HEAD)
        self.benchmark: list[Block] = []

    def append(self, bars: Sequence[Mark], portfolios: dict[Side, Portfolio]) -> None:
        for start in range(0, len(bars), _PAGE):
            page = slice(start, start + _PAGE)
            traces: dict[Side, Trace] = {}
            for side in SIDES:
                points = portfolios[side].points[page]
                raw = POINTS.dump_json(points)
                traces[side] = self.encoders[side].capture(points, raw)
                # Hash original engine bytes, not the reconstruction. Only benchmark
                # pages must wait for the strategy metrics to complete the v1 hash.
                if side == "strategy":
                    if self.rows:
                        self.strategy_hash.update(b",")
                    self.strategy_hash.update(raw[1:-1])
                else:
                    self.benchmark.append(_write(self.temporary, self.rows, raw))
            frame = Frame.record(
                bars[page], self.interval, max(0, self.first_return - self.rows), traces
            )
            self.frames.append(_write(self.stream, self.rows, FRAME.dump_json(frame)))
            self.rows += len(frame.closes)
        for side, portfolio in portfolios.items():
            self._ledger(side, portfolio)

    def _ledger(self, side: Side, batch: Portfolio) -> None:
        for part, codec in _LEDGERS.items():
            items = getattr(batch, part)
            for start in range(0, len(items), _PAGE):
                page = items[start : start + _PAGE]
                raw = codec.dump_json(page)
                self.blocks[side][part].append(_write(self.stream, self.counts[side][part], raw))
                self.counts[side][part] += len(page)

    def digest(self, view: Overview, checkpoint: Callable[[], None]) -> str:
        digest = self.strategy_hash.copy()
        benchmark = (_read(self.temporary, block) for block in self.benchmark)
        for chunk in _tail(self.stream, view, self.blocks, benchmark):
            checkpoint()
            digest.update(chunk)
        return digest.hexdigest()


def publish(
    store: ArtifactStore, path: Path, view: Overview, writer: Writer, digest: str
) -> ResultStorage:
    data = store.put_staged(path, 4 * 1024**3)
    index = Index(
        results_sha256=digest,
        data_sha256=data.sha256,
        size=data.size,
        view=view,
        frames=writer.frames,
        blocks=writer.blocks,
    )
    return ResultStorage(
        data_sha256=data.sha256,
        index_sha256=store.put_bytes(index.model_dump_json().encode()).sha256,
    )


@dataclass(frozen=True, slots=True)
class Archive:
    path: Path
    index: Index

    @classmethod
    def load(cls, store: ArtifactStore, manifest: RunManifest) -> Archive:
        storage = manifest.storage
        if storage is None:
            raise InvalidRequestError("not_indexed", "Read this run using the full results route.")
        path = store.path(storage.data_sha256)
        if not path.is_file() or not store.exists(storage.index_sha256):
            raise ConflictError("results_missing", "The stored results are missing.")
        raw = store.read_bytes(storage.index_sha256)
        if hashlib.sha256(raw).hexdigest() != storage.index_sha256:
            raise _changed()
        index = Index.model_validate_json(raw)
        if (
            index.results_sha256 != manifest.results_sha256
            or index.data_sha256 != storage.data_sha256
            or index.size != path.stat().st_size
            or index.view.bars != manifest.bars
        ):
            raise _changed()
        return cls(path, index)

    def chunks(self) -> Iterator[bytes]:
        with self.path.open("rb") as stream:
            yield _HEAD
            yield from _items(self._points(stream, "strategy"))
            yield from _tail(
                stream, self.index.view, self.index.blocks, self._points(stream, "benchmark")
            )

    def _points(self, stream: IO[bytes], side: Side) -> Iterator[bytes]:
        for block in self.index.frames:
            yield FRAME.validate_json(_read(stream, block)).canonical(side)

    def _frame(self, bar: int) -> Block:
        frames = self.index.frames
        return frames[bisect_right(frames, bar, key=lambda b: b.first) - 1]

    def _rows(
        self, stream: IO[bytes], side: Side, part: Ledger, offset: int, count: int
    ) -> list[dict[str, Any]]:
        blocks = self.index.blocks[side][part]
        start = bisect_right(blocks, offset, key=lambda b: b.first) - 1
        rows: list[dict[str, Any]] = []
        for i in range(max(0, start), len(blocks)):
            block = blocks[i]
            if block.first >= offset + count:
                break
            # Keep decimals as strings until validating just the requested entries.
            page = json.loads(_read(stream, block))
            rows.extend(page[max(0, offset - block.first) : offset + count - block.first])
        return rows

    def point(self, bar: int) -> PointPair:
        if not 0 <= bar < self.index.view.bars:
            raise InvalidRequestError("invalid_bar", "Choose a bar in this run.")
        block = self._frame(bar)
        with self.path.open("rb") as stream:
            frame = FRAME.validate_json(_read(stream, block))
        return PointPair(
            bar=bar,
            strategy=frame.points("strategy", bar - block.first)[0],
            benchmark=frame.points("benchmark", bar - block.first)[0],
        )

    def overview(self) -> Overview:
        first = self.ledger("strategy", "fills", 0)
        return self.index.view.model_copy(update={"first_fills": first})

    def ledger(self, side: Side, table: Ledger, offset: int) -> LogPage:
        with self.path.open("rb") as stream:
            page = LogPage.model_validate(
                {table: self._rows(stream, side, table, offset, _LOG_PAGE)}
            )
            needed = {n for trade in page.trades for n in (trade.entry_bar, trade.exit_bar)}
            needed.update(w.bar for w in page.warnings)
            # Trades may span batches. Decode each requested timestamp page at most once.
            frames: dict[Block, list[int]] = {}
            for bar in sorted(needed):
                frames.setdefault(self._frame(bar), []).append(bar)
            for block, bars in frames.items():
                frame = FRAME.validate_json(_read(stream, block))
                page.timestamps.update((bar, frame.timestamp(bar - block.first)) for bar in bars)
            return page
