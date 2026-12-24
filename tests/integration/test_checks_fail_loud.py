#!/usr/bin/env python3
"""Every command that checks something: 0 only when the check passed.

Covers ``claim verify``, ``check-stamp``, ``git verify``, ``bundle verify``,
``bundle rerun``, ``gate-completeness`` and ``mcp doctor``; what a whole-project
``rerun-dag`` / ``dag`` does with runs of an older script; the three queries
that stay at 0; and the table of exit codes in the skill pages. Real store,
real files, real child processes.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import warnings
from pathlib import Path

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker

from tests.scitex_clew._git._repo import make_repo, record_run

PAGES = Path(clew.__file__).parent / "_skills" / "scitex-clew"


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
    return json.loads(_invoke("--json", *args).stdout)


def _record(sid, script, out):
    tracker = SessionTracker(sid, script_path=str(script))
    tracker.record_output(out)
    tracker.finalize(status="success", exit_code=0)


# ---------------------------------------------------------------------------
# claim verify
# ---------------------------------------------------------------------------


@pytest.fixture
def claimed(tmp_path):
    """The recorded source of claim ``c1``."""
    script, out = tmp_path / "make.py", tmp_path / "out.json"
    script.write_text("# make\n")
    out.write_text('{"n": 1}\n')
    _record("made", script, out)
    paper = tmp_path / "paper.tex"
    paper.write_text("1\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(str(paper), "value", 1, "1", source_file=str(out), claim_id="c1")
    return out


class TestClaimVerify:
    def test_intact_claim_exits_0(self, claimed):
        # Arrange
        args = ["claim", "verify", "c1"]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.OK

    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_changed_source_exits_10(self, claimed, flags):
        # Arrange
        claimed.write_text('{"n": 2}\n')
        # Act
        result = _invoke(*flags, "claim", "verify", "c1")
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_missing_source_exits_10(self, claimed):
        # Arrange
        claimed.unlink()
        # Act
        result = _invoke("claim", "verify", "c1")
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_json_names_the_outcome(self, claimed):
        # Arrange
        claimed.write_text('{"n": 2}\n')
        # Act
        payload = _json("claim", "verify", "c1")
        # Assert
        assert payload["outcome"] == "HASH_MISMATCH"

    def test_claim_without_registered_source_fails_as_in_verify(
        self, tmp_path, claimed
    ):
        # Arrange
        raw = tmp_path / "raw.csv"
        raw.write_text("raw\n")
        manifest = tmp_path / ".scitex" / "clew" / "signed" / "sources.json"
        clew.register_source([raw], sources_path=manifest, root=tmp_path)
        prev = os.environ.get("SCITEX_CLEW_SOURCES")
        os.environ["SCITEX_CLEW_SOURCES"] = str(manifest)
        # Act
        try:
            result = _invoke("claim", "verify", "c1")
        finally:
            if prev is None:
                os.environ.pop("SCITEX_CLEW_SOURCES")
            else:
                os.environ["SCITEX_CLEW_SOURCES"] = prev
        # Assert
        assert result.exit_code == codes.UNVERIFIED


# ---------------------------------------------------------------------------
# check-stamp
# ---------------------------------------------------------------------------


class TestCheckStamp:
    def test_unchanged_runs_exit_0(self, tmp_path, claimed):
        # Arrange
        clew.stamp(output_dir=str(tmp_path / "stamps"))
        # Act
        result = _invoke("check-stamp")
        # Assert
        assert result.exit_code == codes.OK

    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_run_recorded_anew_exits_10(self, tmp_path, claimed, flags):
        # Arrange: the stamped run is recorded once more with other bytes
        clew.stamp(output_dir=str(tmp_path / "stamps"))
        claimed.write_text('{"n": 2}\n')
        _record("made", tmp_path / "make.py", claimed)
        # Act
        result = _invoke(*flags, "check-stamp")
        # Assert
        assert result.exit_code == codes.UNVERIFIED


# ---------------------------------------------------------------------------
# git verify
# ---------------------------------------------------------------------------


class TestGitVerify:
    def test_recorded_run_exits_0(self, tmp_path):
        # Arrange
        root = make_repo(tmp_path)
        record_run(root)
        # Act
        with clew.project_root(root):
            result = _invoke("git", "verify", "s1")
        # Assert
        assert result.exit_code == codes.OK

    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_without_runs_exits_10(self, flags):
        # Arrange
        args = [*flags, "git", "verify"]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_run_without_a_git_record_exits_10(self, claimed):
        # Arrange
        args = ["git", "verify", "made"]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_json_says_nothing_was_checked(self):
        # Arrange
        args = ["git", "verify"]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"].startswith("nothing was checked")


# ---------------------------------------------------------------------------
# bundle verify / rerun on a bundle that holds no run
# ---------------------------------------------------------------------------


@pytest.fixture
def empty_bundle(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    path = root / "bundle.json"
    path.write_text(
        json.dumps(
            {
                "schema": "scitex-clew.evidence-bundle",
                "schema_version": "1.0.0",
                "exported_at": "2026-12-25T00:00:00+00:00",
                "clew_version": "test",
                "project": {"project_id": "clew-test", "root_name": "proj"},
                "runs": [],
                "edges": [],
                "claims": [],
            }
        )
    )
    return path


class TestEmptyBundle:
    @pytest.mark.parametrize("command", [["verify"], ["rerun", "--yes"]])
    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_bundle_without_runs_exits_10(self, empty_bundle, command, flags):
        # Arrange
        args = ["bundle", *command, empty_bundle, "--project-root", empty_bundle.parent]
        # Act
        result = _invoke(*args, *flags)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_rerun_never_says_reproduced(self, empty_bundle):
        # Arrange
        args = ["bundle", "rerun", empty_bundle, "--project-root", empty_bundle.parent]
        # Act
        result = _invoke(*args, "--yes")
        # Assert
        assert "[NOTHING WAS RUN]" in result.output

    def test_verify_does_not_say_ok(self, empty_bundle):
        # Arrange
        args = ["bundle", "verify", empty_bundle, "--project-root", empty_bundle.parent]
        # Act
        result = _invoke(*args)
        # Assert
        assert "[OK]" not in result.output

    @pytest.mark.parametrize("command", [["verify"], ["rerun", "--yes"]])
    def test_json_says_nothing(self, empty_bundle, command):
        # Arrange
        args = ["bundle", *command, empty_bundle, "--project-root", empty_bundle.parent]
        # Act
        payload = json.loads(_invoke(*args, "--json").stdout)
        # Assert
        assert payload["message"].startswith("nothing was")

    def test_report_file_holds_the_same_exit_code(self, tmp_path, empty_bundle):
        # Arrange
        out = tmp_path / "report.json"
        args = ["bundle", "rerun", empty_bundle, "--project-root", empty_bundle.parent]
        # Act
        _invoke(*args, "--yes", "--out", out)
        # Assert
        assert json.loads(out.read_text())["exit_code"] == codes.UNVERIFIED


# ---------------------------------------------------------------------------
# gate-completeness
# ---------------------------------------------------------------------------


class TestGateCompleteness:
    @pytest.mark.parametrize("flags", [[], ["--json"]])
    def test_empty_submission_without_claims_exits_10(self, tmp_path, flags):
        # Arrange
        submission = tmp_path / "answers.json"
        submission.write_text("{}")
        args = ["gate-completeness", "--submission", submission, "--workdir", tmp_path]
        # Act
        result = _invoke(*args, *flags)
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_json_says_nothing_was_checked(self, tmp_path):
        # Arrange
        submission = tmp_path / "answers.json"
        submission.write_text("{}")
        args = ["gate-completeness", "--submission", submission, "--workdir", tmp_path]
        # Act
        payload = _json(*args)
        # Assert
        assert payload["message"].startswith("nothing was checked")


# ---------------------------------------------------------------------------
# mcp doctor
# ---------------------------------------------------------------------------


def _doctor(tmp_path, fastmcp_source):
    """Run the doctor with a ``fastmcp`` of ours first on the path."""
    first = tmp_path / "first"
    first.mkdir()
    (first / "fastmcp.py").write_text(fastmcp_source)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(first), env.get("PYTHONPATH", "")])
    return subprocess.run(
        [sys.executable, "-m", "scitex_clew", "mcp", "doctor"],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )


class TestMcpDoctor:
    def test_missing_dependency_exits_10(self, tmp_path):
        # Arrange
        source = "raise ImportError('not installed here')\n"
        # Act
        run = _doctor(tmp_path, source)
        # Assert
        assert run.returncode == codes.UNVERIFIED

    def test_server_that_does_not_load_exits_10(self, tmp_path):
        # Arrange: a fastmcp without the class the server needs
        source = "__version__ = '0.0'\n"
        # Act
        run = _doctor(tmp_path, source)
        # Assert
        assert run.returncode == codes.UNVERIFIED


# ---------------------------------------------------------------------------
# A repaired script: runs of its older version
# ---------------------------------------------------------------------------

SCRIPT = """
import os, sys
from pathlib import Path
import scitex_clew as clew

here = Path(__file__)
arg = sys.argv[1] if len(sys.argv) > 1 else "x"
out = {place}
with clew.session(
    script_path=str(here), metadata={{"argv": sys.argv, "cwd": os.getcwd()}}
) as run:
    out.parent.mkdir(exist_ok=True)
    out.write_text(arg)
    run.record_output(out)
if arg == "fail":
    raise SystemExit(3)
"""
OUTSIDE = SCRIPT.format(place='here.parent / "old_place.txt"')
INSIDE = SCRIPT.format(place='here.parent / f"{here.stem}_out" / f"{arg}.txt"')


def _run_script(script, *args):
    subprocess.run(
        [sys.executable, str(script), *args],
        cwd=script.parent,
        env=dict(os.environ, SCITEX_CLEW_PROJECT=get_db()._runs.project),
        check=True,
        capture_output=True,
        timeout=120,
    )


@pytest.fixture
def repaired(tmp_path):
    """A script that saved outside its folder, repaired and run once more."""
    script = tmp_path / "analysis.py"
    script.write_text(OUTSIDE)
    _run_script(script)
    script.write_text(INSIDE)
    _run_script(script)
    return script


class TestSupersededRuns:
    def test_repaired_script_is_clean_again(self, repaired):
        # Arrange
        args = ["rerun-dag"]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.OK

    def test_older_run_is_named(self, repaired):
        # Arrange
        newer, older = (r["session_id"] for r in get_db().list_runs(limit=5))
        # Act
        payload = json.loads(_invoke("rerun-dag", "--json").stdout)
        # Assert
        assert payload["superseded"] == {older: newer}

    def test_text_names_the_older_run(self, repaired):
        # Arrange
        older = get_db().list_runs(limit=5)[1]["session_id"]
        # Act
        result = _invoke("rerun-dag")
        # Assert
        assert f"superseded: {older}" in result.output

    def test_run_with_other_arguments_still_counts(self, tmp_path):
        # Arrange
        script = tmp_path / "analysis.py"
        script.write_text(INSIDE)
        _run_script(script, "a")
        script.write_text(INSIDE + "# edited\n")
        _run_script(script, "b")
        # Act
        payload = json.loads(_invoke("rerun-dag", "--json").stdout)
        # Assert
        assert payload["num_runs"] == 2

    def test_runs_of_one_unchanged_script_all_count(self, tmp_path):
        # Arrange: e.g. the tasks of an array job, told apart by the environment
        script = tmp_path / "analysis.py"
        script.write_text(OUTSIDE)
        _run_script(script)
        (tmp_path / "old_place.txt").rename(tmp_path / "kept.txt")
        _run_script(script)
        # Act
        payload = json.loads(_invoke("rerun-dag", "--json").stdout)
        # Assert
        assert payload["superseded"] == {}

    def test_dag_is_clean_once_the_old_file_is_removed(self, tmp_path, repaired):
        # Arrange
        (tmp_path / "old_place.txt").unlink()
        # Act
        result = _invoke("dag")
        # Assert
        assert result.exit_code == codes.OK

    def test_dag_still_checks_the_old_file_while_it_is_there(self, tmp_path, repaired):
        # Arrange
        (tmp_path / "old_place.txt").write_text("changed")
        # Act
        result = _invoke("dag")
        # Assert
        assert result.exit_code == codes.UNVERIFIED

    def test_missing_output_of_the_newest_run_still_fails(self, tmp_path, repaired):
        # Arrange
        (tmp_path / "analysis_out" / "x.txt").unlink()
        # Act
        result = _invoke("dag")
        # Assert
        assert result.exit_code == codes.UNVERIFIED


# ---------------------------------------------------------------------------
# Queries stay at 0 and say so
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["grounding", "list-sources", "prune"])
def test_query_says_that_it_is_no_check(command):
    # Arrange
    args = [command, "--help"]
    # Act
    result = _invoke(*args)
    # Assert
    assert "This is a query and exits 0 whatever it finds" in result.output


# ---------------------------------------------------------------------------
# The table of exit codes
# ---------------------------------------------------------------------------


def test_table_of_exit_codes_matches_the_code():
    # Arrange
    page = (PAGES / "34_exit-codes.md").read_text()
    # Act
    rows = re.findall(r"^\| `(\d+)` \| `([A-Z_]+)` \|", page, flags=re.M)
    # Assert
    assert {int(n): name for n, name in rows} == codes.NAMES


# EOF
