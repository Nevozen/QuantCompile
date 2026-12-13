"""Lossless spot-v1 point encoding, independent of the dataset and any strategy code."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Literal

from pydantic import TypeAdapter

from quantcompile.backtesting.models import ACCOUNTING, Point
from quantcompile.datasets.models import Mark
from quantcompile.errors import ConflictError

type Side = Literal["strategy", "benchmark"]
SIDES: tuple[Side, ...] = ("strategy", "benchmark")
POINTS = TypeAdapter(list[Point])


@dataclass(slots=True)
class Trace:
    previous: Decimal
    peak: Decimal
    balances: dict[int, tuple[Decimal, Decimal]]
    signals: dict[int, bool]
    sha256: str


@dataclass(slots=True)
class Encoder:
    previous: Decimal
    peak: Decimal

    def capture(self, points: list[Point], raw: bytes) -> Trace:
        balances = {}
        signals = {}
        for i, point in enumerate(points):
            # The engine retains the same immutable Decimal objects between fills.
            # Equality would discard exponent-only changes that matter to the v1 hash.
            if (
                not i
                or point.position is not points[i - 1].position
                or point.cash is not points[i - 1].cash
            ):
                balances[i] = (point.cash, point.position)
            if point.entry or point.exit:
                signals[i] = point.entry
        trace = Trace(self.previous, self.peak, balances, signals, hashlib.sha256(raw).hexdigest())
        self.peak = max(self.peak, max(p.equity for p in points))
        self.previous = points[-1].equity
        return trace


@dataclass(slots=True)
class Frame:
    clock: datetime | list[datetime]
    interval_seconds: int
    closes: list[Decimal]
    first_return: int
    traces: dict[Side, Trace]

    @classmethod
    def record(
        cls,
        bars: Sequence[Mark],
        interval_seconds: int,
        first_return: int,
        traces: dict[Side, Trace],
    ) -> Frame:
        # After interval validation, every step is at least one interval. Only a page
        # with exactly the expected span can omit its individual timestamps.
        start = bars[0].timestamp
        regular = bars[-1].timestamp - start == timedelta(
            seconds=(len(bars) - 1) * interval_seconds
        )
        return cls(
            start if regular else [b.timestamp for b in bars],
            interval_seconds,
            [b.close for b in bars],
            first_return,
            traces,
        )

    def timestamp(self, index: int) -> datetime:
        if isinstance(self.clock, list):
            return self.clock[index]
        return self.clock + timedelta(seconds=index * self.interval_seconds)

    def points(self, side: Side, only: int | None = None) -> list[Point]:
        """Decode a single page. Never carry context or a position from another page."""
        trace = self.traces[side]
        peak, previous = trace.peak, trace.previous
        cash, position = trace.balances[0]
        points = []
        # These are the spot-v1 mark equations, not a new evaluation of orders or fills.
        with localcontext(ACCOUNTING):
            for i, close in enumerate(self.closes):
                if balance := trace.balances.get(i):
                    cash, position = balance
                equity = cash + position * close
                if equity > peak:
                    peak = equity
                if only is None or only == i:
                    flag = trace.signals.get(i)
                    points.append(
                        Point(
                            self.timestamp(i),
                            cash,
                            position,
                            equity,
                            (peak - equity) / peak,
                            equity / previous - 1 if i >= self.first_return else None,
                            flag is True,
                            flag is False,
                        )
                    )
                    if only is not None:
                        break
                previous = equity
        return points

    def canonical(self, side: Side) -> bytes:
        raw = POINTS.dump_json(self.points(side))
        if hashlib.sha256(raw).hexdigest() != self.traces[side].sha256:
            raise ConflictError("results_changed", "The stored points could not be reproduced.")
        return raw


FRAME = TypeAdapter(Frame)
