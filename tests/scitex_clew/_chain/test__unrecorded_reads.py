#!/usr/bin/env python3
"""Which unrecorded reads are findings (:mod:`scitex_clew._chain._unrecorded_reads`).

Real runs in a real PostgreSQL store; the capture entries are written as the
capture writes them. No mocks.
"""

from __future__ import annotations

import pytest
from scitex_clew._chain import verify_chain
from scitex_clew._chain._unrecorded_reads import unrecorded_read_findings
from scitex_clew._claim import add_claim
from scitex_clew._claim._verify import verify_all_claims
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker

LARGE = {"compiled_code": {"state": "active", "too_large": ["/p/big.h5"]}}
LOST = {"compiled_code": {"state": "incomplete (the kernel dropped events)"}}


def _run(tmp_path, capture):
    """The output of a one-run lineage whose run recorded ``capture``."""
    script = tmp_path / "make.py"
    script.write_text("# make\n")
    out = tmp_path / "out.json"
    out.write_text('{"n": 3}')
    tracker = SessionTracker("S1", script_path=str(script))
    tracker.record_output(out)
    tracker.finalize()
    if capture is not None:
        get_db().merge_run_metadata("S1", {"capture": capture})
    return out


def _findings(tmp_path, capture):
    out = _run(tmp_path, capture)
    return unrecorded_read_findings(verify_chain(str(out)).runs, get_db())


def _verified(tmp_path, capture, strict):
    out = _run(tmp_path, capture)
    add_claim(
        file_path=str(tmp_path / "paper.tex"),
        claim_type="value",
        claim_id="n",
        claim_value="3",
        source_file=str(out),
        value={"n": 3, "template": "{n}"},
        source_keys={"n": "/n"},
    )
    return verify_all_claims(strict=strict)


def test_file_too_large_to_hash_is_a_finding(tmp_path):
    # Arrange
    capture = LARGE
    # Act
    found = _findings(tmp_path, capture)
    # Assert
    assert [(f["session_id"], f["path"]) for f in found] == [("S1", "/p/big.h5")]


def test_lost_events_are_a_finding_without_a_path(tmp_path):
    # Arrange
    capture = LOST
    # Act
    found = _findings(tmp_path, capture)
    # Assert
    assert [f["path"] for f in found] == [None]


def test_message_says_how_to_record_the_file(tmp_path):
    # Arrange
    capture = LARGE
    # Act
    message = _findings(tmp_path, capture)[0]["message"]
    # Assert
    assert "clew.record_input(path)" in message


@pytest.mark.parametrize(
    "capture",
    [
        None,
        {"audit": "active"},
        {"compiled_code": {"state": "active", "too_large": []}},
        {"compiled_code": {"state": "off"}},
    ],
    ids=["no-capture", "older-record", "nothing-missing", "switched-off"],
)
def test_nothing_to_report(tmp_path, capture):
    # Arrange
    expected = []
    # Act
    found = _findings(tmp_path, capture)
    # Assert
    assert found == expected


def test_verify_warns_about_an_unrecorded_read(tmp_path):
    # Arrange
    expected = codes.OK
    # Act
    result = _verified(tmp_path, LARGE, strict=False)
    # Assert
    assert (result.exit_code, "READ_UNRECORDED" in str(result.warnings)) == (
        expected,
        True,
    )


def test_strict_verify_fails_on_an_unrecorded_read(tmp_path):
    # Arrange
    expected = codes.READ_UNRECORDED
    # Act
    result = _verified(tmp_path, LARGE, strict=True)
    # Assert
    assert result.exit_code == expected


def test_claim_with_an_unrecorded_read_is_suspect(tmp_path):
    # Arrange
    expected = "suspect"
    # Act
    result = _verified(tmp_path, LARGE, strict=False)
    # Assert
    assert result.claims[0].status == expected


# EOF
