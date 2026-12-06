"""A well-behaved strategy: read bars from /input, answer with crossover signals on stdout."""

import csv
import json
from decimal import Decimal
from itertools import accumulate
from pathlib import Path

FAST, SLOW = 20, 50
with Path("/input/syn-usd-1d.csv").open(newline="", encoding="utf-8") as handle:
    closes = [Decimal(row["close"]) for row in csv.DictReader(handle)]
prefix = [Decimal(0), *accumulate(closes)]


def spread(t: int) -> Decimal:
    fast = prefix[t + 1] - prefix[t + 1 - FAST]
    slow = prefix[t + 1] - prefix[t + 1 - SLOW]
    return fast * SLOW - slow * FAST


entries = [t for t in range(SLOW, len(closes)) if spread(t) > 0 >= spread(t - 1)]
exits = [t for t in range(SLOW, len(closes)) if spread(t) < 0 <= spread(t - 1)]
print(json.dumps({"entry_bars": entries, "exit_bars": exits}))
