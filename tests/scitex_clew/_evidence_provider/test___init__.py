"""The package surface: the vendored contract schema and the entry point.

The schema is the version-pinned copy of scitex-live-paper's
``evidence-report.schema.json``; scitex-live-paper itself is never imported.
"""

from __future__ import annotations

import hashlib
from importlib.metadata import entry_points

import jsonschema
from scitex_clew._evidence_provider import (
    SCHEMA_ID,
    SCHEMA_PATH,
    SCHEMA_VERSION,
    EvidenceEntry,
    load_schema,
)

# SHA-256 of the master copy: scitex-live-paper's
# src/scitex_live_paper/evidence/evidence-report.schema.json at contract 1.3.0
# (scitex-live-paper 72d5d60). The vendored copy must be byte-identical; a
# drifted copy would validate clew's report against a contract live-paper does
# not publish. Add a new entry only together with a SCHEMA_VERSION bump, hashed
# from the master file of that version.
MASTER_SCHEMA_SHA256 = {
    "1.3.0": "472a2559b4a738c64ecf32436829153544e32cd4e315207eb3247faa257071d0",
    # 1.4.0: scitex-live-paper #161 (adds graph.rendering, and releases the
    # evidence_relation / author_registered fields #146 had added under 1.3.0).
    "1.4.0": "efeea80766bea56551982dee8c14761ee229735af253769d9cf01bed3c9d0a8d",
    # 1.5.0: the top-level graphs map and the claim graph's ref form. Written
    # on clew's side first (the adapter lives here); live-paper's master is
    # this file, copied verbatim.
    "1.5.0": "5cc29860b8ca083d8bbf82385dbe5c186eee13a47027cbe7502bf6b5a9a4641f",
    # 1.6.0: claim-to-claim supports (several claim nodes, supports edges
    # between them, an optional per-node state). Written on clew's side first,
    # like 1.5.0; live-paper's master is this file, copied verbatim. Re-pinned
    # before live-paper published it: the graphs description gave a provider's
    # own example ("clew: ...") in a provider-neutral contract; now "e.g.".
    "1.6.0": "6061fcf05129d2f697b69fb80be9447af99a91df629628c907431a63c00fdda4",
    # 1.7.0: a claim's declared_exception (steps declared by hand, not re-run).
    # Written on live-paper's side; this file is its master, copied verbatim.
    "1.7.0": "846ca6b723dba561bb40a0ba2ed5c673d03e899761d3862ce03a98521fb02660",
}


def test_vendored_schema_is_a_valid_draft_2020_12_schema():
    # Arrange
    schema = load_schema()
    # Act
    meta = jsonschema.Draft202012Validator(jsonschema.Draft202012Validator.META_SCHEMA)
    errors = [e.message for e in meta.iter_errors(schema)]
    # Assert
    assert errors == []


def test_vendored_schema_is_the_pinned_contract_version():
    # Arrange
    schema = load_schema()
    # Act
    pinned = (schema["properties"]["schema"]["const"], schema["$id"])
    # Assert
    assert pinned == (
        SCHEMA_ID,
        f"https://scitex.ai/schemas/scitex-live-paper/evidence-report/{SCHEMA_VERSION}",
    )


def test_vendored_schema_is_byte_identical_to_the_live_paper_master():
    # Arrange
    expected = MASTER_SCHEMA_SHA256[SCHEMA_VERSION]
    # Act
    actual = hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()
    # Assert
    assert actual == expected


def test_entry_point_is_discoverable_on_the_evidence_port():
    # Arrange
    group = entry_points(group="scitex.livepaper.renderers")
    # Act
    found = [(ep.load().port, ep.load().name) for ep in group if ep.name == "clew"]
    # Assert
    assert found == [("evidence", "clew")]


def test_entry_point_adapter_implements_the_port():
    # Arrange
    adapter = EvidenceEntry.adapter
    # Act
    methods = [
        callable(getattr(adapter, m, None))
        for m in ("evidence_report", "evidence_graph")
    ]
    # Assert
    assert methods == [True, True]
