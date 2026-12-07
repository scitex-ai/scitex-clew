#!/usr/bin/env python3
"""The "remote" step: runs where no Clew store is reachable (e.g. a GPU job on a cluster).

Reads the raw recording and writes a derived summary. Pure stdlib, no Clew
calls: the run is described afterwards by ``clew offline-run write``.

Usage:
    python scripts/remote_step.py
"""

import csv
import json
from pathlib import Path


def main() -> int:
    rows = list(csv.DictReader(Path("data/raw/signal.csv").open()))
    values = [float(r["amplitude"]) for r in rows]
    summary = {"n": len(values), "mean_amplitude": round(sum(values) / len(values), 4)}
    out = Path("data/derived/summary.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2))
    print(f"remote step wrote {out}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
