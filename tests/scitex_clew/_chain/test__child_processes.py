#!/usr/bin/env python3
"""Which recorded child processes are findings (:mod:`scitex_clew._chain._child_processes`).

Real runs in a real PostgreSQL store; the capture entries are written as the
capture writes them. How real child processes produce those entries is tested
in ``tests/scitex_clew/_capture/test__children.py``. No mocks.
"""

from __future__ import annotations

import pytest
from scitex_clew._chain import verify_chain
from scitex_clew._chain._child_processes import child_process_findings
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker

TAIL = {"program": "tail", "argv": ["tail", "b.csv"], "count": 2}


def _findings(tmp_path, capture):
    """Findings of a one-run lineage whose run recorded ``capture``."""
    script = tmp_path / "make.py"
    script.write_text("# make\n")
    out = tmp_path / "out.json"
    out.write_text("{}")
    tracker = SessionTracker("S1", script_path=str(script))
    tracker.record_output(out)
    tracker.finalize()
    if capture is not None:
        get_db().merge_run_metadata("S1", {"capture": capture})
    return child_process_findings(verify_chain(str(out)).runs, get_db())


def test_recorded_program_is_a_finding(tmp_path):
    # Arrange
    capture = {"child_processes": [TAIL]}
    # Act
    found = _findings(tmp_path, capture)
    # Assert
    assert [(f["session_id"], f["program"], f["count"]) for f in found] == [
        ("S1", "tail", 2)
    ]


def test_message_names_the_run_the_program_and_the_command(tmp_path):
    # Arrange
    capture = {"child_processes": [TAIL]}
    # Act
    message = _findings(tmp_path, capture)[0]["message"]
    # Assert
    assert message.startswith("run S1 started 'tail' 2 time(s) (e.g. `tail b.csv`)")


@pytest.mark.parametrize(
    "capture",
    [
        None,
        {"audit": "active"},
        {"child_processes": []},
        {"child_processes": [{**TAIL, "ignored": "config"}]},
        {"child_processes": [{**TAIL, "declared_inputs": ["/p/b.csv"]}]},
    ],
    ids=["no-capture", "older-record", "none-started", "ignored", "declared"],
)
def test_nothing_to_report(tmp_path, capture):
    # Arrange
    expected = []
    # Act
    found = _findings(tmp_path, capture)
    # Assert
    assert found == expected


# EOF
