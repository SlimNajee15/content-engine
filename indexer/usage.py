"""What the AI calls cost: totals per step from db/usage.csv (written by indexer/providers.py).

    .venv\\Scripts\\python -m indexer.usage [--days 30]

Prices are per million tokens (input / output / cache read), Claude API list prices, Dec 2026.
Thinking counts as output. Update PRICES when models or prices change.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta

from .providers import USAGE_LOG

PRICES = {"claude-opus-5-5": (4.0, 20.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 0.10),
          "claude-haiku-5-5": (0.10, 0.50, 0.01)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    if not USAGE_LOG.exists():
        print("  no usage logged yet (logging started 2026-12-01)")
        return
    since = datetime.now() - timedelta(days=a.days)
    tot = defaultdict(lambda: [0, 0, 0, 0, 0.0])
    for r in csv.DictReader(USAGE_LOG.open(encoding="utf-8")):
        if datetime.fromisoformat(r["time"]) < since:
            continue
        pi, po, pc = PRICES.get(r["model"], (0, 0, 0))
        i, o, c, w = int(r["input"]), int(r["output"]), int(r["cache_read"]), int(r["cache_write"])
        t = tot[r["step"]]
        t[0] += 1; t[1] += i + w; t[2] += o; t[3] += c
        half = 0.5 if r["job"].endswith(":batch") else 1.0  # Batch API = half price
        t[4] += half * (i * pi + w * pi * 1.25 + o * po + c * pc) / 1e6
    print(f"  last {a.days} days            calls   input tok  output tok  cache read    cost")
    for step, (n, i, o, c, usd) in sorted(tot.items(), key=lambda x: -x[1][4]):
        print(f"  {step:22} {n:6} {i:11,} {o:11,} {c:11,}  ${usd:7.2f}")
    print(f"  {'TOTAL':22} {sum(t[0] for t in tot.values()):6} {'':35}  ${sum(t[4] for t in tot.values()):7.2f}")


if __name__ == "__main__":
    main()
