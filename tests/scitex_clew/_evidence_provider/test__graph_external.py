"""Files from outside the project in a claim's graph (#277).

A REAL run reads two files that share a name but lie in two directories
outside the project; one of them is altered afterwards. Readers must get no
path of the build host, still tell the two apart, and see the failure on the
altered one only. No mocks (see ``conftest.py``).
"""

from __future__ import annotations

import hashlib
import json
import sys

import pytest
from scitex_clew._evidence_provider import EvidenceEntry

from ._clew_project import _REGISTER, _spec, child_env, run_checked

SCRIPT = """
import scitex_io as sio
from scitex_session import session


@session(verbose=False)
def main(a="", b="", dst=""):
    sio.save({"total": sio.load(a)["n"] + sio.load(b)["n"]}, dst)
    return 0


if __name__ == "__main__":
    main()
"""


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def external(clew_project, journal_dir):
    """``(outside directory, graph, {"a"/"b": recorded hash})``."""
    root, outside = clew_project, clew_project.parent / "outside"
    files = {}
    for name, n in (("a", 1), ("b", 2)):
        files[name] = outside / name / "summary.json"
        files[name].parent.mkdir(parents=True)
        files[name].write_text(json.dumps({"n": n}))
    recorded = {name: _sha(path) for name, path in files.items()}
    (root / "scripts" / "total.py").write_text(SCRIPT)
    result = root / "results" / "total.json"
    env = child_env(journal_dir)
    argv = ["--a", str(files["a"]), "--b", str(files["b"]), "--dst", str(result)]
    run_checked([sys.executable, "scripts/total.py", *argv], root, env)
    spec = _spec(9, "total", "3 in total", result, 3, "/total")
    run_checked([sys.executable, "-c", _REGISTER, str(root), json.dumps([spec])], root, env)
    files["b"].write_text(json.dumps({"n": 5}))
    return outside, EvidenceEntry.adapter.evidence_graph(str(root), "total", {}), recorded


def test_graph_shows_no_directory_outside_the_project(external):
    # Arrange
    outside, graph, _ = external
    # Act
    text = json.dumps(graph)
    # Assert
    assert str(outside) not in text


def test_same_named_external_files_are_told_apart_by_hash(external):
    # Arrange
    _, graph, recorded = external
    # Act
    labels = {n["label"] for n in graph["nodes"] if n.get("external")}
    # Assert
    assert labels == {f"<external>/summary.json [{h[:8]}]" for h in recorded.values()}


def test_external_nodes_keep_their_recorded_hash(external):
    # Arrange
    _, graph, recorded = external
    # Act
    hashes = {n["hash"] for n in graph["nodes"] if n.get("external")}
    # Assert
    assert hashes == set(recorded.values())


def test_only_the_altered_external_file_is_marked_changed(external):
    # Arrange
    _, graph, recorded = external
    # Act
    failed = {n["hash"]: n["failure"]["kind"] for n in graph["nodes"] if n.get("failure")}
    # Assert
    assert failed == {recorded["b"]: "changed"}
