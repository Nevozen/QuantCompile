"""Batch the reviewed SMA and both portfolios without resetting their history."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal, DecimalException, localcontext
from math import ceil
from operator import attrgetter
from pathlib import Path
from typing import IO, Any

from quantcompile.backtesting.engine import Book, advance
from quantcompile.backtesting.frames import SIDES, Side
from quantcompile.backtesting.indexed import Overview, PortfolioView, Writer, publish
from quantcompile.backtesting.models import ACCOUNTING, Point, Portfolio
from quantcompile.backtesting.plans import ResultStorage, RunPlan
from quantcompile.datasets.models import Mark
from quantcompile.datasets.reader import iter_bars
from quantcompile.errors import InvalidRequestError
from quantcompile.jobs.manager import JobContext
from quantcompile.storage.artifacts import ArtifactStore
from quantcompile.strategies import signals

BLOCK_BARS = 8192
_BUCKETS = 320


class _Series:
    def __init__(self, plan: RunPlan, rows: int, rates: IO[str]) -> None:
        self.book = Book.open(plan.execution)
        self.rates = rates
        self.width = ceil(rows / _BUCKETS)
        self.pending: list[Point] = []
        self.equity: list[tuple[int, float]] = []
        self.drawdown: list[tuple[int, float]] = []
        self.codes: set[str] = set()
        self.warnings = 0
        self.final: Point | None = None

    def _plot(self, points: list[Point]) -> None:
        for field, curve in (("equity", self.equity), ("drawdown", self.drawdown)):
            get = attrgetter(field)
            low, high = min(points, key=get), max(points, key=get)
            for point in sorted((low, high), key=attrgetter("timestamp")):
                stamp = int(point.timestamp.timestamp() * 1000)
                if not curve or curve[-1][0] != stamp:
                    curve.append((stamp, float(get(point))))

    def append(self, block: Portfolio, rates: list[Decimal]) -> None:
        if rates:
            self.rates.write("\n".join(map(str, rates)) + "\n")
        self.warnings += len(block.warnings)
        self.codes.update(w.code for w in block.warnings)
        if self.final is None:
            self._plot(block.points[:1])
        self.final = block.points[-1]
        points = self.pending + block.points
        stop = len(points) // self.width * self.width
        for i in range(0, stop, self.width):
            self._plot(points[i : i + self.width])
        self.pending = points[stop:]

    def _returns(self, context: JobContext) -> Iterator[Decimal]:
        self.rates.seek(0)
        for i, line in enumerate(self.rates):
            if i % BLOCK_BARS == 0:
                context.check_cancelled()
            yield Decimal(line)

    def finish(self, plan: RunPlan, context: JobContext) -> PortfolioView:
        if self.final is None or self.final.timestamp != plan.end:
            raise InvalidRequestError("missing_endpoint", "Missing end of the reviewed window.")
        if self.pending:
            self._plot(self.pending)
        self._plot([self.final])
        totals = self.book.totals
        return PortfolioView(
            metrics=totals.finish(self._returns(context), plan.execution, self.book.regular),
            final=self.final,
            warning_codes=sorted(self.codes),
            counts={"fills": totals.fills, "trades": totals.trades, "warnings": self.warnings},
            equity=self.equity,
            drawdown=self.drawdown,
        )


def run_sma(
    store: ArtifactStore,
    scratch: Path,
    data: Path,
    plan: RunPlan,
    spec: dict[str, Any],
    rows: int,
    context: JobContext,
) -> tuple[str, ResultStorage]:
    if rows <= plan.execution.warmup_bars + 1:
        raise InvalidRequestError("insufficient_data", "Need two or more bars after warm-up.")
    context.milestone(f"Verifying and streaming {rows:,} bars")
    try:
        with store.staging_path() as path, localcontext(ACCOUNTING):
            with (
                path.open("w+b") as output,
                tempfile.TemporaryFile(dir=scratch) as pages,
                tempfile.TemporaryFile("w+t", dir=scratch, encoding="ascii", newline="\n") as left,
                tempfile.TemporaryFile("w+t", dir=scratch, encoding="ascii", newline="\n") as right,
            ):
                writer = Writer(output, pages, plan.execution)
                strategy = _Series(plan, rows, left)
                benchmark = _Series(plan, rows, right)
                source = iter_bars(data, plan.parquet_sha256, plan.start, plan.end, Mark)
                batches = signals.sma_batches(source, spec, BLOCK_BARS, context.cancel_event)
                warmup = plan.execution.warmup_bars
                interval = timedelta(seconds=plan.execution.bar_interval_seconds)
                for i, (bars, flags) in enumerate(batches):
                    if i == 0 and bars[0].timestamp != plan.start:
                        raise InvalidRequestError(
                            "missing_endpoint", "Missing start of the reviewed window."
                        )
                    final = bars[-1].timestamp == plan.end
                    start = warmup - strategy.book.offset
                    if 0 <= start < len(bars):
                        # An ordered window longer than its observed bar count proves a gap.
                        # Avoid spooling returns that cannot be used for risk statistics.
                        regular = plan.end - bars[start].timestamp == (rows - warmup - 1) * interval
                        strategy.book.regular = benchmark.book.regular = regular
                    portfolios: dict[Side, Portfolio] = {}
                    for side, series, orders in zip(
                        SIDES, (strategy, benchmark), (flags, None), strict=True
                    ):
                        block, rates = advance(
                            series.book,
                            bars,
                            orders,
                            plan.execution,
                            context.check_cancelled,
                            final=final,
                        )
                        series.append(block, rates)
                        portfolios[side] = block
                    writer.append(bars, portfolios)
                    if i % 8 == 7:
                        context.milestone(f"Computed {strategy.book.offset:,} of {rows:,} bars")
                if strategy.book.offset != rows:
                    raise InvalidRequestError("dataset_changed", "The reviewed bar count changed.")
                context.milestone("Computing risk statistics and sealing result pages")
                view = Overview(
                    bars=rows,
                    start=plan.start,
                    strategy=strategy.finish(plan, context),
                    benchmark=benchmark.finish(plan, context),
                    excess_total_return=(strategy.book.totals.equity - benchmark.book.totals.equity)
                    / plan.execution.initial_cash,
                )
                digest = writer.digest(view, context.check_cancelled)
            context.check_cancelled()
            return digest, publish(store, path, view, writer, digest)
    except DecimalException as exc:
        raise InvalidRequestError("invalid_arithmetic", "Inputs exceed numeric limits.") from exc
