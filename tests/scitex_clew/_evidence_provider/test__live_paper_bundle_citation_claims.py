#!/usr/bin/env python3
"""A bundle's PDF citation marks follow its citation claims.

A Live Paper reader shows each citation in the Citations tab (``claims.json``
``citations``) and as a mark on the PDF (``citation-verification.json``).
When the bundle carries citation claims, the PDF sidecar is written from them,
so a reference is never verified in one view and unverified in the other --
even when the compile left a sidecar from another checker beside the PDF.

Synthetic bib + JSON snapshot resolver, real store (tests/conftest.py), no
mocks. Per PA-307 §3: AAA + one assertion per test.
"""

from __future__ import annotations

import hashlib
import json

import pytest
import scitex_clew as clew
from scitex_clew._citation import SnapshotResolver
from scitex_clew._db._paths import project_root as project_root_cm

BIB = r"""
@article{good2013,
  author = {Kucsko, G.}, title = {Nanometre-scale thermometry in a living cell},
  journal = {Nature}, year = 2013, doi = {10.1038/nature12373},
}
@misc{preprint2101,
  author = {Doe, Jane}, title = {A {Synthetic} Preprint About Widgets},
  year = {2021}, eprint = {2101.00001}, archivePrefix = {arXiv},
}
@misc{nodoi2020, author = {Doe, Jane}, title = {A report without an identifier}, year = {2020}}
@misc{byhand2019, author = {Roe, Rich}, title = {A workshop handout}, year = {2019},
  manually_verified = {Checked against the workshop page}}
"""

SNAPSHOT = {
    "10.1038/nature12373": {
        "title": "Nanometre-scale thermometry in a living cell",
        "authors": ["G. Kucsko"],
        "year": 2013,
    },
    "10.48550/arxiv.2101.00001": {
        "title": "A Synthetic Preprint About Widgets",
        "authors": ["Jane Doe"],
        "year": 2021,
    },
}

KEYS = ["good2013", "preprint2101", "nodoi2020", "byhand2019"]


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "paper").mkdir()
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(b"%PDF-1.4\n% compiled\n")
    bib = root / "paper" / "refs.bib"
    bib.write_text(BIB, encoding="utf-8")
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps(SNAPSHOT), encoding="utf-8")
    # Another checker's sidecar for the same PDF, disagreeing on every key.
    pdf.with_name(f"{pdf.name}-citation-verification.json").write_text(
        json.dumps(
            {
                "schema": "scitex-live-paper/citation-verification/v1",
                "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                "checker": {"name": "another-checker", "state": "checked"},
                "citations": {k: {"status": "stub"} for k in KEYS},
            }
        )
    )
    with project_root_cm(root):
        clew.register_citations(
            KEYS,
            [bib],
            manuscript_file=str(root / "paper" / "manuscript.tex"),
            resolver=SnapshotResolver(snapshot),
        )
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    return tmp_path / "b"


def _sidecar(bundle):
    return json.loads((bundle / "citation-verification.json").read_text())


def test_pdf_marks_and_citations_tab_agree_on_every_key(bundle):
    # Arrange
    tab = json.loads((bundle / "claims.json").read_text())["citations"]
    as_v1 = {"verified": "verified", "exception": "exception"}
    expected = {c["cite_key"]: as_v1.get(c["status"], "unverified") for c in tab}
    # Act
    marks = {k: v["status"] for k, v in _sidecar(bundle)["citations"].items()}
    # Assert
    assert marks == expected


def test_arxiv_only_entry_is_verified_on_the_pdf(bundle):
    # Arrange
    # Act
    verdict = _sidecar(bundle)["citations"]["preprint2101"]
    # Assert
    assert (verdict["status"], verdict["match"]) == ("verified", "doi")


def test_hand_checked_entry_is_an_exception_not_verified(bundle):
    # Arrange
    # Act
    verdict = _sidecar(bundle)["citations"]["byhand2019"]
    # Assert
    assert (verdict["status"], verdict["match"]) == ("exception", "manual")


def test_entry_without_identifier_is_unverified(bundle):
    # Arrange
    # Act
    verdict = _sidecar(bundle)["citations"]["nodoi2020"]
    # Assert
    assert verdict["status"] == "unverified"


def test_sidecar_names_clew_as_its_checker(bundle):
    # Arrange
    # Act
    checker = _sidecar(bundle)["checker"]["name"]
    # Assert
    assert checker == "scitex-clew"


def test_sidecar_is_bound_to_the_bundled_pdf(bundle):
    # Arrange
    digest = hashlib.sha256((bundle / "manuscript.pdf").read_bytes()).hexdigest()
    # Act
    bound = _sidecar(bundle)["pdf_sha256"]
    # Assert
    assert bound == digest


# EOF
