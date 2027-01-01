#!/usr/bin/env python3
"""Which public keys of a project count, and what the check of a list says."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("cryptography")

from scitex_clew._sources import load_sources_manifest  # noqa: E402
from scitex_clew._sources._keys import (  # noqa: E402
    MAX_KEY_FILE,
    load_keys,
    signature_state,
)
from scitex_clew._sources._signing import verify_manifest  # noqa: E402

from ._signed_project import Pair, Project  # noqa: E402

PAST = "2026-01-02T03:04:00+00:00"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path)


# --- which keys count ----------------------------------------------------------


def test_without_a_list_of_keys_signing_pub_counts(project):
    # Arrange
    signed = project.key.sign()
    # Act
    state = signature_state(signed, project.pub)
    # Assert
    assert (state.state, state.key_id) == ("current", project.key.id)


def test_a_second_key_without_an_end_counts(project):
    # Arrange
    second = Pair()
    project.list_keys(second.entry)
    # Act
    state = signature_state(second.sign(), project.pub)
    # Assert
    assert (state.state, state.key_id) == ("current", second.id)


def test_a_key_that_ended_does_not_count(project):
    # Arrange
    old = Pair()
    project.list_keys({**old.entry, "ends": PAST})
    # Act
    state = signature_state(old.sign(), project.pub)
    # Assert
    assert (state.state, state.valid) == ("ended", False)


def test_the_message_names_the_end_the_reason_and_the_current_key(project):
    # Arrange
    old = Pair()
    project.list_keys({**old.entry, "ends": PAST, "reason": "new\nlaptop"})
    # Act
    text = signature_state(old.sign(), project.pub).text
    # Assert
    assert all(
        part in text
        for part in (old.id, "2026-01-02 03:04 UTC", "(new laptop)", project.key.id)
    )


def test_a_key_that_ended_there_ended_also_when_signing_pub_holds_it(project):
    # Arrange
    project.list_keys({**project.key.entry, "ends": PAST})
    # Act
    state = signature_state(project.key.sign(), project.pub)
    # Assert
    assert (state.state, "clew change-key" in state.text) == ("ended", True)


def test_a_key_counts_until_its_end(project):
    # Arrange — the end is given in the time zone of Japan.
    project.list_keys({**project.key.entry, "ends": "2026-12-26T09:00:00+09:00"})
    end = datetime(2026, 12, 26, tzinfo=timezone.utc)
    signed = project.key.sign()
    # Act
    states = [
        signature_state(signed, project.pub, now=now).state
        for now in (end - timedelta(seconds=1), end)
    ]
    # Assert
    assert states == ["current", "ended"]


def test_the_same_entry_twice_is_one_key(project):
    # Arrange
    second = Pair()
    project.list_keys(second.entry, second.entry)
    # Act
    keys = load_keys(project.pub)
    # Assert
    assert [k.id for k in keys.keys] == [project.key.id, second.id]


# --- no key fits ---------------------------------------------------------------


def test_another_key_and_a_changed_list_look_the_same_and_the_text_says_so(project):
    # Arrange
    foreign = Pair().sign()
    changed = {**project.key.sign(), "sources": [{"path": "x", "sha256": "0"}]}
    # Act
    states = [signature_state(m, project.pub) for m in (foreign, changed)]
    # Assert
    assert all(s.state == "unknown" and "which of the two" in s.text for s in states)


def test_the_key_id_in_a_signature_proves_nothing(project):
    # Arrange
    forged = Pair().sign()
    forged["signature"]["key_id"] = project.key.id
    # Act
    state = signature_state(forged, project.pub)
    # Assert
    assert state.state == "unknown"


def test_a_list_without_a_signature_is_unsigned(project):
    # Arrange
    unsigned = {"schema": "sources-1.0", "sources": [], "signature": None}
    # Act
    state = signature_state(unsigned, project.pub)
    # Assert
    assert state.state == "unsigned"


def test_a_signature_with_a_key_id_is_read_by_an_older_clew(project):
    # Arrange — an older Clew checks with signing.pub alone, as here.
    signed = project.key.sign()
    # Act
    valid = verify_manifest(signed, project.pub.read_bytes())
    # Assert
    assert (valid, signed["signature"]["key_id"]) == (True, project.key.id)


# --- a list of keys that cannot be used -----------------------------------------


def _doc(*entries):
    return json.dumps({"schema": "signing-keys-1.0", "keys": list(entries)})


A, C = Pair(), Pair()
BROKEN = {
    "not JSON": "{",
    "not UTF-8": b"\xff\xfe",
    "nested too deep": "[" * 200_000,
    "not an object": "[]",
    "another schema": json.dumps({"schema": "signing-keys-9.0", "keys": []}),
    "no list": json.dumps({"schema": "signing-keys-1.0", "keys": {}}),
    "more than keys": json.dumps({"schema": "signing-keys-1.0", "keys": [], "x": 1}),
    "an entry that is no object": _doc("x"),
    "an unknown field": _doc({**A.entry, "end": PAST}),
    "a name twice": _doc(A.entry).replace('"id"', '"ends": null, "ends": null, "id"'),
    "an id of another key": _doc({**A.entry, "id": C.id}),
    "no id": _doc({"public_key": A.entry["public_key"]}),
    "a public key that is none": _doc({**A.entry, "public_key": "AAAA"}),
    "the same key with other data": _doc(A.entry, {**A.entry, "reason": "x"}),
    "a key both current and ended": _doc(A.entry, {**A.entry, "ends": PAST}),
    "an end without a time zone": _doc({**A.entry, "ends": "2026-01-02T03:04:00"}),
    "an end that is no date": _doc({**A.entry, "ends": "soon"}),
    "an end that is a number": _doc({**A.entry, "ends": 5}),
    "a reason that is no text": _doc({**A.entry, "reason": ["x"]}),
    "replaced by an unlisted key": _doc(
        {**A.entry, "ends": PAST, "replaced_by": C.id}
    ),
    "replaced without an end": _doc({**A.entry, "replaced_by": C.id}, C.entry),
    "replaced by no id": _doc({**A.entry, "ends": PAST, "replaced_by": ["x"]}),
    "too large": " " * (MAX_KEY_FILE + 1),
}


@pytest.mark.parametrize("content", BROKEN.values(), ids=BROKEN.keys())
def test_no_list_counts_when_the_keys_cannot_be_used(project, content):
    # Arrange — signing.pub alone would accept this signature.
    data = content if isinstance(content, bytes) else content.encode()
    project.keys_json.write_bytes(data)
    # Act
    state = signature_state(project.key.sign(), project.pub)
    # Assert
    assert (state.state, str(project.keys_json) in state.text) == ("keys_unusable", True)


def test_a_folder_in_place_of_the_keys_is_refused(project):
    # Arrange
    project.keys_json.mkdir()
    # Act
    state = signature_state(project.key.sign(), project.pub)
    # Assert
    assert state.state == "keys_unusable"


# --- the manifest that every check loads -----------------------------------------


def _load_with_a_source(project, signer):
    source = project.root / "data.csv"
    source.write_text("x\n1\n")
    from scitex_clew._sources._manifest import full_sha256

    entry = {"path": "data.csv", "sha256": full_sha256(source)}
    project.write_list(
        signer.sign({"schema": "sources-1.0", "sources": [entry], "signature": None})
    )
    return load_sources_manifest(project.manifest, root=project.root)


def test_a_list_signed_with_a_second_key_anchors_its_sources(project):
    # Arrange
    second = Pair()
    project.list_keys(second.entry)
    # Act
    manifest = _load_with_a_source(project, second)
    # Assert
    assert len(manifest.anchor_paths()) == 1


def test_a_list_signed_with_an_ended_key_anchors_nothing_and_says_why(project):
    # Arrange
    old = Pair()
    project.list_keys({**old.entry, "ends": PAST})
    # Act
    manifest = _load_with_a_source(project, old)
    # Assert
    assert (manifest.anchor_paths(), "ended on 2026-01-02" in manifest.problem) == (
        set(),
        True,
    )


def test_a_list_of_keys_without_signing_pub_still_asks_for_a_signature(project):
    # Arrange
    project.list_keys(project.key.entry)
    project.pub.unlink()
    # Act
    manifest = _load_with_a_source(project, project.key)
    # Assert
    assert (manifest.signing_enforced, manifest.trusted) == (True, False)


# EOF
