"""Build a small real project whose conclusion rests on other claims.

``concl`` (text, no source file) rests on ``stat`` (a statistic written by a
recorded run) and on ``config.yaml`` (a ``file:`` support). No mocks: a real
tracker run, real registrations, in the caller's store.
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path

import scitex_clew as clew
from scitex_clew._db._paths import project_root
from scitex_clew._tracker import SessionTracker


def build_supports_project(root: Path) -> Path:
    """Register the claims under ``root`` and return it."""
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    try:
        with project_root(root), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            script = root / "make.py"
            script.write_text("# make\n")
            out = root / "stat.json"
            out.write_text('{"p": 0.01}\n')
            tracker = SessionTracker("S1", script_path=str(script))
            tracker.record_output(out)
            tracker.finalize()
            (root / "config.yaml").write_text("alpha: 0.05\n")
            paper = str(root / "paper.tex")
            clew.add_claim(paper, "statistic", claim_id="stat", source_file=str(out))
            clew.add_claim(
                paper,
                "text",
                claim_id="concl",
                claim_value="Hence the effect is real.",
                supports=["stat", "file:config.yaml"],
            )
    finally:
        if prev is None:
            os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
        else:
            os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev
    return root
