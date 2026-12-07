#!/usr/bin/env python3
"""Checks for offline-run manifests: header fields, stated counts, times, YAML.

Split out of :mod:`._manifest` (which keeps the data model and the CSV
reader). Every function here raises
:class:`~scitex_clew._offline._manifest.OfflineManifestError` on a malformed
or inconsistent manifest.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_KINDS = ("input", "output")


class OfflineManifestError(ValueError):
    """The manifest or its file list is malformed or inconsistent."""


def _plain(value: Any) -> Any:
    """YAML timestamps (unquoted ISO times) as ISO strings: the header is stored as JSON."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, date):  # a datetime is a date
        return value.isoformat()
    return value


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "dirty"}
    return bool(value)


def to_local_iso(value: Any) -> str | None:
    """Epoch seconds or ISO 8601 -> naive local ISO (how Clew stores times).

    Clew compares record times as naive local datetimes, so an aware time is
    converted to local time and its offset dropped. Empty -> None.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            return datetime.fromtimestamp(float(text)).isoformat()
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise OfflineManifestError(f"unreadable time {value!r}") from exc
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.isoformat()


def _load_yaml(path: Path) -> dict[str, Any]:
    import yaml

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise OfflineManifestError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise OfflineManifestError(f"{path}: top level must be a mapping")
    return _plain(data)


def _sha256(value: Any, where: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not _HEX64.match(text):
        raise OfflineManifestError(
            f"{where}: sha256 must be 64 hex characters, got {text!r}"
        )
    return text.lower()


def _check_header(header: dict[str, Any], where: Path) -> None:
    if not str(header.get("step") or "").strip():
        raise OfflineManifestError(f"{where}: 'step' is required")
    if not str(header.get("reason") or "").strip():
        raise OfflineManifestError(
            f"{where}: 'reason' is required — say why this step cannot be re-run "
            "where the claims are verified"
        )
    strictness = header.get("strictness")
    if strictness not in (None, "", "exception"):
        raise OfflineManifestError(
            f"{where}: strictness {strictness!r} is not supported; an offline run "
            "is always recorded as 'exception'"
        )
    code = header.get("code")
    if code is not None and not isinstance(code, dict):
        raise OfflineManifestError(f"{where}: 'code' must be a mapping")
    if code and code.get("script_sha256") is not None:
        _sha256(code.get("script_sha256"), f"{where}: code.script_sha256")
    config = header.get("config")
    if config is not None and not isinstance(config, list):
        raise OfflineManifestError(
            f"{where}: 'config' must be a list of {{path, sha256}}"
        )


def _check_counts(
    header: dict[str, Any], rows: dict[str, int], where: Path
) -> list[str]:
    """The counts the header states must match the file list.

    The guard against a truncated or partially copied ``files.csv``: a short
    list would otherwise be recorded as if it were the whole run. A
    ``counts`` block (``[{role_kind: "pac_db/output", n: 9250}, ...]``) is
    authoritative and checked exactly; with it present, a disagreeing legacy
    ``n_<x>`` field is returned as a warning instead of refused. ``n_<role>``
    counts every listed row of that role, non-provenance rows included.
    """
    warnings: list[str] = []
    block = header.get("counts")
    if block is not None:
        if not isinstance(block, list):
            raise OfflineManifestError(f"{where}: 'counts' must be a list of {{role_kind, n}}")
        for i, entry in enumerate(block):
            if not isinstance(entry, dict) or "role_kind" not in entry or "n" not in entry:
                raise OfflineManifestError(f"{where}: counts[{i}] needs role_kind and n")
            stated, actual = int(entry["n"]), rows.get(str(entry["role_kind"]), 0)
            if stated != actual:
                raise OfflineManifestError(
                    f"{where}: counts {entry['role_kind']}={stated} but files.csv lists "
                    f"{actual} — the file list is incomplete or the manifest is stale"
                )
    counts: dict[str, int] = {"input": 0, "output": 0}
    for key, n in rows.items():
        role, _, kind = key.rpartition("/")
        counts[role] = counts.get(role, 0) + n
        if kind in counts and kind in _KINDS:
            counts[kind] += n
    aliases = {"inputs": "input", "outputs": "output"}
    for key, value in header.items():
        if not (isinstance(key, str) and key.startswith("n_")):
            continue
        name = key[2:]
        if name == "files":
            actual = counts["input"] + counts["output"]
        else:
            name = aliases.get(name, name)
            if name not in counts:
                continue  # a count of something not listed per file
            actual = counts[name]
        try:
            stated = int(value)
        except (TypeError, ValueError):
            continue
        if stated != actual:
            message = (
                f"{where}: {key}={stated} but files.csv lists {actual} — "
                "the file list is incomplete or the manifest is stale"
            )
            if block is not None:
                warnings.append(f"{message} (legacy field; the counts block holds)")
            else:
                raise OfflineManifestError(message)
    return warnings


def _missing_inputs(header: dict[str, Any], manifest: Path) -> list[str]:
    """``missing_inputs`` from the header, else ``missing_inputs.txt`` beside it."""
    listed = header.get("missing_inputs")
    if isinstance(listed, list):
        return [str(p) for p in listed]
    text_file = manifest.parent / "missing_inputs.txt"
    if not text_file.is_file():
        return []
    out = []
    for line in text_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line.split(":", 1)[1].strip() if line.lower().startswith("missing:") else line)
    return out


__all__ = [
    "OfflineManifestError",
    "to_local_iso",
]

# EOF
