#!/usr/bin/env python3
"""The public keys of a project: which ones count, and whose signature a list has.

``signed/signing.pub`` holds the current key, as it always did. A project can
have several public keys: ``signed/keys.json`` beside it lists the others, and
the ones that ended::

    {
      "schema": "signing-keys-1.0",
      "keys": [
        {
          "id": "<first 16 hex digits of the SHA-256 of the raw key>",
          "public_key": "<base64 of the raw 32 bytes>",
          "ends": "2026-12-26T03:00:00+00:00",
          "reason": "new laptop",
          "replaced_by": "<id of the key that came after it>"
        }
      ]
    }

``ends``, ``reason`` and ``replaced_by`` are optional; a key without ``ends``
is a current one. Without ``keys.json`` only ``signing.pub`` counts.

A signature by a key that ended does not count, also when it was made before:
whoever has the old private key can still sign, and a signature does not show
when it was made. A ``keys.json`` that cannot be used as a whole makes no list
count: an entry that is skipped could be the one that ends a key.

Both files are trusted because of who may commit them. Nothing in them proves
itself.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .._core._times import parse

__all__ = [
    "KEYS_SCHEMA",
    "Key",
    "KeysProblem",
    "ProjectKeys",
    "SignatureState",
    "keys_path_of",
    "load_keys",
    "read_key_file",
    "signature_state",
]

KEYS_SCHEMA = "signing-keys-1.0"
#: More than any list of keys needs.
MAX_KEY_FILE = 1024 * 1024
_ID = re.compile(r"[0-9a-f]{16}")
_FIELDS = {"id", "public_key", "ends", "reason", "replaced_by"}


class KeysProblem(ValueError):
    """The public keys of a project cannot be used; the text says why."""


@dataclass(frozen=True)
class Key:
    """One public key. ``ends`` is a moment in UTC, None without an end."""

    id: str
    public_key: bytes
    ends: datetime | None = None
    reason: str = ""
    replaced_by: str | None = None

    def ended(self, now: datetime) -> bool:
        return self.ends is not None and self.ends <= now

    @property
    def ends_text(self) -> str:
        return f"{self.ends:%Y-%m-%d %H:%M} UTC" if self.ends else ""


@dataclass(frozen=True)
class ProjectKeys:
    """The key of ``signing.pub`` (``main``) and every known key, at ``now``."""

    main: Key
    keys: tuple[Key, ...]
    now: datetime

    @property
    def current(self) -> list[Key]:
        return [k for k in self.keys if not k.ended(self.now)]

    def get(self, key_id: str | None) -> Key | None:
        return next((k for k in self.keys if k.id == key_id), None)

    @property
    def unfinished(self) -> bool:
        """``signing.pub`` still holds a key that ended: ``change-key`` stopped."""
        return self.main.ended(self.now)


def keys_path_of(pub_path: Path) -> Path:
    return pub_path.with_name("keys.json")


def read_key_file(path: Path) -> bytes:
    """The bytes of ``signing.pub`` or ``keys.json``: one way in for both."""
    try:
        if not path.is_file():
            raise KeysProblem(f"{path} is not there or is not a file")
        with open(path, "rb") as handle:
            data = handle.read(MAX_KEY_FILE + 1)
    except OSError as exc:
        raise KeysProblem(f"{path} cannot be read ({exc.strerror})") from None
    if len(data) > MAX_KEY_FILE:
        raise KeysProblem(f"{path} is too large for a file of keys")
    return data


def _key_id(raw: bytes) -> str:
    from .._exchange._signing import key_id_of

    return key_id_of(raw)


def _main_key(pub_path: Path) -> Key:
    from .._exchange._signing import _crypto, _raw_public

    data = read_key_file(pub_path)
    serialization, ed25519 = _crypto()
    try:
        public = serialization.load_pem_public_key(data)
    except Exception:  # noqa: BLE001 - every kind means the same: no key
        public = None
    if not isinstance(public, ed25519.Ed25519PublicKey):
        raise KeysProblem(f"{pub_path} holds no Ed25519 public key")
    raw = _raw_public(public)
    return Key(_key_id(raw), raw)


def _no_name_twice(pairs: list[tuple[str, Any]]) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a name stands twice in one object")
    return out


def _entry(item: Any, where: str) -> Key:
    if not isinstance(item, dict):
        raise KeysProblem(f"{where} is not an object")
    if set(item) - _FIELDS:  # "end" for "ends" would leave an ended key current
        raise KeysProblem(
            f"{where} has a field this Clew does not know (known: "
            f"{', '.join(sorted(_FIELDS))})"
        )
    key_id = item.get("id")
    if not isinstance(key_id, str) or not _ID.fullmatch(key_id):
        raise KeysProblem(f"{where} has no id of 16 hex digits")
    try:
        raw = base64.b64decode(item.get("public_key"), validate=True)
    except (binascii.Error, TypeError, ValueError):
        raw = b""
    if len(raw) != 32:
        raise KeysProblem(f"{where} ({key_id}) has no public key of 32 bytes in base64")
    if _key_id(raw) != key_id:
        raise KeysProblem(f"{where}: the id {key_id} does not belong to its public key")
    ends = None
    if item.get("ends") is not None:
        ends = parse(item["ends"]) if isinstance(item["ends"], str) else None
        if ends is None or ends.tzinfo is None:
            raise KeysProblem(
                f"{where} ({key_id}): the end has to be a date and time with its "
                "time zone, as in 2026-12-26T03:00:00+00:00"
            )
        ends = ends.astimezone(timezone.utc)
    reason, after = item.get("reason") or "", item.get("replaced_by")
    if not isinstance(reason, str):
        raise KeysProblem(f"{where} ({key_id}): the reason has to be a text")
    if after is not None:
        if not isinstance(after, str) or not _ID.fullmatch(after) or after == key_id:
            raise KeysProblem(f"{where} ({key_id}): replaced_by is not another key's id")
        if ends is None:
            raise KeysProblem(f"{where} ({key_id}) is replaced by a key but has no end")
    return Key(key_id, raw, ends, reason, after)


def _listed(path: Path) -> list[Key]:
    try:
        raw = json.loads(
            read_key_file(path).decode("utf-8"), object_pairs_hook=_no_name_twice
        )
    except KeysProblem:
        raise
    except (ValueError, RecursionError) as exc:
        raise KeysProblem(f"{path} is not valid JSON ({exc})") from None
    if not isinstance(raw, dict) or raw.get("schema") != KEYS_SCHEMA:
        raise KeysProblem(f"{path} does not have the schema {KEYS_SCHEMA!r}")
    items = raw.get("keys")
    if not isinstance(items, list) or set(raw) != {"schema", "keys"}:
        raise KeysProblem(f"{path} has to hold 'schema' and a list 'keys', nothing else")
    found: dict[str, Key] = {}
    for i, item in enumerate(items, 1):
        key = _entry(item, f"{path}, key {i}")
        if found.setdefault(key.id, key) != key:
            raise KeysProblem(f"{path} lists the key {key.id} twice, with different data")
    for key in found.values():
        if key.replaced_by is not None and key.replaced_by not in found:
            raise KeysProblem(
                f"{path}: the key {key.id} is replaced by a key that is not listed"
            )
    return list(found.values())


def load_keys(pub_path: Path, now: datetime | None = None) -> ProjectKeys:
    """The keys of the project whose ``signing.pub`` is ``pub_path``.

    What ``keys.json`` says of the key in ``signing.pub`` counts: when it
    ended there, it ended.

    Raises
    ------
    KeysProblem
        One of the two files cannot be used.
    RuntimeError
        python-cryptography is not installed.
    """
    path = keys_path_of(pub_path)
    listed = _listed(path) if path.exists() or path.is_symlink() else []
    main = _main_key(pub_path)
    main = next((k for k in listed if k.id == main.id), main)
    others = [k for k in listed if k.id != main.id]
    return ProjectKeys(main, (main, *others), now or datetime.now(timezone.utc))


@dataclass(frozen=True)
class SignatureState:
    """What the check of one signature found. Only ``current`` counts.

    ``state``: ``current``, ``ended``, ``unknown`` (fits no known key),
    ``unsigned``, or ``keys_unusable``. ``text`` continues a sentence that
    starts with the list ("the source manifest X ...").
    """

    state: str
    text: str
    key_id: str | None = None
    ends: str | None = None

    @property
    def valid(self) -> bool:
        return self.state == "current"


def _one_line(text: str, limit: int = 200) -> str:
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _ids(keys: list[Key]) -> str:
    return ", ".join(k.id for k in keys)


def _what_next(keys: ProjectKeys) -> str:
    if keys.unfinished:
        return (
            f"signing.pub still holds the key {keys.main.id}, which ended: run "
            "`clew change-key` to finish the change, then sign the list with "
            "`clew sign`"
        )
    return (
        f"whoever has the current key ({_ids(keys.current)}) checks the list and "
        "signs it again with `clew sign`"
    )


def signature_state(
    manifest: dict, pub_path: Path, now: datetime | None = None
) -> SignatureState:
    """Whose signature ``manifest`` carries, among the keys of the project.

    The key id in the signature is a hint for the reader only: every known key
    is tried. Raises RuntimeError without python-cryptography.
    """
    from .._exchange._signing import Ed25519Verifier
    from ._signing import canonical_bytes, is_signed

    try:
        keys = load_keys(pub_path, now)
    except KeysProblem as exc:
        return SignatureState(
            "keys_unusable",
            "cannot be checked, because the public keys of the project cannot be "
            f"used: {_one_line(str(exc), 600)}",
        )
    if not is_signed(manifest):
        return SignatureState(
            "unsigned",
            f"is not signed. To sign or re-sign it: {_what_next(keys)}",
        )
    block = manifest["signature"]
    try:
        sig = base64.b64decode(block["sig"])
    except ValueError:
        sig = b""
    data, check = canonical_bytes(manifest), Ed25519Verifier()
    signer = next((k for k in keys.keys if check.verify(k.public_key, data, sig)), None)
    if signer is None:
        hint = block.get("key_id")
        named = isinstance(hint, str) and _ID.fullmatch(hint)
        return SignatureState(
            "unknown",
            "has a signature that fits none of the project's public keys"
            + (f" (it names the key {hint}, which proves nothing)" if named else "")
            + ": it was made with another key, or the list was changed after signing; "
            f"the signature does not show which of the two. To re-sign it: {_what_next(keys)}",
        )
    if signer.ended(keys.now):
        why = f" ({_one_line(signer.reason)})" if signer.reason else ""
        return SignatureState(
            "ended",
            f"is signed with the key {signer.id}, which ended on {signer.ends_text}{why}. "
            "Its signature no longer counts, also when it was made before that date, "
            f"because the signature does not show when it was made. To re-sign it: "
            f"{_what_next(keys)}",
            signer.id,
            signer.ends.isoformat(),
        )
    return SignatureState(
        "current",
        f"is signed with the current key {signer.id}",
        signer.id,
        signer.ends.isoformat() if signer.ends else None,
    )


# EOF
