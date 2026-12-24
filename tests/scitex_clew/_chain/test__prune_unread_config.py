#!/usr/bin/env python3
"""Unread config files leave the pruned graph -- real store, real files, no mocks.

A run loads ``config/PARAMS.yaml`` and ``config/UNUSED.yaml`` (as a session's
config loader does) plus ``data.csv``, and writes ``out.json``. Its session
reports ``config_access.unread_files = [UNUSED.yaml]`` in the close metadata.
Level 1 then leaves ``UNUSED.yaml`` out; ``keep_unread_config=True`` and
level 0 keep it; a run without the report keeps every input, and so does a run
whose capture did not watch for config files opened by the program itself.
"""

from __future__ import annotations

import json
import os

import pytest
from scitex_clew._chain._prune import build_pruned_graph
from scitex_clew._chain._prune_walk import unread_config_inputs
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _project(tmp_path, sid, report):
    (tmp_path / "config").mkdir()
    files = {
        "params": tmp_path / "config" / "PARAMS.yaml",
        "unused": tmp_path / "config" / "UNUSED.yaml",
        "data": tmp_path / "data.csv",
        "out": tmp_path / "out.json",
    }
    files["params"].write_text("THRESHOLD: 0.5\n")
    files["unused"].write_text("COLOUR: red\n")
    files["data"].write_text("x\n1\n")
    script = tmp_path / "run.py"
    script.write_text("# run\n")
    tracker = SessionTracker(sid, script_path=str(script))
    for key in ("params", "unused", "data"):
        tracker.record_input(files[key])
    files["out"].write_text(json.dumps({"n": 1}))
    tracker.record_output(files["out"])
    tracker.finalize()
    if report is not None:
        get_db().merge_run_metadata(sid, {"config_access": report})
    return files


def _report(*unread):
    return {"schema": 1, "unread_files": [os.path.realpath(p) for p in unread]}


def _names(paths):
    return sorted(os.path.basename(p) for p in paths)


@pytest.fixture
def reported(tmp_path):
    files = _project(tmp_path, "cfg-run", report=None)
    get_db().merge_run_metadata(
        "cfg-run",
        {
            "config_access": _report(files["unused"]),
            "capture": {"config_read_directly": []},
        },
    )
    return files


def test_level1_leaves_out_the_unread_config_file(reported):
    # Arrange
    target = str(reported["out"])
    # Act
    graph = build_pruned_graph([target], level=1)
    # Assert
    assert (_names(graph.files), _names(graph.unread_config["cfg-run"])) == (
        ["PARAMS.yaml", "data.csv", "out.json"],
        ["UNUSED.yaml"],
    )


def test_keep_unread_config_gives_the_conservative_graph(reported):
    # Arrange
    target = str(reported["out"])
    # Act
    graph = build_pruned_graph([target], level=1, keep_unread_config=True)
    # Assert
    assert (_names(graph.files), graph.unread_config) == (
        ["PARAMS.yaml", "UNUSED.yaml", "data.csv", "out.json"],
        {},
    )


def test_level0_keeps_every_input(reported):
    # Arrange
    target = str(reported["out"])
    # Act
    graph = build_pruned_graph([target], level=0)
    # Assert
    assert "UNUSED.yaml" in _names(graph.files)


def test_unread_config_is_in_the_json_form(reported):
    # Arrange
    graph = build_pruned_graph([str(reported["out"])], level=1)
    # Act
    doc = graph.to_dict()
    # Assert
    assert (doc["counts"]["files"], list(doc["unread_config"])) == (3, ["cfg-run"])


def test_run_without_a_report_keeps_every_input(tmp_path):
    # Arrange
    files = _project(tmp_path, "old-run", report=None)
    # Act
    graph = build_pruned_graph([str(files["out"])], level=1)
    # Assert
    assert _names(graph.files) == [
        "PARAMS.yaml",
        "UNUSED.yaml",
        "data.csv",
        "out.json",
    ]


@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {"config_access": "garbage"},
        {"config_access": {"unread_files": "not-a-list"}},
        {"config_access": {"unread_files": ["/elsewhere/X.yaml"]}},
    ],
    ids=["absent", "not-a-dict", "not-a-list", "not-an-input"],
)
def test_only_listed_recorded_inputs_are_unread(metadata):
    # Arrange
    run = {"metadata": json.dumps(metadata)}
    # Act
    unread = unread_config_inputs(run, ["/p/config/A.yaml", "/p/data.csv"])
    # Assert
    assert unread == set()


@pytest.mark.parametrize(
    ("capture", "unread"),
    [
        ({"config_read_directly": []}, {"/p/config/A.yaml"}),
        ({"config_read_directly": ["/p/config/B.yaml"]}, {"/p/config/A.yaml"}),
        ({"config_read_directly": ["/p/config/A.yaml"]}, set()),
        ({"audit": "disabled"}, set()),
        (None, set()),
    ],
    ids=["none-opened", "other-opened", "opened", "not-watched", "no-capture"],
)
def test_file_the_program_may_have_opened_is_not_unread(capture, unread):
    # Arrange
    metadata = {"config_access": _report("/p/config/A.yaml"), "capture": capture}
    # Act
    found = unread_config_inputs({"metadata": metadata}, ["/p/config/A.yaml"])
    # Assert
    assert found == unread


# EOF
