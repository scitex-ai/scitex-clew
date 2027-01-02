#!/usr/bin/env python3
"""Private key files, and the change from one signing key to the next.

A change has four steps, and each of them leaves a state from which the same
command goes on without making another key:

1. the new private key is written as ``signing-<new>-replaces-<old>.key``;
2. ``keys.json`` gets, in one write, the end of the old key and the new key;
3. the private key gets its lasting name, ``signing-<new>.key``;
4. ``signing.pub`` gets the new public key.

From step 2 on the old key has ended, whatever ``signing.pub`` still holds.
"""

from __future__ import annotations

import base64
import json
import os
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from ._keys import (
    KEYS_SCHEMA,
    Key,
    KeysProblem,
    ProjectKeys,
    keys_path_of,
    load_keys,
)

__all__ = [
    "Change",
    "HasPassphrase",
    "NoUsableKey",
    "KeyFileProblem",
    "change_key",
    "find_private_key",
    "key_id_of_file",
    "load_private",
    "public_of",
    "public_pem",
    "set_aside",
    "write_private_key",
]

#: Gives the passphrase of the key file it is told; asks the person once.
AskPassphrase = Callable[[Path], bytes]


class KeyFileProblem(ValueError):
    """A private key file cannot be used; the text says why."""


class HasPassphrase(KeyFileProblem):
    """The key file needs a passphrase, and nobody was asked for it."""


class NoUsableKey(KeyFileProblem):
    """The file was read, and holds no Ed25519 private key."""


def write_private_key(path: Path, pem: bytes, *, overwrite: bool = False) -> None:
    """Write ``pem`` with mode 0600 from the moment the file is there.

    Without ``overwrite`` an existing file raises FileExistsError. A folder
    that has to be made is open to its owner only; one that exists is left.
    """
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    protect_signing_directory(path)
    if overwrite:
        path = Path(os.path.realpath(path))
    elif os.path.lexists(path):
        raise FileExistsError(f"{path} already exists")
    target = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(pem)
            handle.flush()
            os.fsync(handle.fileno())
        if overwrite:
            os.replace(target, path)
        else:  # unlike a rename, a link never replaces a file made meanwhile
            try:
                os.link(target, path)
            except FileExistsError:
                raise FileExistsError(f"{path} already exists") from None
    finally:
        target.unlink(missing_ok=True)


def protect_signing_directory(path: Path, *, public: bool = False) -> None:
    """Exclude new signing files from bulk staging in Clew's signing directory."""
    from .._core._gitignore import ensure_gitignore

    directory = path.parent
    if directory.parts[-3:] == (".scitex", "clew", "signed"):
        if path.name.casefold() in {".gitignore", "sources.json"}:
            raise PermissionError(f"reserved signing file path: {path}")
        files = (path.name, "keys.json") if public else (path.name,)
        ensure_gitignore(directory, b"/*\n!/sources.json\n", *files, no_index=public)


def _write_public(path: Path, data: bytes) -> None:
    """Replace a public file in one step: a reader sees the old or the new one."""
    target = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        target.write_bytes(data)
        os.replace(target, path)
    finally:
        target.unlink(missing_ok=True)


def load_private(path: Path, ask: AskPassphrase | None = None):
    """The Ed25519 private key in ``path``; ``ask`` is called when it has a passphrase."""
    from .._exchange._signing import _crypto

    serialization, ed25519 = _crypto()
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise KeyFileProblem(f"{path} cannot be read ({exc.strerror})") from None
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except TypeError:  # it has a passphrase
        if ask is None:
            raise HasPassphrase(f"the private key {path} has a passphrase") from None
        try:
            key = serialization.load_pem_private_key(data, password=ask(path))
        except (TypeError, ValueError):
            raise KeyFileProblem(f"the passphrase does not fit {path}") from None
    except Exception:  # noqa: BLE001 - every kind means the same: no key
        raise NoUsableKey(f"{path} holds no private key that can be read") from None
    if not isinstance(key, ed25519.Ed25519PrivateKey):
        raise NoUsableKey(f"{path} is not an Ed25519 private key")
    return key


def set_aside(path: Path) -> Path | None:
    """Keep the private key in ``path`` under a second name, before ``path`` is replaced.

    The name is ``signing-<id>.key`` beside it, where ``clew sign`` finds the
    key. A key whose id cannot be seen gets a name that says so. Returns the
    other name, None when the file holds nothing that looks like a key. No
    existing file is replaced. KeyFileProblem: the file cannot be read.
    """
    path = Path(os.path.realpath(path))
    key_id = None
    try:
        key_id = public_of(load_private(path)).id
        name = f"signing-{key_id}"
    except HasPassphrase:
        name = "signing-unknown-id-with-passphrase"
    except NoUsableKey:
        if b"PRIVATE KEY" not in path.read_bytes():
            return None
        name = "signing-unknown-id-other-format"
    number = 1
    while True:
        kept = path.with_name(f"{name}.key" if number == 1 else f"{name}-{number}.key")
        number += 1
        if kept == path:
            continue
        if key_id is not None and kept.is_file() and key_id_of_file(kept) == key_id:
            return kept
        try:
            write_private_key(kept, path.read_bytes())
        except FileExistsError:
            continue
        return kept


def private_pem(key, passphrase: bytes | None = None) -> bytes:
    from .._exchange._signing import _crypto

    serialization, _ = _crypto()
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(passphrase)
        if passphrase
        else serialization.NoEncryption(),
    )


def public_of(private) -> Key:
    from .._exchange._signing import _raw_public, key_id_of

    raw = _raw_public(private.public_key())
    return Key(key_id_of(raw), raw)


def key_id_of_file(path: Path) -> str | None:
    """The id of the key in ``path``, None when it cannot be known unasked."""
    try:
        return public_of(load_private(path)).id
    except KeyFileProblem:
        return None


def find_private_key(keys: ProjectKeys, home: Path) -> Path | None:
    """The private key on this machine that belongs to a current key of the project.

    A ``signing.key`` with a passphrase does not show which key it is; it is
    returned when nothing fits better, and the caller compares after loading.
    """
    for key in keys.current:
        path = home / f"signing-{key.id}.key"
        if path.is_file():
            return path
    default = home / "signing.key"
    if not default.is_file():
        return None
    key_id = key_id_of_file(default)
    if key_id is None or key_id in {k.id for k in keys.current}:
        return default
    return None


@dataclass(frozen=True)
class Change:
    """What :func:`change_key` did. ``private`` is None when no file is here."""

    old: Key
    new: Key
    private: Path | None
    finished_earlier: bool = False


def _pending(home: Path, old_id: str) -> tuple[Path, str] | None:
    pattern = re.compile(rf"signing-([0-9a-f]{{16}})-replaces-{old_id}\.key")
    found = [
        (path, match.group(1))
        for path in sorted(home.glob(f"signing-*-replaces-{old_id}.key"))
        if (match := pattern.fullmatch(path.name))
    ]
    if len(found) > 1:
        raise KeyFileProblem(
            f"{home} holds {len(found)} keys made to replace {old_id}: "
            f"{', '.join(p.name for p, _ in found)}. Move all but one away"
        )
    return found[0] if found else None


def _keys_json(keys: list[Key]) -> bytes:
    items = []
    for key in keys:
        item = {
            "id": key.id,
            "public_key": base64.b64encode(key.public_key).decode("ascii"),
        }
        if key.ends is not None:
            item["ends"] = key.ends.isoformat()
        if key.reason:
            item["reason"] = key.reason
        if key.replaced_by:
            item["replaced_by"] = key.replaced_by
        items.append(item)
    text = json.dumps({"schema": KEYS_SCHEMA, "keys": items}, indent=2, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def public_pem(key: Key) -> bytes:
    from .._exchange._signing import _crypto

    serialization, ed25519 = _crypto()
    return ed25519.Ed25519PublicKey.from_public_bytes(key.public_key).public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _settle(home: Path, new: Key, old: Key) -> Path | None:
    """Give the new private key its lasting name; where it is now, if here."""
    lasting = home / f"signing-{new.id}.key"
    made = home / f"signing-{new.id}-replaces-{old.id}.key"
    if made.is_file():
        if lasting.exists():
            raise KeyFileProblem(f"both {made} and {lasting} exist: move one of them away")
        os.rename(made, lasting)
    return lasting if lasting.is_file() else None


def change_key(
    pub_path: Path,
    home: Path,
    reason: str,
    *,
    use: Path | None = None,
    ask: AskPassphrase | None = None,
    new_passphrase: Callable[[], bytes] | None = None,
    now: datetime | None = None,
    after_step: Callable[[int], None] = lambda step: None,
) -> Change:
    """End the key in ``signing.pub`` and put a new one in its place.

    ``use`` takes the key in that file instead of making one. ``after_step``
    is told each finished step. A change that stopped half-way is finished;
    its end date and reason stay as they were.
    """
    from .._exchange._signing import _crypto

    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    keys = load_keys(pub_path, now)
    protect_signing_directory(pub_path, public=True)
    old = keys.main
    after = keys.get(old.replaced_by)
    given = public_of(load_private(use, ask)) if use else None

    if keys.unfinished and after is not None and not after.ended(now):
        if given is not None and given.id != after.id:
            raise KeysProblem(
                f"a change from {old.id} to {after.id} is not finished, and {use} holds "
                f"another key ({given.id}). Run `clew change-key` without --use first"
            )
        private = _settle(home, after, old)
        after_step(3)
        _write_public(pub_path, public_pem(after))
        return Change(old, after, use or private, finished_earlier=True)

    if given is not None:
        known = keys.get(given.id)
        if known is not None and known.ended(now):
            raise KeysProblem(f"the key {given.id} in {use} ended on {known.ends_text}")
        if given.id == old.id:
            raise KeysProblem(f"the key {given.id} in {use} is the current key already")
        new = known or given
    else:
        waiting = _pending(home, old.id)
        if waiting is not None:
            path, named = waiting
            if new_passphrase is not None and key_id_of_file(path) is not None:
                raise KeyFileProblem(
                    f"{path} was made by a change that stopped, and has no passphrase. "
                    "Run the command without --passphrase to go on with it, or move "
                    "the file away to begin again"
                )
            new = public_of(load_private(path, ask))
            if new.id != named or keys.get(new.id) is not None:
                raise KeyFileProblem(f"{path} does not hold the new key its name says")
        else:
            _, ed25519 = _crypto()
            private = ed25519.Ed25519PrivateKey.generate()
            new = public_of(private)
            pem = private_pem(private, new_passphrase() if new_passphrase else None)
            write_private_key(home / f"signing-{new.id}-replaces-{old.id}.key", pem)
    after_step(1)

    if old.ended(now):  # it ended earlier: that date and reason stay
        ended = replace(old, replaced_by=new.id)
    else:
        ended = replace(old, ends=now, reason=reason, replaced_by=new.id)
    others = [k for k in keys.keys if k.id not in (old.id, new.id)]
    _write_public(keys_path_of(pub_path), _keys_json([*others, ended, new]))
    after_step(2)
    private_path = use or _settle(home, new, old)
    after_step(3)
    _write_public(pub_path, public_pem(new))
    return Change(ended, new, private_path)


# EOF
