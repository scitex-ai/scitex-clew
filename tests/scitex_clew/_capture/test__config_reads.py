#!/usr/bin/env python3
"""Config files the program opens itself -- real runs, store and files, no mocks.

The defect: ``open("config/c.yaml")`` inside a run whose session reported
``c.yaml`` as unread through ``CONFIG``. The file left the pruned graph, and
the claim still verified (``--strict``, exit 0) after it changed.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
import warnings

import pytest
import scitex_clew as clew
from scitex_clew import _capture
from scitex_clew._capture._config_reads import opened_by_program
from scitex_clew._db import get_db
from scitex_clew._db._paths import project_root
from scitex_clew._observers._session import on_session_close, on_session_start
from scitex_clew._tracker import set_tracker


@pytest.fixture(autouse=True)
def _clean_state(tmp_path):
    saved = os.environ.pop(_capture.ENV_VAR, None)
    set_tracker(None)
    _capture._ACTIVE = None
    with project_root(tmp_path.resolve() / "proj"):
        yield
    set_tracker(None)
    _capture._ACTIVE = None
    if saved is not None:
        os.environ[_capture.ENV_VAR] = saved


@pytest.fixture
def project(tmp_path):
    root = tmp_path.resolve() / "proj"
    for d in ("config", "data", "scripts"):
        (root / d).mkdir(parents=True)
    (root / "config" / "c.yaml").write_text("C: 1\n")
    (root / "config" / "unused.yaml").write_text("U: 1\n")
    (root / "data" / "x.csv").write_text("x\n1\n2\n")
    (root / "scripts" / "run.py").write_text("# run\n")
    return root


def _as_module(name, call=open):
    """``read(path)`` in a frame of module ``name``, reading through ``call``."""
    space = {"__name__": name, "call": call}
    exec("def read(path):\n    return call(path)\n", space)
    return space["read"]


def _session_loader():
    """The call chain of a real session: session > scitex-dev > scitex-io > yaml."""
    read = _as_module("scitex_io._load_modules._yaml", _as_module("yaml"))
    read = _as_module("scitex_dev._core.decorators", read)
    return _as_module("scitex_session._lifecycle._config", read)


def _run(root, *opened):
    """A run whose session loads both config files; the program opens ``opened``."""
    sid = f"cfg_{uuid.uuid4().hex[:12]}"
    config = [str(root / "config" / n) for n in ("c.yaml", "unused.yaml")]
    load = _session_loader()
    prev = os.getcwd()
    os.chdir(root)
    try:
        on_session_start(
            sid,
            script_path=str(root / "scripts" / "run.py"),
            metadata={"project_root": str(root)},
        )
        for path in config:
            load(path)
        text = "".join(open(root / p).read() for p in ("data/x.csv", *opened))
        (root / "out.json").write_text(json.dumps({"n": len(text.splitlines())}))
        on_session_close()
    finally:
        os.chdir(prev)
    report = {"schema": 1, "unread_files": [os.path.realpath(p) for p in config]}
    get_db().merge_run_metadata(sid, {"config_access": report})
    return sid


def _claim(root):
    value = json.loads((root / "out.json").read_text())["n"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            str(root / "paper.tex"),
            "value",
            1,
            str(value),
            source_file=str(root / "out.json"),
            source_keys={".": "/n"},
        )


def test_change_to_a_config_file_the_program_opened_is_stale(project):
    # Arrange
    _run(project, "config/c.yaml")
    _claim(project)
    (project / "config" / "c.yaml").write_text("C: 1\nD: 2\n")
    # Act
    result = clew.verify_all_claims(strict=True)
    # Assert
    assert result.exit_name == "STALE_LINEAGE"


def test_change_to_an_unread_config_file_still_verifies(project):
    # Arrange
    _run(project, "config/c.yaml")
    _claim(project)
    (project / "config" / "unused.yaml").write_text("U: 2\n")
    # Act
    result = clew.verify_all_claims(strict=True)
    # Assert
    assert result.exit_name == "OK"


def test_only_the_programs_own_open_is_listed(project):
    # Arrange
    sid = _run(project, "config/c.yaml")
    meta = get_db().get_run(sid)["metadata"]
    meta = json.loads(meta) if isinstance(meta, str) else meta
    # Act
    listed = meta["capture"]["config_read_directly"]
    # Assert
    assert listed == [os.path.realpath(project / "config" / "c.yaml")]


@pytest.mark.parametrize(
    ("module", "expected"),
    [
        ("scitex_session._lifecycle._start", False),
        ("yaml", True),
        ("scitex_io._load", True),
        ("my_analysis", True),
        ("__main__", True),
    ],
)
def test_nearest_caller_that_is_not_a_reader_decides(module, expected):
    # Arrange: this test's own frame (program code) lies under ``frame_of``
    space = {"__name__": module, "sys": sys}
    exec("def frame_of():\n    return sys._getframe()\n", space)
    # Act
    verdict = opened_by_program(space["frame_of"]())
    # Assert
    assert verdict is expected


# EOF
