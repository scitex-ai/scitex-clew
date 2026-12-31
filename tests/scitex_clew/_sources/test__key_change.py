#!/usr/bin/env python3
"""Changing the signing key: each step, each interruption, the files it leaves."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pytest

pytest.importorskip("cryptography")

from cryptography.hazmat.primitives import serialization  # noqa: E402

from scitex_clew._sources._key_change import (  # noqa: E402
    KeyFileProblem,
    change_key,
    find_private_key,
    key_id_of_file,
    load_private,
    private_pem,
    set_aside,
    write_private_key,
)
from scitex_clew._sources._keys import (  # noqa: E402
    KeysProblem,
    load_keys,
    signature_state,
)

from ._signed_project import Pair, Project  # noqa: E402

T0 = datetime(2026, 12, 26, 3, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 12, 27, 3, 0, tzinfo=timezone.utc)


class Stopped(Exception):
    pass


def _stop_after(step):
    def after(done):
        if done == step:
            raise Stopped

    return after


def _change(project, now=T0, reason="new laptop", **kwargs):
    return change_key(project.pub, project.keys_dir, reason, now=now, **kwargs)


def _stopped(project, step, **kwargs):
    with pytest.raises(Stopped):
        _change(project, after_step=_stop_after(step), **kwargs)


def load_private_of(pair):
    return serialization.load_pem_private_key(pair.private_pem, password=None)


def _refusal(kind, function, *args, **kwargs):
    """The text with which ``function`` refuses, None when it does not."""
    try:
        function(*args, **kwargs)
    except kind as refused:
        return str(refused)
    return None


def _private_files(project):
    return sorted(p.name for p in project.keys_dir.iterdir())


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path)


@pytest.fixture
def open_umask():
    before = os.umask(0)
    yield
    os.umask(before)


def test_the_new_key_is_current_and_the_old_one_ended(project):
    # Arrange
    old = project.key
    # Act
    done = _change(project)
    # Assert
    keys = load_keys(project.pub, T0)
    assert (keys.main.id, keys.get(old.id).ends, [k.id for k in keys.current]) == (
        done.new.id,
        T0,
        [done.new.id],
    )


def test_a_list_signed_before_the_change_does_not_count_after_it(project):
    # Arrange
    signed = project.key.sign()
    # Act
    _change(project)
    # Assert
    assert signature_state(signed, project.pub, T0).state == "ended"


def test_the_file_of_keys_names_the_time_zone(project):
    # Arrange
    old = project.key
    # Act
    _change(project)
    # Assert
    entry = json.loads(project.keys_json.read_text())["keys"][0]
    assert (entry["id"], entry["ends"]) == (old.id, "2026-12-26T03:00:00+00:00")


@pytest.mark.parametrize("step", [1, 2, 3])
def test_a_stopped_change_is_finished_without_a_third_key(project, step):
    # Arrange
    _stopped(project, step)
    made = [n.removeprefix("signing-")[:16] for n in _private_files(project)]
    # Act
    _change(project, now=T1)
    # Assert
    assert ([load_keys(project.pub, T1).main.id], _private_files(project)) == (
        made,
        [f"signing-{made[0]}.key"],
    )


@pytest.mark.parametrize("step", [2, 3])
def test_a_finished_change_keeps_its_first_end_and_reason(project, step):
    # Arrange
    old = project.key
    _stopped(project, step)
    # Act
    done = _change(project, now=T1, reason="another")
    # Assert
    assert (done.finished_earlier, done.old.id, done.old.ends, done.old.reason) == (
        True,
        old.id,
        T0,
        "new laptop",
    )


@pytest.mark.parametrize("step", [2, 3])
def test_in_a_stopped_change_the_old_key_has_ended_already(project, step):
    # Arrange
    signed = project.key.sign()
    # Act
    _stopped(project, step)
    # Assert
    assert signature_state(signed, project.pub, T1).state == "ended"


def test_a_change_stopped_on_another_machine_can_be_finished_here(project):
    # Arrange — the project is here, the private key is not.
    _stopped(project, 3)
    for path in list(project.keys_dir.iterdir()):
        path.unlink()
    # Act
    done = _change(project, now=T1)
    # Assert
    assert (load_keys(project.pub, T1).main.id, done.private) == (done.new.id, None)


def test_a_stopped_change_is_not_mixed_with_another_key(project):
    # Arrange
    _stopped(project, 2)
    other = project.home / "other.key"
    other.write_bytes(Pair().private_pem)
    # Act
    refused = _refusal(KeysProblem, _change, project, use=other)
    # Assert
    assert "is not finished" in refused


def test_a_stopped_change_goes_on_with_its_key_that_has_a_passphrase(project):
    # Arrange
    _stopped(project, 1, new_passphrase=lambda: b"abc")
    # Act
    done = _change(project, ask=lambda path: b"abc")
    # Assert
    assert load_private(done.private, lambda path: b"abc") is not None


def test_a_waiting_key_without_a_passphrase_is_not_taken_for_one_with_it(project):
    # Arrange
    _stopped(project, 1)
    # Act
    refused = _refusal(KeyFileProblem, _change, project, new_passphrase=lambda: b"abc")
    # Assert
    assert "has no passphrase" in refused


def test_three_keys_in_a_row_are_all_kept(project):
    # Arrange
    first = project.key.id
    second = _change(project).new.id
    # Act
    third = _change(project, now=T1).new.id
    # Assert
    keys = load_keys(project.pub, T1)
    assert ({k.id for k in keys.keys}, [k.id for k in keys.current]) == (
        {first, second, third},
        [third],
    )


def test_a_second_project_takes_the_new_key(project, tmp_path):
    # Arrange — two projects with the same key.
    other = Project(tmp_path / "second")
    other.pub.write_bytes(project.key.public_pem)
    done = _change(project)
    # Act
    change_key(other.pub, project.keys_dir, "new laptop", use=done.private, now=T0)
    # Assert
    assert load_keys(other.pub, T0).main.id == done.new.id


def test_a_key_that_ended_is_not_taken_again(project):
    # Arrange
    old = project.home / "old.key"
    old.write_bytes(project.key.private_pem)
    _change(project)
    # Act
    refused = _refusal(KeysProblem, _change, project, now=T1, use=old)
    # Assert
    assert "ended on 2026-12-26 03:00 UTC" in refused


def test_the_current_key_does_not_replace_itself(project):
    # Arrange
    same = project.home / "same.key"
    same.write_bytes(project.key.private_pem)
    # Act
    refused = _refusal(KeysProblem, _change, project, use=same)
    # Assert
    assert ("current key already" in refused, project.keys_json.exists()) == (True, False)


def test_nothing_changes_when_the_file_of_keys_cannot_be_used(project):
    # Arrange
    project.keys_json.write_text("{")
    # Act
    refused = _refusal(KeysProblem, _change, project)
    # Assert
    assert (
        "not valid JSON" in refused,
        _private_files(project),
        project.keys_json.read_text(),
    ) == (True, [], "{")


# --- private key files -----------------------------------------------------------


def test_the_private_key_is_for_its_owner_only(project, open_umask):
    # Arrange
    folder = project.home / "new" / "folder"
    # Act
    done = change_key(project.pub, folder, "x", now=T0)
    # Assert
    modes = [p.stat().st_mode & 0o777 for p in (done.private, folder)]
    assert modes == [0o600, 0o700]


def test_a_folder_that_exists_keeps_its_mode(project, open_umask):
    # Arrange
    project.keys_dir.chmod(0o500 | 0o200)
    # Act
    _change(project)
    # Assert
    assert project.keys_dir.stat().st_mode & 0o777 == 0o700


def test_an_existing_private_key_is_never_replaced(tmp_path):
    # Arrange
    path = tmp_path / "a.key"
    path.write_bytes(b"mine")
    # Act
    refused = _refusal(FileExistsError, write_private_key, path, b"other")
    # Assert
    assert (
        "already exists" in refused,
        [p.name for p in tmp_path.iterdir()],
        path.read_bytes(),
    ) == (
        True,
        ["a.key"],
        b"mine",
    )


def test_a_replaced_private_key_is_for_its_owner_only(tmp_path, open_umask):
    # Arrange
    path = tmp_path / "a.key"
    path.write_bytes(b"old")
    path.chmod(0o644)
    # Act
    write_private_key(path, b"new", overwrite=True)
    # Assert
    assert (path.read_bytes(), path.stat().st_mode & 0o777) == (b"new", 0o600)


def _kept(path):
    """The name under which the key in ``path`` is kept, and whether it is the same."""
    before = path.read_bytes()
    kept = set_aside(path)
    write_private_key(path, b"new", overwrite=True)
    return kept and (kept.name, kept.read_bytes() == before)


def test_a_replaced_key_is_kept_under_its_id(tmp_path):
    # Arrange
    pair, path = Pair(), tmp_path / "signing.key"
    path.write_bytes(pair.private_pem)
    # Act
    kept = _kept(path)
    # Assert
    assert kept == (f"signing-{pair.id}.key", True)


def test_the_backup_of_an_existing_private_key_is_for_its_owner_only(tmp_path):
    # Arrange
    path = tmp_path / "signing.key"
    private = Pair().private_pem
    path.write_bytes(private)
    path.chmod(0o644)
    # Act
    kept = set_aside(path)
    # Assert
    assert kept.read_bytes() == private
    assert kept.stat().st_mode & 0o777 == 0o600


def test_a_key_that_is_kept_already_is_not_kept_twice(tmp_path):
    # Arrange
    pair, path = Pair(), tmp_path / "signing.key"
    for name in ("signing.key", f"signing-{pair.id}.key"):
        (tmp_path / name).write_bytes(pair.private_pem)
    # Act
    kept = _kept(path)
    # Assert
    assert (kept, len(list(tmp_path.iterdir()))) == ((f"signing-{pair.id}.key", True), 2)


def test_keeping_a_key_replaces_no_other_file(tmp_path):
    # Arrange — the name is taken by something else.
    pair, path = Pair(), tmp_path / "signing.key"
    path.write_bytes(pair.private_pem)
    taken = tmp_path / f"signing-{pair.id}.key"
    taken.write_bytes(b"something else")
    # Act
    kept = _kept(path)
    # Assert
    assert (kept, taken.read_bytes()) == (
        (f"signing-{pair.id}-2.key", True),
        b"something else",
    )


def test_a_key_in_a_file_with_its_own_id_is_kept_too(tmp_path):
    # Arrange
    pair = Pair()
    path = tmp_path / f"signing-{pair.id}.key"
    path.write_bytes(pair.private_pem)
    # Act
    kept = _kept(path)
    # Assert
    assert kept == (f"signing-{pair.id}-2.key", True)


def test_two_keys_with_a_passphrase_are_both_kept(tmp_path):
    # Arrange
    path, names = tmp_path / "signing.key", []
    for secret in (b"abc", b"def"):
        path.unlink(missing_ok=True)
        write_private_key(path, private_pem(load_private_of(Pair()), secret))
        # Act
        names.append(_kept(path))
    # Assert
    assert names == [
        ("signing-unknown-id-with-passphrase.key", True),
        ("signing-unknown-id-with-passphrase-2.key", True),
    ]


def test_a_private_key_in_another_format_is_kept(tmp_path):
    # Arrange
    path = tmp_path / "signing.key"
    path.write_bytes(b"-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n")
    # Act
    kept = _kept(path)
    # Assert
    assert kept == ("signing-unknown-id-other-format.key", True)


def test_a_file_without_a_key_is_not_kept(tmp_path):
    # Arrange
    path = tmp_path / "signing.key"
    path.write_bytes(b"")
    # Act
    kept = _kept(path)
    # Assert
    assert (kept, path.read_bytes()) == (None, b"new")


def test_the_key_of_the_project_is_found_among_several(project):
    # Arrange — signing.key belongs to another project.
    (project.keys_dir / "signing.key").write_bytes(Pair().private_pem)
    done = _change(project)
    # Act
    found = find_private_key(load_keys(project.pub, T0), project.keys_dir)
    # Assert
    assert (found, key_id_of_file(found)) == (done.private, done.new.id)


# EOF
