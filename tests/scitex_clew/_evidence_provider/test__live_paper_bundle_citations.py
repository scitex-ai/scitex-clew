#!/usr/bin/env python3
"""export_live_paper_bundle carries the compile's citation verdicts.

scitex-writer writes ``manuscript.pdf-citation-verification.json`` beside the
compiled PDF (per-citation verdicts from scitex-scholar, or "unchecked" when no
check ran); scitex-live-paper reads the bundle's ``citation-verification.json``
to colour each citation mark. Only verdicts written for exactly the bundled
PDF are carried. Real files; no mocks.
"""

from __future__ import annotations

import hashlib
import json

import scitex_clew as clew


def _project(tmp_path, pdf_bytes=b"%PDF-1.4\n% compiled\n"):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "paper").mkdir()
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(pdf_bytes)
    return root, pdf


def _verdicts(pdf, sha=None, citations=None):
    sidecar = pdf.with_name(f"{pdf.name}-citation-verification.json")
    payload = {
        "schema": "scitex-live-paper/citation-verification/v1",
        "pdf_sha256": sha or hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "checker": {"name": "scitex-scholar", "state": "unchecked"},
        "citations": (
            {"smith2020": {"status": "unknown", "match": "unchecked"}}
            if citations is None
            else citations
        ),
    }
    sidecar.write_text(json.dumps(payload))
    return sidecar


def _export(tmp_path, root, pdf):
    return clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )


def test_bundle_carries_the_citation_verdicts_of_its_pdf(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    sidecar = _verdicts(pdf)
    # Act
    _export(tmp_path, root, pdf)
    # Assert
    assert (tmp_path / "b" / "citation-verification.json").read_bytes() == (
        sidecar.read_bytes()
    )


def test_bundle_reports_that_it_carries_citation_verdicts(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _verdicts(pdf)
    # Act
    result = _export(tmp_path, root, pdf)
    # Assert
    assert result["citation_verification"] is True


def test_citation_verdicts_of_another_compile_are_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _verdicts(pdf, sha="0" * 64)
    # Act
    _export(tmp_path, root, pdf)
    # Assert
    assert not (tmp_path / "b" / "citation-verification.json").exists()


def test_citation_verdicts_without_a_citations_map_are_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _verdicts(pdf, citations=["smith2020"])
    # Act
    _export(tmp_path, root, pdf)
    # Assert
    assert not (tmp_path / "b" / "citation-verification.json").exists()


def test_no_citation_sidecar_means_none_in_the_bundle(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    # Act
    result = _export(tmp_path, root, pdf)
    # Assert
    assert result["citation_verification"] is False
