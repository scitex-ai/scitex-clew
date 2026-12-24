#!/usr/bin/env python3
"""A claim registered again with a value from another script.

The value is the same in both files, so every check passes; the notice is the
only sign that the value now comes from somewhere else. Real store and files.
"""

from __future__ import annotations

import json
import os
import warnings

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import main
from scitex_clew._tracker import SessionTracker


@pytest.fixture
def project(tmp_path):
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    (tmp_path / ".git").mkdir()
    (tmp_path / "paper.tex").write_text("group B\n")
    here = os.getcwd()
    os.chdir(tmp_path)
    yield tmp_path
    os.chdir(here)
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _run(project, script, code="# make\n", value="group B"):
    """One recorded run of ``script`` that writes ``value``; its output."""
    path = project / f"{script}.py"
    path.write_text(code)
    out = project / f"{script}.json"
    out.write_text(json.dumps({"best": value}))
    _run.count = getattr(_run, "count", 0) + 1
    tracker = SessionTracker(f"S{_run.count}-{script}", script_path=str(path))
    tracker.record_output(out)
    tracker.finalize()
    return out


def _register(source, **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return clew.add_claim(
            "paper.tex", "value", 1, "group B", source_file=str(source),
            source_keys={".": "/best"}, claim_id="best", **kw,
        )  # fmt: skip


def _from_a_copy(project):
    _register(_run(project, "a"))
    _register(_run(project, "a_copy", "# make, changed\n"))


def test_a_first_registration_has_no_notice(project):
    # Arrange
    out = _run(project, "a")
    # Act
    claim = _register(out)
    # Assert
    assert claim.source_change is None


def test_the_check_names_both_scripts(project):
    # Arrange
    _from_a_copy(project)
    # Act
    message = clew.verify_claim("best")["source_change"]["message"]
    # Assert
    assert (
        "of this claim came from a.py (" in message
        and "from a_copy.py (" in message
    )


def test_the_notice_keeps_the_hash_of_both_scripts(project):
    # Arrange
    _from_a_copy(project)
    # Act
    notice = clew.verify_claim("best")["source_change"]
    # Assert
    assert notice["before"]["script_hash"] != notice["now"]["script_hash"]


def test_the_notice_changes_no_outcome(project):
    # Arrange
    _from_a_copy(project)
    # Act
    result = clew.verify_all_claims()
    # Assert
    assert [c.outcome for c in result.claims] == ["OK"]


def test_an_edited_script_under_the_same_path_is_not_reported(project):
    # Arrange
    _register(_run(project, "a"))
    # Act
    claim = _register(_run(project, "a", "# make, edited\n"))
    # Assert
    assert claim.source_change is None


def test_the_notice_survives_the_next_build(project):
    # Arrange
    _from_a_copy(project)
    # Act
    claim = _register(project / "a_copy.json")
    # Assert
    assert claim.source_change["before"]["script_path"].endswith("/a.py")


def test_the_notice_ends_when_the_claim_returns_to_the_first_script(project):
    # Arrange
    _from_a_copy(project)
    # Act
    claim = _register(project / "a.json")
    # Assert
    assert claim.source_change is None


def test_the_author_confirms_the_new_source(project):
    # Arrange
    _from_a_copy(project)
    # Act
    done = clew.confirm_source("best")
    # Assert
    assert (done, "source_change" in clew.verify_claim("best")) == (True, False)


def test_a_confirmed_source_stays_confirmed_in_the_next_build(project):
    # Arrange
    _from_a_copy(project)
    clew.confirm_source("best")
    # Act
    claim = _register(project / "a_copy.json")
    # Assert
    assert claim.source_change is None


def test_confirming_keeps_the_callers_metadata(project):
    # Arrange
    _register(_run(project, "a"), metadata={"note": "x"})
    _register(_run(project, "a_copy"), metadata={"note": "x"})
    # Act
    clew.confirm_source("best")
    # Assert
    assert clew.list_claims()[0].metadata == {"note": "x"}


def test_there_is_nothing_to_confirm_without_a_notice(project):
    # Arrange
    _register(_run(project, "a"))
    # Act
    done = clew.confirm_source("best")
    # Assert
    assert done is False


def test_the_key_of_the_notice_is_reserved(project):
    # Arrange
    out = _run(project, "a")
    # Act
    metadata = {"clew:source_change": {}}
    # Assert
    with pytest.raises(ValueError, match="reserved"):
        _register(out, metadata=metadata)


def test_the_command_ends_the_notice(project):
    # Arrange
    _from_a_copy(project)
    # Act
    result = CliRunner().invoke(main, ["claim", "confirm-source", "best"])
    # Assert
    assert (result.exit_code, result.output.strip()) == (
        0,
        "[CONFIRMED] source of claim 'best'.",
    )
