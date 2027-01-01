"""Atomic link replacement preserves only links involved in the operation."""

import os
import runpy
import uuid
from contextlib import chdir
from pathlib import Path

import pytest
from packaging.version import Version

import scitex_clew as clew
from scitex_clew._observers import register_with_scitex_io
from scitex_clew._observers._session import on_session_close, on_session_start


@pytest.fixture
def project(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    entry = scripts / "run.py"
    entry.write_text("")
    (tmp_path / "paper.txt").write_text("Two observations.")
    with chdir(tmp_path), clew.project_root(tmp_path):
        yield entry


@pytest.fixture
def atomic_io():
    io = pytest.importorskip("scitex_io")
    if not register_with_scitex_io():
        pytest.fail("Clew could not register scitex-io hooks")
    return io


def _replace_alias(alias, io_version):
    """Exercise the real rename syscall on hosts with older scitex-io."""
    if Version(io_version) >= Version("0.16.8"):
        return
    temporary = alias.with_name(f".{uuid.uuid4().hex}")
    temporary.symlink_to(os.readlink(alias))
    temporary.replace(alias)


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
    "options,alias,saves",
    [
        ("symlink_from_cwd=True", "result.json", 1),
        ("symlink_to='latest.json'", "latest.json", 1),
        ("symlink_to='latest.json'", "latest.json", 2),
    ],
)
def test_io_save_with_atomic_symlink_supports_claim(
    project, atomic_io, recorded, options, alias, saves
):
    # Arrange
    project.write_text(
        "import scitex_io as io\n"
        f"for value in range(1, {saves + 1}):\n"
        f"    io.save({{'value': value}}, 'result.json', {options}, verbose=False, "
        "env_detector=lambda: 'script')\n"
        "    replace_alias()\n"
    )
    # Act
    recorded(
        lambda: runpy.run_path(
            str(project),
            init_globals={
                "replace_alias": lambda: _replace_alias(
                    Path(alias), atomic_io.__version__
                ),
            },
        )
    )
    output = project.with_name("run_out") / "result.json"
    clew.add_claim("paper.txt", "table", claim_id="result", source_file=str(output))
    # Assert
    assert clew.verify_claim("result")["chain_verified"]


def test_application_rename_only_records_the_link_actually_read(project, recorded):
    # Arrange
    output = Path("result.json")
    final = Path("latest.json")
    temporary = Path(".latest.tmp")

    def save():
        output.write_text("{}")
        temporary.symlink_to(output)
        temporary.replace(final)
        final.read_text()

    # Act
    result = clew.run(recorded(save))
    # Assert
    assert [
        (Path(item.path).name, item.status.name) for item in result.files if item.link
    ] == [(final.name, "VERIFIED")]


def _unlink_at(link, actual, expected):
    if actual == expected:
        link.unlink()


@pytest.mark.parametrize("remove_during_run", [False, True])
def test_link_actually_read_stays_missing(project, recorded, remove_during_run):
    # Arrange
    target = Path("input.json")
    target.write_text("{}")
    link = Path("input-link.json")
    link.symlink_to(target)

    def read():
        link.read_text()
        _unlink_at(link, remove_during_run, True)

    # Act
    sid = recorded(read)
    _unlink_at(link, remove_during_run, False)
    result = clew.run(sid)
    # Assert
    assert [
        (Path(item.path).name, item.status.name) for item in result.files if item.link
    ] == [(link.name, "MISSING")]


def test_missing_result_still_fails_verification(project, recorded):
    # Arrange
    out = Path("results.json")
    # Act
    sid = recorded(lambda: out.write_text("{}"))
    out.unlink()
    result = clew.run(sid)
    # Assert
    assert [
        (Path(item.path).name, item.status.name)
        for item in result.files
        if item.role == "output"
    ] == [(out.name, "MISSING")]


def _linked_rename(symlink_leaf):
    incoming = Path("incoming")
    incoming.mkdir()
    outgoing = Path("outgoing")
    outgoing.mkdir()
    Path("source-dir").symlink_to(incoming, target_is_directory=True)
    Path("destination-dir").symlink_to(outgoing, target_is_directory=True)
    source = incoming / "stage.json"
    result = outgoing / "result.json"
    if symlink_leaf:
        result = Path("artifact.json")
        source.symlink_to(result.resolve())

    def save():
        if symlink_leaf:
            result.write_text("{}")
        else:
            source.write_text("{}")
        Path("source-dir/stage.json").replace("destination-dir/result.json")

    return save


@pytest.mark.parametrize("symlink_leaf", [False, True])
def test_rename_through_linked_folders_is_supported(project, recorded, symlink_leaf):
    # Arrange
    save = _linked_rename(symlink_leaf)
    # Act
    result = clew.run(recorded(save))
    # Assert
    assert (
        result.status.name,
        sorted(Path(item.path).name for item in result.files if item.link),
    ) == (
        "VERIFIED",
        ["destination-dir", "source-dir"],
    )


@pytest.mark.parametrize("symlink_leaf", [False, True])
@pytest.mark.parametrize("remove", ["source-dir", "destination-dir"])
def test_rename_through_removed_parent_link_stays_missing(
    project, recorded, symlink_leaf, remove
):
    # Arrange
    save = _linked_rename(symlink_leaf)
    # Act
    sid = recorded(save)
    Path(remove).unlink()
    result = clew.run(sid)
    # Assert
    assert [
        (Path(item.path).name, item.status.name)
        for item in result.files
        if item.link and item.status.name == "MISSING"
    ] == [(remove, "MISSING")]
