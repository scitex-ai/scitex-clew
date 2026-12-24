#!/usr/bin/env python3
"""No path of the building machine in a Live Paper bundle.

The last step of an export: every JSON file of the bundle is read once more
and each absolute path in it is renamed.

* Inside the project: the path relative to the project root.
* Outside it: ``<external>/<file name>``. The field that says so
  (``external`` on a graph node, a ``source`` or a ``location``;
  ``<field>_external`` in ``claims.json``) was set when the entry was built.

In ``claims.json`` the outside name starts with ``/``: Live Paper looks for a
relative ``source_file`` in the project and would call this one missing, while
it leaves an absolute one unchecked, as it always did.

This covers the path fields, the prose around them (reasons, details, failure
notes, drawings) and what an author put into a claim's ``metadata``. Node ids
and edges are not touched, so two outside files of the same name stay two
nodes. The store and the evidence report outside a bundle keep the full path.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .._exchange._relpaths import (
    external_name,
    is_host_path,
    portable_path,
    text_without_host_paths,
)

__all__ = ["without_machine_paths"]

#: Fields that hold one path and nothing else.
_PATH_FIELD = re.compile(r"(?:^|_)(?:file|path|root|dir|cwd|label)$")
#: A place INSIDE a file (``/home/auc`` is a JSON pointer there, not a path).
_PLACES = frozenset({"pointer"})
#: A quoted path may hold spaces.
_QUOTED = re.compile(r"(['\"])(/[^'\"\n]+)\1")
_MARKUP_TEXT = re.compile(r"(?<=>)[^<>]+(?=<)")
_NOTE = "a file outside the project root is named /<external>/<file name> and carries <field>_external: true"


def _paths(node, found: set[str]) -> None:
    """The absolute paths standing alone in a path field, collected first: a
    path with a space in it is recognised in prose only when it is known."""
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, str) and _PATH_FIELD.search(key):
                if value.startswith("/") and "\n" not in value and is_host_path(value):
                    found.add(value)
            else:
                _paths(value, found)
    elif isinstance(node, list):
        for value in node:
            _paths(value, found)


class _Renamer:
    def __init__(self, root: Path, known: set[str]):
        self.root = root
        self.names = {p: self._name(p) for p in known}
        # Longest first: a folder must not cut the path of a file in it.
        self.known = sorted(known, key=len, reverse=True)

    def _name(self, path: str) -> str:
        rel, external = portable_path(path, self.root)
        return external_name(path, None, self.root) if external else rel

    def text(self, value: str) -> str:
        if "/" not in value:
            return value
        if value in self.names:
            return self.names[value]
        for path in self.known:
            if path in value:
                value = re.sub(
                    rf"{re.escape(path)}(?![\w/.-]*\w)",
                    lambda _m, name=self.names[path]: name,
                    value,
                )
        if value.lstrip().startswith("<svg"):  # ``</g>`` is no path
            return _MARKUP_TEXT.sub(lambda m: self._prose(m.group(0)), value)
        return self._prose(value)

    def _prose(self, value: str) -> str:
        value = _QUOTED.sub(
            lambda m: m[1] + self._name(m[2]) + m[1] if is_host_path(m[2]) else m[0],
            value,
        )
        return text_without_host_paths(value, self.root) or value

    def rename(self, node):
        if isinstance(node, str):
            return self.text(node)
        if isinstance(node, list):
            return [self.rename(value) for value in node]
        if isinstance(node, dict):
            out: dict = {}
            for key, value in node.items():
                name, n = self.text(key), 1
                while name in out:  # two outside files of one name
                    n += 1
                    name = f"{self.text(key)} ({n})"
                out[name] = value if key in _PLACES else self.rename(value)
                # The "/" can go once Live Paper reads ``source_file_external``.
                if node.get(f"{key}_external") is True and value != out[name]:
                    out[name] = f"/{out[name]}"
            return out
        return node


def without_machine_paths(bundle: Path, root: Path) -> None:
    """Rename the machine's paths in every JSON file under ``bundle``."""
    root = Path(root).resolve()
    payloads = {}
    known: set[str] = set()
    for path in sorted(bundle.rglob("*.json")):
        try:
            payloads[path] = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        _paths(payloads[path], known)
    renamer = _Renamer(root, known)
    for path, payload in payloads.items():
        renamed = renamer.rename(payload)
        if isinstance(renamed, dict) and isinstance(renamed.get("paths"), dict):
            if "external" in renamed["paths"]:
                renamed["paths"]["external"] = _NOTE
        if renamed != payload:
            path.write_text(
                json.dumps(renamed, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )


# EOF
