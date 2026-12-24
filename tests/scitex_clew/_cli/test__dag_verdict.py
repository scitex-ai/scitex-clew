#!/usr/bin/env python3
"""Exit codes of ``chain``, ``dag``, ``rerun-dag`` and ``rerun-claims``.

A check that passed is 0, one that failed is 10, one that looked at nothing is
never 0 and says so. Real runs in the per-test store, real files, real scripts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import warnings

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker

SCRIPT = textwrap.dedent(
    """
    import os, sys, time
    from pathlib import Path
    import scitex_clew as clew

    here = Path(__file__)
    out = here.parent / f"{here.stem}_out" / "result.txt"
    with clew.session(
        script_path=str(here), metadata={"argv": sys.argv, "cwd": os.getcwd()}
    ) as run:
        out.parent.mkdir(exist_ok=True)
        out.write_text("1")
        run.record_output(out)
    """
)


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _invoke(*args):
    return CliRunner().invoke(main, [str(a) for a in args])


def _json(*args):
    """The JSON a command prints; fails when stdout is not one whole document."""
    return json.loads(_invoke(*args, "--json").stdout)


def _claim(tmp_path, source, value="1", **kwargs):
    paper = tmp_path / "paper.tex"
    paper.write_text("1\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return clew.add_claim(
            str(paper), "value", 1, value, source_file=str(source), **kwargs
        )


@pytest.fixture
def recorded(tmp_path):
    """The output of one recorded run."""
    script = tmp_path / "make.py"
    script.write_text("# make\n")
    out = tmp_path / "out.csv"
    out.write_text("1\n")
    tracker = SessionTracker("made", script_path=str(script))
    tracker.record_output(out)
    tracker.finalize(status="success", exit_code=0)
    return out


@pytest.fixture
def unrecorded(tmp_path):
    """A file no recorded run wrote."""
    path = tmp_path / "by_hand.csv"
    path.write_text("1\n")
    return path


@pytest.fixture
def real_run(tmp_path):
    """``(script, output)`` of a script that really ran and was recorded."""
    script = tmp_path / "analysis.py"
    script.write_text(SCRIPT)
    subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=dict(os.environ, SCITEX_CLEW_PROJECT=get_db()._runs.project),
        check=True,
        capture_output=True,
        timeout=120,
    )
    return script, tmp_path / "analysis_out" / "result.txt"


FLAGS = pytest.mark.parametrize("flags", [[], ["--strict"], ["--json"]])


class TestDagTarget:
    @FLAGS
    def test_intact_target_exits_0(self, recorded, flags):
        # Arrange
        args = ["dag", "--target", recorded, *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.OK

    @FLAGS
    def test_changed_target_exits_10(self, recorded, flags):
        # Arrange
        recorded.write_text("changed\n")
        # Act
        result = _invoke("dag", "--target", recorded, *flags)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @FLAGS
    def test_target_without_a_run_exits_10(self, unrecorded, flags):
        # Arrange
        args = ["dag", "--target", unrecorded, *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @FLAGS
    def test_one_target_without_a_run_among_intact_ones_exits_10(
        self, recorded, unrecorded, flags
    ):
        # Arrange
        args = ["dag", "--target", recorded, "--target", unrecorded, *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @pytest.mark.parametrize("flags", [[], ["--strict"]])
    def test_json_names_the_target_without_a_run(self, recorded, unrecorded, flags):
        # Arrange
        args = ["dag", "--target", recorded, "--target", unrecorded, *flags]
        # Act
        payload = _json(*args)
        # Assert
        assert str(unrecorded) in payload["message"]

    def test_message_is_empty_when_the_check_passed(self, recorded):
        # Arrange
        args = ["dag", "--target", recorded]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"] is None


class TestDagClaims:
    @FLAGS
    def test_no_claims_exits_20(self, recorded, flags):
        # Arrange
        args = ["dag", "--claims", *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.NO_CLAIMS

    @FLAGS
    def test_claims_without_any_run_exit_10(self, tmp_path, unrecorded, flags):
        # Arrange
        _claim(tmp_path, unrecorded)
        # Act
        result = _invoke("dag", "--claims", *flags)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @FLAGS
    def test_intact_claims_exit_0(self, tmp_path, recorded, flags):
        # Arrange
        _claim(tmp_path, recorded)
        # Act
        result = _invoke("dag", "--claims", *flags)
        # Assert
        assert result.exit_code == codes.OK

    @FLAGS
    def test_claim_on_a_changed_file_exits_10(self, tmp_path, recorded, flags):
        # Arrange
        _claim(tmp_path, recorded)
        recorded.write_text("changed\n")
        # Act
        result = _invoke("dag", "--claims", *flags)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @pytest.mark.parametrize("flags", [[], ["--strict"]])
    def test_json_says_nothing_was_checked(self, flags):
        # Arrange
        args = ["dag", "--claims", *flags]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"].startswith("nothing was checked")

    def test_every_claim_is_checked_not_the_first_hundred(self, tmp_path):
        # Arrange
        for i in range(101):
            source = tmp_path / f"s{i}.csv"
            source.write_text(f"{i}\n")
            _claim(tmp_path, source, claim_id=f"c{i}")
        # Act
        payload = _json("dag", "--claims")
        # Assert
        assert len(payload["target_files"]) == 101


class TestDagProject:
    def test_json_says_nothing_was_checked(self):
        # Arrange
        args = ["dag"]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"].startswith("nothing was checked")


class TestChain:
    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_intact_file_exits_0(self, recorded, flags):
        # Arrange
        args = ["chain", recorded, *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.OK

    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_changed_file_exits_10(self, recorded, flags):
        # Arrange
        recorded.write_text("changed\n")
        # Act
        result = _invoke("chain", recorded, *flags)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_file_without_a_run_exits_10(self, unrecorded, flags):
        # Arrange
        args = ["chain", unrecorded, *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_json_says_nothing_was_checked(self, unrecorded):
        # Arrange
        args = ["chain", unrecorded]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"].startswith("nothing was checked")

    def test_text_says_what_to_do(self, unrecorded):
        # Arrange
        args = ["chain", unrecorded]
        # Act
        result = _invoke(*args)
        # Assert
        assert "@stx.session" in result.output


class TestRerunDag:
    def test_reproduced_exits_0(self, real_run):
        # Arrange
        args = ["rerun-dag"]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.OK

    def test_other_output_exits_10(self, real_run):
        # Arrange
        script, _out = real_run
        script.write_text(SCRIPT.replace('write_text("1")', 'write_text("2")'))
        # Act
        result = _invoke("rerun-dag")
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_target_without_a_run_exits_10(self, unrecorded, flags):
        # Arrange
        args = ["rerun-dag", "--target", unrecorded, *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_json_says_nothing_was_run(self):
        # Arrange
        args = ["rerun-dag"]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"].startswith("nothing was run")

    def test_only_hand_declared_steps_exit_10(self, real_run):
        # Arrange
        script, _out = real_run
        sid = get_db().list_runs(limit=5)[0]["session_id"]
        clew.declare_exception(sid, reason="needs a GPU")
        # Act
        result = _invoke("rerun-dag")
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_run_that_took_too_long_says_so(self, real_run):
        # Arrange
        script, _out = real_run
        script.write_text(SCRIPT.replace("out.parent", "time.sleep(60); out.parent"))
        # Act
        payload = _json("rerun-dag", "--timeout", "3")
        # Assert
        assert "--timeout" in payload["runs"][0]["reason"]

    def test_script_that_is_gone_is_named(self, real_run):
        # Arrange
        script, _out = real_run
        script.unlink()
        # Act
        result = _invoke("rerun-dag")
        # Assert
        assert f"script is gone: {script}" in result.output


class TestRerunClaims:
    @pytest.mark.parametrize("flags", [[], ["--json"], ["--type", "figure"]])
    def test_no_claims_exits_20(self, recorded, flags):
        # Arrange
        args = ["rerun-claims", *flags]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.NO_CLAIMS

    def test_no_claims_does_not_run_the_whole_project(self, recorded):
        # Arrange
        args = ["rerun-claims"]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["num_runs"] == 0

    def test_claim_without_a_run_exits_10(self, tmp_path, unrecorded):
        # Arrange
        _claim(tmp_path, unrecorded)
        # Act
        result = _invoke("rerun-claims")
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_reproduced_exits_0(self, tmp_path, real_run):
        # Arrange
        _script, out = real_run
        _claim(tmp_path, out)
        # Act
        result = _invoke("rerun-claims")
        # Assert
        assert result.exit_code == codes.OK

    def test_other_output_exits_10(self, tmp_path, real_run):
        # Arrange
        script, out = real_run
        _claim(tmp_path, out)
        script.write_text(SCRIPT.replace('write_text("1")', 'write_text("2")'))
        # Act
        result = _invoke("rerun-claims")
        # Assert
        assert result.exit_code == codes.UNVERIFIED


# EOF
