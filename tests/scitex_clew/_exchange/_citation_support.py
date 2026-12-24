"""Real in-process DOI resolvers and a hand-written bundle for the re-check tests.

No network and no mocks: :class:`Registry` implements the resolver interface
(``name``, ``lookup(doi)``) over an in-memory registry whose records can be
removed or changed between export and rerun, as a real DOI database's can.
:class:`Unreachable` raises the interface's own "cannot answer" error, and
:class:`Crashing` fails with an arbitrary error.
"""

from __future__ import annotations

import copy

from scitex_clew._citation import ResolverUnavailable
from scitex_clew._exchange import sha256_file, write_bundle

GOOD = {
    "doi": "10.1038/nature12373",
    "title": "Nanometre-scale thermometry in a living cell",
    "authors": ["G. Kucsko", "P. C. Maurer"],
    "year": 2013,
    "journal": "Nature",
}
GONE = {
    "doi": "10.1000/removed.2001",
    "title": "A paper later withdrawn from the registry",
    "authors": ["A. Author"],
    "year": 2001,
    "journal": "J. Gone",
}
EDITED = {
    "doi": "10.1000/edited.2002",
    "title": "The original title of this work",
    "authors": ["B. Writer"],
    "year": 2002,
    "journal": "J. Edit",
}
MOVED = {
    "doi": "10.1000/moved.2003",
    "title": "A record that now answers for another DOI",
    "authors": ["C. Mover"],
    "year": 2003,
    "journal": "J. Move",
}


class Registry:
    """An in-memory DOI registry implementing the resolver interface."""

    def __init__(self, records, name="test-registry", version="2026.12", date=None):
        self.name, self.version, self.date = name, version, date
        self.records = {r["doi"]: copy.deepcopy(r) for r in records}
        self.asked: list[str] = []

    def lookup(self, doi):
        self.asked.append(doi)
        record = self.records.get(doi)
        return copy.deepcopy(record) if record is not None else None


class Unreachable:
    name = "unreachable-registry"

    def lookup(self, doi):
        raise ResolverUnavailable("connection refused")


class Crashing:
    name = "crashing-registry"

    def lookup(self, doi):
        raise RuntimeError("database file is corrupt")


def _cited(key, record, outcome="matched", group="verified", reason=None):
    return {
        "cite_key": key,
        "doi": record["doi"] if record else None,
        "outcome": outcome,
        "group": group,
        "reason": reason,
        "checked_at": "2026-12-01T00:00:00+00:00" if record else None,
        "resolver": "test-registry" if record else None,
        "source": copy.deepcopy(record) if record else None,
    }


#: The bundle's citations, as exported while every record was in the registry.
CITATIONS = [
    _cited("good2013", GOOD),
    _cited("gone2001", GONE),
    _cited("edited2002", EDITED),
    _cited("moved2003", MOVED),
    _cited("handbook1999", None, "manual", "exception",
           "Verified by hand: checked against the publisher's catalogue page"),
    _cited("report2020", None, "no_doi", "suspect", "The entry has no DOI."),
]  # fmt: skip


def registry_after_changes() -> Registry:
    """The registry at rerun time: one removed, one edited, one moved."""
    edited = {**EDITED, "title": "A completely different study of other things"}
    registry = Registry([GOOD, edited])
    # The moved DOI now answers with another work's record.
    registry.records[MOVED["doi"]] = {**MOVED, "doi": "10.1000/somewhere.else"}
    return registry


def write_project(root, *, version="1.1.0", citations=None):
    """A checkout with one recorded run and its (unsigned) bundle; returns its path."""
    (root / "out").mkdir(parents=True)
    (root / "run.py").write_text(
        "import pathlib\npathlib.Path('out/r.txt').write_text('1\\n')\n"
    )
    (root / "out" / "r.txt").write_text("1\n")
    doc = {
        "schema": "scitex-clew.evidence-bundle",
        "schema_version": version,
        "exported_at": "2026-12-01T00:00:00+00:00",
        "clew_version": "test",
        "project": {"project_id": "clew-test", "root_name": root.name},
        "runs": [{
            "run_id": "R1", "script": "run.py", "argv": ["run.py"],
            "interpreter": {"name": "python", "version": "3.12"}, "cwd": ".",
            "inputs": {}, "outputs": {"out/r.txt": sha256_file(root / "out" / "r.txt")},
            "external_inputs": [], "status": "success",
            "started_at": "2026-12-01T00:00:00", "finished_at": "2026-12-01T00:00:01",
        }],
        "edges": [],
        "claims": [],
    }  # fmt: skip
    if citations is not None:
        doc["citations"] = citations
    path = root / ".scitex" / "clew" / "evidence-bundle.json"
    write_bundle(doc, path)
    return path


# EOF
