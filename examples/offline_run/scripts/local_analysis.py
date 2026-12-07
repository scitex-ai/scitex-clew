#!/usr/bin/env python3
"""The local step: a recorded session that reads the remote step's output.

Records its input and output with Clew's zero-dependency session (an
``@stx.session`` script does the same through ``stx.io``), then registers the
manuscript value as a claim.

Usage:
    python scripts/local_analysis.py
"""

import json
from pathlib import Path

import scitex_clew as clew


def main() -> int:
    summary_path = Path("data/derived/summary.json")
    result_path = Path("results/effect.json")
    with clew.session(script_path=__file__) as run:
        run.record_input(str(summary_path))
        summary = json.loads(summary_path.read_text())
        effect = {"effect": {"scaled": round(summary["mean_amplitude"] * 2, 3)}}
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(effect, indent=2))
        run.record_output(str(result_path))
    Path("paper.tex").write_text(
        f"The scaled effect was {effect['effect']['scaled']}.\n"
    )
    clew.add_claim(
        "paper.tex",
        "value",
        1,
        str(effect["effect"]["scaled"]),
        source_file=str(result_path),
        source_keys={".": "/effect/scaled"},
    )
    print(f"local step wrote {result_path}: {effect}; claim registered")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
