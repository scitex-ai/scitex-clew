#!/usr/bin/env python3
"""`clew change-key`, and how keygen / sign / verify-signatures treat several keys.

Real CLI, real Ed25519, a real pseudo-terminal for the passphrase. HOME is a
temporary folder: no key of the person who runs the tests is read.
"""

from __future__ import annotations

import json
import os
import pty
import select
import sys
import time
from contextlib import chdir

import pytest

pytest.importorskip("cryptography")

from click.testing import CliRunner  # noqa: E402

from scitex_clew._cli import main  # noqa: E402
from scitex_clew._sources._key_change import key_id_of_file  # noqa: E402

from .._git._repo import commit, git  # noqa: E402
from .._sources._signed_project import LIST, Pair, Project  # noqa: E402


@pytest.fixture
def project(tmp_path):
    """The project; its private key is the ``signing.key`` of this HOME."""
    project = Project(tmp_path)
    (project.keys_dir / "signing.key").write_bytes(project.key.private_pem)
    project.write_list(LIST)
    return project


def _clew(project, *args, **env):
    runner = CliRunner(env={**project.env, **env})
    with chdir(project.root):
        return runner.invoke(main, [str(a) for a in args])


def _state(project):
    return json.loads(_clew(project, "verify-signatures", "--json").stdout)


def test_change_sign_and_check(project):
    # Arrange
    new = json.loads(_clew(project, "change-key", "--reason", "x", "--json").stdout)
    _clew(project, "sign")
    # Act
    state = _state(project)
    # Assert
    assert (state["valid"], state["state"], state["key_id"]) == (
        True,
        "current",
        new["new_key"],
    )


def test_a_list_signed_with_the_old_key_fails_the_check(project):
    # Arrange
    _clew(project, "sign")
    _clew(project, "change-key", "--reason", "x")
    # Act
    result = _clew(project, "verify-signatures")
    # Assert
    assert (result.exit_code, f"{project.key.id}, which ended on" in result.output) == (
        1,
        True,
    )


def test_the_command_says_that_lists_have_to_be_signed_again(project):
    # Arrange
    args = ("change-key", "--reason", "x")
    # Act
    result = _clew(project, *args)
    # Assert
    assert (
        result.exit_code,
        "sign it again with `clew sign`" in result.output,
        "Clew 0.76 and older" in result.output,
    ) == (0, True, True)


def test_a_project_without_a_public_key_is_sent_to_keygen(project):
    # Arrange
    project.pub.unlink()
    # Act
    result = _clew(project, "change-key", "--reason", "x")
    # Assert
    assert (result.exit_code, "clew keygen" in result.output) == (1, True)


def test_sign_takes_the_key_of_each_project(project, tmp_path):
    # Arrange — a second project keeps the old key, the first one changes.
    second = Project(tmp_path / "second")
    second.pub.write_bytes(project.key.public_pem)
    second.write_list(LIST)
    second.env = project.env
    _clew(project, "change-key", "--reason", "x")
    # Act
    _clew(second, "sign")
    # Assert
    assert (_state(second)["valid"], _state(second)["key_id"]) == (True, project.key.id)


@pytest.mark.parametrize("way", ["option", "variable"])
def test_sign_refuses_a_key_that_ended(project, way):
    # Arrange
    old = str(project.keys_dir / "signing.key")
    _clew(project, "change-key", "--reason", "x")
    args = ("sign", "--key", old) if way == "option" else ("sign",)
    env = {} if way == "option" else {"SCITEX_CLEW_SIGNING_KEY": old}
    # Act
    result = _clew(project, *args, **env)
    # Assert
    assert (result.exit_code, f"{project.key.id} in {old} ended on" in result.output) == (
        1,
        True,
    )


def test_sign_without_a_fitting_private_key_names_the_public_one(project):
    # Arrange
    (project.keys_dir / "signing.key").write_bytes(Pair().private_pem)
    # Act
    result = _clew(project, "sign")
    # Assert
    assert (result.exit_code, project.key.id in result.output) == (1, True)


def test_sign_with_a_key_the_project_does_not_know_warns(project):
    # Arrange
    other = project.home / "other.key"
    other.write_bytes(Pair().private_pem)
    # Act
    result = _clew(project, "sign", "--key", other)
    # Assert
    assert (result.exit_code, "will not count here" in result.output) == (0, True)


@pytest.mark.parametrize("force", [(), ("--force",)], ids=["plain", "force"])
def test_keygen_does_not_replace_the_public_key_of_a_project(project, force):
    # Arrange
    before = project.pub.read_bytes()
    new = project.home / "new.key"
    # Act
    result = _clew(project, "keygen", "--key", new, *force)
    # Assert
    assert (
        result.exit_code,
        "clew change-key" in result.output,
        project.pub.read_bytes() == before,
        new.exists(),
    ) == (1, True, True, False)


def test_keygen_makes_no_new_first_key_where_only_the_list_of_keys_is_left(project):
    # Arrange
    project.list_keys(project.key.entry)
    project.pub.unlink()
    # Act
    result = _clew(project, "keygen", "--key", project.home / "new.key")
    # Assert
    assert (result.exit_code, project.pub.exists()) == (1, False)


def _forced_over(project, private_pem):
    """`keygen --force` over a file with this key, for a public key elsewhere."""
    path = project.home / "a.key"
    path.write_bytes(private_pem)
    pub = project.home / "a.pub"
    result = _clew(project, "keygen", "--force", "--key", path, "--pub", pub)
    return result.exit_code, path.read_bytes() == private_pem


def test_force_does_not_overwrite_a_private_key_of_the_project(project):
    # Arrange
    old = Pair()
    project.list_keys({**old.entry, "ends": "2026-01-02T03:04:00+00:00"})
    # Act
    done = [_forced_over(project, pair.private_pem) for pair in (project.key, old)]
    # Assert
    assert done == [(1, True), (1, True)]


def test_force_does_not_overwrite_a_key_that_cannot_be_told(project, with_passphrase):
    # Arrange
    locked = next(project.keys_dir.glob("signing-*.key")).read_bytes()
    # Act
    done = _forced_over(project, locked)
    # Assert
    assert done == (1, True)


def test_force_overwrites_a_private_key_the_project_does_not_name(project):
    # Arrange
    unknown = Pair().private_pem
    # Act
    done = _forced_over(project, unknown)
    # Assert
    assert done == (0, False)


# --- the passphrase ----------------------------------------------------------------


@pytest.mark.parametrize("command", ["keygen", "change-key"])
def test_without_a_terminal_no_passphrase_is_waited_for(project, command):
    # Arrange
    new = project.home / "new.key"
    args = {
        "keygen": ("keygen", "--key", new, "--pub", project.home / "new.pub"),
        "change-key": ("change-key", "--reason", "x"),
    }[command]
    before = sorted(project.home.rglob("*"))
    # Act
    result = _clew(project, *args, "--passphrase")
    # Assert
    assert (
        result.exit_code,
        "no terminal" in result.output,
        sorted(project.home.rglob("*")),
        project.keys_json.exists(),
    ) == (1, True, before, False)


def _at_a_terminal(project, args, answers):
    """Run clew at a pseudo-terminal, answer each prompt; (exit code, screen)."""
    env = {k: v for k, v in os.environ.items() if k not in project.env}
    env.update({k: v for k, v in project.env.items() if v is not None})
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(project.root)
        os.execve(sys.executable, [sys.executable, "-m", "scitex_clew", *args], env)
    screen, answers, deadline = b"", list(answers), time.monotonic() + 90
    while time.monotonic() < deadline:
        if not select.select([fd], [], [], 1)[0]:
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:  # the other end is closed
            break
        if not chunk:
            break
        screen += chunk
        if answers and screen.endswith(b": "):  # a prompt, not the line after it
            os.write(fd, answers.pop(0).encode() + b"\n")
    os.close(fd)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), screen.decode()


@pytest.fixture
def with_passphrase(project):
    """A change to a key with the passphrase ``open sesame``, at a terminal."""
    return _at_a_terminal(
        project,
        ["change-key", "--reason", "x", "--passphrase"],
        ["open sesame", "open sesame"],
    )


def test_a_passphrase_is_asked_twice_and_not_shown(project, with_passphrase):
    # Arrange
    code, screen = with_passphrase
    # Act
    asked = (screen.count("New passphrase"), screen.count("The same again"))
    # Assert
    assert (code, asked, "sesame" in screen) == (0, (1, 1), False)


def test_a_key_with_a_passphrase_does_not_open_without_it(project, with_passphrase):
    # Arrange
    path = next(project.keys_dir.glob("signing-*.key"))
    # Act
    key_id = key_id_of_file(path)
    # Assert
    assert (key_id, b"ENCRYPTED" in path.read_bytes()) == (None, True)


def test_sign_asks_once_for_the_passphrase(project, with_passphrase):
    # Arrange
    args = ["sign"]
    # Act
    code, screen = _at_a_terminal(project, args, ["open sesame"])
    # Assert
    assert (code, screen.count("Passphrase of"), _state(project)["valid"]) == (0, 1, True)


def test_a_wrong_passphrase_signs_nothing(project, with_passphrase):
    # Arrange
    before = project.manifest.read_bytes()
    # Act
    code, screen = _at_a_terminal(project, ["sign"], ["open barley"])
    # Assert
    assert (code, "does not fit" in screen, project.manifest.read_bytes()) == (
        1,
        True,
        before,
    )


def test_two_different_passphrases_change_nothing(project):
    # Arrange
    args = ["change-key", "--reason", "x", "--passphrase"]
    # Act
    code, screen = _at_a_terminal(project, args, ["one", "two"])
    # Assert
    assert (code, "differ" in screen, project.keys_json.exists()) == (1, True, False)


def test_a_bundle_key_with_a_passphrase_is_named_in_the_error(project, with_passphrase):
    # Arrange
    path = next(project.keys_dir.glob("signing-*.key"))
    # Act
    result = _clew(project, "bundle", "export", "--sign-key", path)
    # Assert
    assert (result.exit_code, "has a passphrase" in result.output) == (1, True)


# --- what git knows of the list -----------------------------------------------------


@pytest.fixture
def committed(project):
    """The signed list, committed, then a later commit of something else."""
    _clew(project, "sign")
    git(project.root, "init", "-q", "-b", "main")
    first = commit(project.root, "list")
    (project.root / "other.txt").write_text("x")
    commit(project.root, "other")
    return first


def test_the_check_names_the_first_commit_with_exactly_this_list(project, committed):
    # Arrange
    args = ("verify-signatures",)
    # Act
    result = _clew(project, *args)
    # Assert
    assert (committed[:12] in result.output, "can set that date" in result.output) == (
        True,
        True,
    )


def test_a_list_that_is_not_committed_as_it_is_now_has_no_first_commit(
    project, committed
):
    # Arrange
    project.write_list(project.key.sign({**LIST, "sources": [], "note": "x"}))
    # Act
    state = _state(project)
    # Assert
    assert (state["valid"], state["first_commit"]) == (True, None)


def test_an_early_commit_does_not_save_a_list_whose_key_ended(project, committed):
    # Arrange
    _clew(project, "change-key", "--reason", "x")
    # Act
    state = _state(project)
    # Assert
    assert (state["valid"], state["first_commit"]) == (False, committed)


# EOF
