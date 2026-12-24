#!/usr/bin/env python3
"""What to tell an author whose claim names a source that no run produced.

Two different mistakes lead there. The file exists but was written outside a
session; or the path is wrong and there is no such file, often because a session
saves beside its script (``scripts/age_out/age.json``) and not where the author
looked (``results/age.json``). Each gets its own sentence, and the second one
names the recorded files of the same name.
"""

from __future__ import annotations

from pathlib import Path

RECENT_RUNS = 50
SHOWN = 3


def recorded_namesakes(db, source_file: str) -> list[str]:
    """Outputs of recent runs that carry the source's file name and still exist."""
    name = Path(source_file).name
    found: list[str] = []
    for run in db.list_runs(limit=RECENT_RUNS):
        for path in db.get_file_hashes(run["session_id"], role="output"):
            if Path(path).name == name and path not in found and Path(path).exists():
                found.append(path)
    return found[:SHOWN]


def no_producer_message(db, source_file: str) -> str:
    """One warning: what is wrong, what to do, what happens otherwise."""
    end = (
        "This claim will be registered as NO_LINEAGE and rejected by "
        "`clew verify --strict`."
    )
    if Path(source_file).exists():
        return (
            f"clew.add_claim: source_file '{source_file}' has no owning "
            f"@stx.session run — was it written with stx.io.save() INSIDE an "
            f"@stx.session (not raw open()/json.dump())? {end}"
        )
    try:
        namesakes = recorded_namesakes(db, source_file)
    except Exception:  # noqa: BLE001 - a hint must never stop a registration
        namesakes = []
    where = (
        f" Recorded files of that name: {', '.join(namesakes)}." if namesakes else ""
    )
    return (
        f"clew.add_claim: source_file '{source_file}' does not exist. A session "
        f"saves relative paths beside its script, in <script>_out/.{where} {end}"
    )


# EOF
