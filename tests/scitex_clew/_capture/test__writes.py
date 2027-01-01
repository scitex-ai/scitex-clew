"""Atomic link replacement leaves no dependency on the temporary link."""

import importlib
import os
import runpy
import uuid
from pathlib import Path

import pytest

import scitex_clew as clew
from scitex_clew._observers import register_with_scitex_io
from scitex_clew._observers._session import on_session_close, on_session_start


@pytest.fixture
def project(tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    entry = scripts / "run.py"
    entry.write_text("")
    (tmp_path / "paper.txt").write_text("Two observations.")
    monkeypatch.chdir(tmp_path)
    with clew.project_root(tmp_path):
        yield entry


@pytest.fixture
def atomic_io(monkeypatch):
    """Use the atomic link protocol with older local scitex-io as well."""
    io = pytest.importorskip("scitex_io")
    if not register_with_scitex_io():
        pytest.fail("Clew could not register scitex-io hooks")
    if io.__version__ == "0.10.0":
        from scitex_io._observers._capture import note_symlink

        links = importlib.import_module("scitex_io._path_modules._symlink")

        def atomic_link(target, alias):
            alias = Path(alias)
            temporary = alias.with_name(f".{uuid.uuid4().hex}")
            temporary.symlink_to(os.path.relpath(target, alias.parent))
            os.replace(temporary, alias)
            note_symlink(alias)

        monkeypatch.setattr(links, "_link", atomic_link)
        save = importlib.import_module("scitex_io._save")
        monkeypatch.setattr(
            save,
            "_symlink_to",
            lambda target, alias, _: alias and atomic_link(target, alias),
        )
    return io


@pytest.fixture
def recorded(project):
    def run(action):
        sid = uuid.uuid4().hex
        on_session_start(sid, script_path=str(project))
        try:
            action()
        finally:
            on_session_close()
        return sid

    return run


@pytest.mark.parametrize(
    "options,saves",
    [
        ("symlink_from_cwd=True", 1),
        ("symlink_to='latest.json'", 1),
        ("symlink_to='latest.json'", 2),
    ],
)
def test_io_save_with_atomic_symlink_supports_claim(
    project, atomic_io, recorded, options, saves
):
    project.write_text(
        "import scitex_io as io\n"
        f"for value in range(1, {saves + 1}):\n"
        f"    io.save({{'value': value}}, 'result.json', {options}, verbose=False, "
        "env_detector=lambda: 'script')\n"
    )
    recorded(lambda: runpy.run_path(str(project)))
    output = project.with_name("run_out") / "result.json"
    clew.add_claim("paper.txt", "table", claim_id="result", source_file=str(output))

    assert clew.verify_claim("result")["chain_verified"]


def test_application_rename_only_records_the_link_actually_read(project, recorded):
    output = Path("result.json")
    final = Path("latest.json")
    temporary = Path(".latest.tmp")

    def save():
        output.write_text("{}")
        temporary.symlink_to(output)
        temporary.replace(final)
        final.read_text()

    result = clew.run(recorded(save))

    assert [
        (Path(item.path).name, item.status.name) for item in result.files if item.link
    ] == [(final.name, "VERIFIED")]


def _unlink_at(link, actual, expected):
    if actual == expected:
        link.unlink()


@pytest.mark.parametrize("remove_during_run", [False, True])
def test_link_actually_read_stays_missing(project, recorded, remove_during_run):
    target = Path("input.json")
    target.write_text("{}")
    link = Path("input-link.json")
    link.symlink_to(target)

    def read():
        link.read_text()
        _unlink_at(link, remove_during_run, True)

    sid = recorded(read)
    _unlink_at(link, remove_during_run, False)
    result = clew.run(sid)

    assert [
        (Path(item.path).name, item.status.name) for item in result.files if item.link
    ] == [(link.name, "MISSING")]


def test_missing_result_still_fails_verification(project, recorded):
    out = Path("results.json")
    sid = recorded(lambda: out.write_text("{}"))
    out.unlink()
    result = clew.run(sid)

    assert [
        (Path(item.path).name, item.status.name)
        for item in result.files
        if item.role == "output"
    ] == [(out.name, "MISSING")]
