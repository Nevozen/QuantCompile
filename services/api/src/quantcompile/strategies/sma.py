"""Reviewed example: trailing close SMA crossover. Signals are for the NEXT open."""

from collections.abc import Iterator
from decimal import Decimal, localcontext


def generate_signals(
    bars: list[dict[str, str]], params: dict[str, int], warmup: int
) -> Iterator[tuple[str, bool, bool]]:
    fast, slow = params["fast_window"], params["slow_window"]
    if not 1 <= fast < slow <= warmup:
        raise ValueError("Expected 1 <= fast_window < slow_window <= warmup")

    # Compare sums by cross multiplication, with enough digits for 100,000 decimal128 bars.
    with localcontext() as context:
        context.prec = 50
        totals = [Decimal(0)]
        previous = Decimal(0)
        for index, bar in enumerate(bars):
            totals.append(totals[-1] + Decimal(bar["close"]))
            enter = leave = False
            if index + 1 >= slow:
                short_sum = totals[-1] - totals[-1 - fast]
                long_sum = totals[-1] - totals[-1 - slow]
                spread = short_sum * slow - long_sum * fast
                if index >= warmup:
                    enter = previous <= 0 < spread
                    leave = previous >= 0 > spread
                previous = spread
            yield bar["timestamp"], enter, leave
