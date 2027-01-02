#!/usr/bin/env python3
"""A finding that is only a warning never hides a check that fails.

One claim can have several findings. A tolerated one (a value nothing
checked, or a pattern the project set to ``warning``) used to end the
judgement of the claim, so the registered-source gate and the checks after it
never ran and ``clew verify`` passed. Real store, real files, real manifest;
the same verdict is asked through Python, the command line, the MCP tool and
the submission gate.
"""

from __future__ import annotations

import asyncio
import json
import os
import warnings

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker

_KEYS = ("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", "SCITEX_CLEW_SOURCES")


@pytest.fixture(autouse=True)
def _environment(tmp_path):
    saved = {key: os.environ.get(key) for key in _KEYS}
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _invoke(*args):
    return CliRunner().invoke(main, [str(a) for a in args])


def _claim(root, claim_id, out, value="1", **kwargs):
    paper = root / "paper.tex"
    paper.write_text("1\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            str(paper), "value", 1, value, source_file=out, claim_id=claim_id, **kwargs
        )


@pytest.fixture
def project(tmp_path):
    """Claim ``c1``: its value stands twice in the file, so it is not checked.

    The file was made by a recorded run from ``raw.csv``.
    """
    raw, script = tmp_path / "raw.csv", tmp_path / "make.py"
    out = tmp_path / "out.json"
    raw.write_text("raw\n")
    script.write_text("# make\n")
    out.write_text('{"n": 1, "m": 1}\n')
    tracker = SessionTracker("made", script_path=str(script))
    tracker.record_input(raw)
    tracker.record_output(out)
    tracker.finalize(status="success", exit_code=0)
    _claim(tmp_path, "c1", str(out))
    return tmp_path


def _register(root, *names):
    """Activate the source gate with the named files registered."""
    manifest = root / ".scitex" / "clew" / "signed" / "sources.json"
    for name in names:
        (root / name).exists() or (root / name).write_text(f"{name}\n")
    clew.register_source(
        [root / name for name in names], sources_path=manifest, root=root
    )
    os.environ["SCITEX_CLEW_SOURCES"] = str(manifest)


@pytest.fixture
def ungrounded(project):
    _register(project, "other.csv")
    return project


def _config(root, text):
    path = root / "clew.yaml"
    path.write_text(text)
    return str(path)


class TestUncheckedValueAndSourceGate:
    def test_without_a_gate_it_stays_a_warning(self, project):
        # Arrange
        expected = (codes.OK, "VALUE_UNCHECKED", "warning")
        # Act
        result = clew.verify_all_claims()
        # Assert
        claim = result.claims[0]
        assert (result.exit_code, claim.outcome, claim.severity) == expected

    def test_a_grounded_claim_still_passes(self, project):
        # Arrange
        _register(project, "raw.csv")
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert (result.exit_code, result.warnings) == (codes.OK, ["VALUE_UNCHECKED"])

    def test_an_ungrounded_claim_fails_in_python(self, ungrounded):
        # Arrange
        expected = (codes.UNSOURCED, "UNSOURCED", "unsourced")
        # Act
        result = clew.verify_all_claims()
        # Assert
        claim = result.claims[0]
        assert (result.exit_code, claim.outcome, claim.status) == expected

    def test_the_unchecked_value_is_still_reported(self, ungrounded):
        # Arrange
        expected = ["VALUE_UNCHECKED"]
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.warnings == expected

    def test_clew_verify_exits_17(self, ungrounded):
        # Arrange
        args = ["verify"]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNSOURCED

    @pytest.mark.parametrize("level", ["1", "2"])
    def test_verify_by_level_exits_17(self, ungrounded, level):
        # Arrange
        args = ["verify", "--level", level]
        # Act
        result = _invoke(*args)
        # Assert
        assert result.exit_code == codes.UNSOURCED

    def test_claim_verify_exits_10_and_names_it(self, ungrounded):
        # Arrange
        args = ["--json", "claim", "verify", "c1"]
        # Act
        result = _invoke(*args)
        # Assert
        outcome = json.loads(result.stdout)["outcome"]
        assert (result.exit_code, outcome) == (codes.UNVERIFIED, "UNSOURCED")

    def test_the_mcp_tool_names_it(self, ungrounded):
        # Arrange
        pytest.importorskip("fastmcp")
        from fastmcp import FastMCP
        from scitex_clew._mcp.tools.claims import register_tools

        server = FastMCP("t")
        register_tools(server)
        tool = asyncio.run(server.get_tool("clew_verify_claim"))
        # Act
        answer = json.loads(asyncio.run(tool.fn("c1")))
        # Assert
        assert (answer["outcome"], answer["passes"]) == ("UNSOURCED", False)

    def test_the_submission_gate_does_not_count_it(self, ungrounded):
        # Arrange
        submission = {"q1": "c1"}
        # Act
        result = clew.check_submission_completeness(submission, workdir=ungrounded)
        # Assert
        assert (result.ok, result.missing) == (False, {"q1": "c1"})

    def test_a_claim_that_rests_on_it_fails(self, ungrounded):
        # Arrange
        _claim(ungrounded, "c2", None, supports=["c1"])
        # Act
        result = clew.verify_all_claims()
        # Assert
        outcomes = {c.claim_id: c.outcome for c in result.claims}
        assert outcomes == {"c1": "UNSOURCED", "c2": "SUPPORT_FAILED"}


class TestMessage:
    def test_names_the_file_the_chain_starts_from(self, ungrounded):
        # Arrange
        args = ["verify"]
        # Act
        text = _invoke(*args).stdout
        # Assert
        assert f"clew register-source {ungrounded / 'raw.csv'}" in text

    def test_says_how_a_step_by_hand_gives_its_reason(self, ungrounded):
        # Arrange
        args = ["verify"]
        # Act
        text = _invoke(*args).stdout
        # Assert
        assert "clew declare-exception" in text and "--reason" in text

    def test_following_it_makes_the_claim_pass(self, ungrounded):
        # Arrange
        _register(ungrounded, "raw.csv")
        # Act
        result = _invoke("verify")
        # Assert
        assert result.exit_code == codes.OK


class TestOtherToleratedFindings:
    def test_fail_on_exception_fails_with_an_unchecked_value(self, project):
        # Arrange
        clew.declare_exception("made", "run on another machine")
        # Act
        result = _invoke("verify", "--fail-on-exception")
        # Assert
        assert result.exit_code == codes.EXCEPTION

    def test_an_unchecked_value_is_found_behind_a_tolerated_file(self, project):
        # Arrange: without --strict, which lets no setting tolerate a stale file
        (project / "make.py").write_text("# changed\n")
        severity = "{stale_lineage: warning, value_unchecked: error}"
        config = _config(project, f"verify:\n  severity: {severity}\n")
        # Act
        result = clew.verify_all_claims(config=config)
        # Assert
        assert result.exit_code == codes.VALUE_UNCHECKED

    def test_required_supports_are_asked_behind_a_tolerated_finding(self, project):
        # Arrange
        (project / "make.py").write_text("# changed\n")
        config = _config(project, "verify:\n  severity: {stale_lineage: warning}\n")
        # Act
        result = clew.verify_all_claims(config=config, require_support=["value"])
        # Assert
        assert result.exit_code == codes.UNSUPPORTED

    def test_a_tolerated_support_does_not_hide_the_claims_own_failure(self, project):
        # Arrange
        plain = project / "plain.json"
        plain.write_text('{"n": 1, "m": 1}\n')  # twice: not checked
        _claim(project, "c2", str(plain), supports=["nobody"])
        severity = "{support_missing: warning, value_unchecked: error}"
        config = _config(project, f"verify:\n  severity: {severity}\n")
        # Act
        result = clew.verify_all_claims(config=config)
        # Assert
        assert {c.claim_id: c.outcome for c in result.claims}["c2"] == "VALUE_UNCHECKED"

    def test_claim_verify_asks_for_the_supports_the_project_requires(self, project):
        # Arrange
        config = project / ".scitex" / "clew" / "config.yaml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text("verify:\n  require_support: [value]\n")
        plain = project / "plain.json"
        plain.write_text('{"n": 1}\n')
        _claim(project, "own", str(plain), project_root=project)
        args = ["claim", "verify", "own", "--project-root", project]
        # Act
        result = _invoke("--json", *args)
        # Assert
        assert json.loads(result.stdout)["outcome"] == "UNSUPPORTED"


@pytest.mark.parametrize(
    "capture, expected",
    [
        ({"child_processes": [{"program": "tail"}]}, codes.CHILD_PROCESS_UNRECORDED),
        ({"compiled_code": {"too_large": ["/data/big.bin"]}}, codes.READ_UNRECORDED),
    ],
    ids=["child-process", "unrecorded-read"],
)
def test_a_withheld_input_does_not_hide_other_unrecorded_files(
    tmp_path, capture, expected
):
    # Arrange — on this machine the withheld file is absent, so the run reads
    # "exception", which strict verification tolerates.
    raw, script = tmp_path / "private.csv", tmp_path / "make.py"
    out = tmp_path / "out.json"
    raw.write_text("private\n")
    script.write_text("# make\n")
    out.write_text('{"n": 1}\n')
    tracker = SessionTracker("made", script_path=str(script))
    tracker.record_input(raw)
    tracker.record_output(out)
    tracker.finalize(status="success", exit_code=0)
    get_db().merge_run_metadata("made", {"capture": capture})
    clew.declare_withheld(raw, "private patients' data")
    raw.unlink()
    _claim(tmp_path, "c1", str(out))
    severities = {"env_not_reproducible": "warning"}
    # Act
    result = clew.verify_all_claims(strict=True, severity_overrides=severities)
    # Assert
    assert result.exit_code == expected


# EOF
