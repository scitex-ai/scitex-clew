#!/usr/bin/env python3
"""export_live_paper_bundle carries the paper's supplementary PDF.

scitex-live-paper (0.5.48 and later) shows a Main / Supplementary switch when
the bundle holds ``supplementary.pdf``, places claims in it from
``supplementary.pdf-anchors.json`` and marks its references from
``supplementary.pdf-citation-verification.json`` (scitex-writer's file names).
A scitex-writer project keeps the compiled supplement at
``02_supplementary/supplementary.pdf`` beside ``01_manuscript/``; the export
finds it there, or takes one explicitly, or leaves it out on request.

Synthetic two-PDF project, real store (tests/conftest.py), no mocks.
AAA, one assertion per test.
"""

from __future__ import annotations

import hashlib
import json
import warnings

import pytest
from click.testing import CliRunner

import scitex_clew as clew
from scitex_clew._citation import SnapshotResolver
from scitex_clew._cli._main import main as cli_main
from scitex_clew._db._paths import project_root as project_root_cm

CITATION_SCHEMA = "scitex-live-paper/citation-verification/v1"


def _writer_project(tmp_path, supplement=True):
    """A project with a scitex-writer tree: main and (optionally) supplement."""
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    manuscript = root / "paper" / "01_manuscript" / "manuscript.pdf"
    manuscript.parent.mkdir(parents=True)
    manuscript.write_bytes(b"%PDF-1.4\n% main text\n")
    supplementary = root / "paper" / "02_supplementary" / "supplementary.pdf"
    if supplement:
        supplementary.parent.mkdir(parents=True)
        supplementary.write_bytes(b"%PDF-1.4\n% supplementary material\n")
    return root, manuscript, supplementary


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _anchors(pdf, sha=None):
    sidecar = pdf.with_name(f"{pdf.name}-anchors.json")
    sidecar.write_text(
        json.dumps(
            {
                "schema": "scitex-writer.pdf-anchors/v1",
                "pdf": pdf.name,
                "pdf_sha256": sha or _sha(pdf),
                "anchors": {
                    "supp_value": {"page": 1, "x": 0.1, "y": 0.2, "w": 0.1, "h": 0.02}
                },
            }
        )
    )
    return sidecar


def _verdicts(pdf, citations, sha=None):
    sidecar = pdf.with_name(f"{pdf.name}-citation-verification.json")
    sidecar.write_text(
        json.dumps(
            {
                "schema": CITATION_SCHEMA,
                "pdf": pdf.name,
                "pdf_sha256": sha or _sha(pdf),
                "checker": {"name": "another-checker", "state": "checked"},
                "citations": citations,
            }
        )
    )
    return sidecar


def _export(tmp_path, root, manuscript, **kwargs):
    return clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=manuscript, project_root=root, **kwargs
    )


# -- finding the supplement ---------------------------------------------------


def test_bundle_carries_the_writer_projects_supplement(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    # Act
    _export(tmp_path, root, manuscript)
    # Assert
    assert (tmp_path / "b" / "supplementary.pdf").read_bytes() == (
        supplementary.read_bytes()
    )


def test_bundle_reports_the_supplement_it_carries(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path)
    # Act
    result = _export(tmp_path, root, manuscript)
    # Assert
    assert result["supplementary"] == "supplementary.pdf"


def test_bundle_without_a_supplement_carries_none(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path, supplement=False)
    # Act
    result = _export(tmp_path, root, manuscript)
    # Assert
    assert (
        result["supplementary"],
        (tmp_path / "b" / "supplementary.pdf").exists(),
    ) == (
        None,
        False,
    )


def test_bundle_carries_an_explicit_supplement(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path, supplement=False)
    elsewhere = root / "build" / "appendix.pdf"
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(b"%PDF-1.4\n% appendix\n")
    # Act
    _export(tmp_path, root, manuscript, supplementary=elsewhere)
    # Assert
    assert (tmp_path / "b" / "supplementary.pdf").read_bytes() == elsewhere.read_bytes()


def test_bundle_leaves_the_supplement_out_on_request(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path)
    # Act
    _export(tmp_path, root, manuscript, supplementary=False)
    # Assert
    assert not (tmp_path / "b" / "supplementary.pdf").exists()


def test_a_missing_explicit_supplement_is_an_error(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path, supplement=False)
    missing = root / "nope.pdf"
    # Act
    call = lambda: _export(tmp_path, root, manuscript, supplementary=missing)
    # Assert
    with pytest.raises(FileNotFoundError):
        call()


def test_a_supplement_that_is_not_a_pdf_is_an_error(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path, supplement=False)
    tex = root / "supplementary.tex"
    tex.write_text("\\documentclass{article}")
    # Act
    call = lambda: _export(tmp_path, root, manuscript, supplementary=tex)
    # Assert
    with pytest.raises(ValueError):
        call()


def test_a_tex_manuscript_gets_no_supplement(tmp_path):
    # Arrange
    root, _, _ = _writer_project(tmp_path)
    tex = root / "paper" / "01_manuscript" / "manuscript.tex"
    tex.write_text("\\documentclass{article}")
    # Act
    result = _export(tmp_path, root, tex)
    # Assert
    assert result["supplementary"] is None


# -- where claims sit in the supplement ---------------------------------------


def test_bundle_carries_the_supplements_claim_positions(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    sidecar = _anchors(supplementary)
    # Act
    _export(tmp_path, root, manuscript)
    # Assert
    assert (tmp_path / "b" / "supplementary.pdf-anchors.json").read_bytes() == (
        sidecar.read_bytes()
    )


def test_bundle_reports_the_supplements_claim_positions(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    _anchors(supplementary)
    # Act
    result = _export(tmp_path, root, manuscript)
    # Assert
    assert result["supplementary_anchors"] is True


def test_claim_positions_of_another_supplement_compile_are_left_out(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    _anchors(supplementary, sha="0" * 64)
    # Act
    _export(tmp_path, root, manuscript)
    # Assert
    assert not (tmp_path / "b" / "supplementary.pdf-anchors.json").exists()


def test_supplement_positions_never_become_the_manuscripts(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    _anchors(supplementary)
    # Act
    _export(tmp_path, root, manuscript)
    # Assert
    assert not (tmp_path / "b" / "pdf-anchors.json").exists()


def test_claim_printed_only_in_the_supplement_is_in_the_bundle(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    _anchors(supplementary)
    data = root / "data" / "table.csv"
    data.parent.mkdir()
    data.write_text("x\n4.2\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # no @stx.session run
        clew.add_claim(
            "paper/02_supplementary/contents/results.tex",
            "value",
            1,
            "4.2",
            claim_id="supp_value",
            source_file="data/table.csv",
            project_root=root,
        )
    # Act
    _export(tmp_path, root, manuscript)
    # Assert
    claims = json.loads((tmp_path / "b" / "claims.json").read_text())["claims"]
    assert [c["claim_id"] for c in claims] == ["supp_value"]


# -- the supplement's references ----------------------------------------------


def test_bundle_carries_the_supplements_citation_verdicts(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    sidecar = _verdicts(supplementary, {"smith2020": {"status": "unknown"}})
    # Act
    _export(tmp_path, root, manuscript, claims=False)
    # Assert
    assert (
        tmp_path / "b" / "supplementary.pdf-citation-verification.json"
    ).read_bytes() == sidecar.read_bytes()


def test_citation_verdicts_of_another_supplement_compile_are_left_out(tmp_path):
    # Arrange
    root, manuscript, supplementary = _writer_project(tmp_path)
    _verdicts(supplementary, {"smith2020": {"status": "unknown"}}, sha="0" * 64)
    # Act
    _export(tmp_path, root, manuscript, claims=False)
    # Assert
    assert not (
        tmp_path / "b" / "supplementary.pdf-citation-verification.json"
    ).exists()


BIB = r"""
@article{good2013,
  author = {Kucsko, G.}, title = {Nanometre-scale thermometry in a living cell},
  journal = {Nature}, year = 2013, doi = {10.1038/nature12373},
}
@misc{nodoi2020, author = {Doe, Jane}, title = {A report without an identifier}, year = {2020}}
"""
SNAPSHOT = {
    "10.1038/nature12373": {
        "title": "Nanometre-scale thermometry in a living cell",
        "authors": ["G. Kucsko"],
        "year": 2013,
    },
}


@pytest.fixture
def cited_supplement(tmp_path):
    """The supplement cites good2013 only; the paper has claims for both keys."""
    root, manuscript, supplementary = _writer_project(tmp_path)
    bib = root / "paper" / "refs.bib"
    bib.write_text(BIB, encoding="utf-8")
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps(SNAPSHOT), encoding="utf-8")
    _verdicts(supplementary, {"good2013": {"status": "stub", "match": "unchecked"}})
    with project_root_cm(root):
        clew.register_citations(
            ["good2013", "nodoi2020"],
            [bib],
            manuscript_file=str(root / "paper" / "01_manuscript" / "manuscript.tex"),
            resolver=SnapshotResolver(snapshot),
        )
    _export(tmp_path, root, manuscript)
    return json.loads(
        (tmp_path / "b" / "supplementary.pdf-citation-verification.json").read_text()
    )


def test_supplement_citation_verdict_follows_the_citation_claim(cited_supplement):
    # Arrange
    citations = cited_supplement["citations"]
    # Act
    verdict = citations["good2013"]
    # Assert
    assert verdict["status"] == "verified"


def test_supplement_citation_verdicts_keep_only_the_supplements_keys(
    cited_supplement,
):
    # Arrange
    citations = cited_supplement["citations"]
    # Act
    keys = sorted(citations)
    # Assert
    assert keys == ["good2013"]


def test_supplement_citation_verdicts_stay_bound_to_the_supplement(
    cited_supplement, tmp_path
):
    # Arrange
    supplement = tmp_path / "b" / "supplementary.pdf"
    # Act
    bound = (cited_supplement["pdf"], cited_supplement["pdf_sha256"])
    # Assert
    assert bound == ("supplementary.pdf", _sha(supplement))


# -- CLI ------------------------------------------------------------------------


def test_cli_carries_an_explicit_supplement(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path, supplement=False)
    appendix = root / "appendix.pdf"
    appendix.write_bytes(b"%PDF-1.4\n% appendix\n")
    # Act
    CliRunner().invoke(
        cli_main,
        [
            "export-live-paper",
            "--manuscript",
            str(manuscript),
            "--supplementary",
            str(appendix),
            "--out",
            str(tmp_path / "b"),
            "--project-root",
            str(root),
            "--no-claims",
        ],
    )
    # Assert
    assert (tmp_path / "b" / "supplementary.pdf").read_bytes() == appendix.read_bytes()


def test_cli_leaves_the_supplement_out_on_request(tmp_path):
    # Arrange
    root, manuscript, _ = _writer_project(tmp_path)
    # Act
    result = CliRunner().invoke(
        cli_main,
        [
            "export-live-paper",
            "--manuscript",
            str(manuscript),
            "--no-supplementary",
            "--out",
            str(tmp_path / "b"),
            "--project-root",
            str(root),
            "--no-claims",
        ],
    )
    # Assert
    assert (result.exit_code, (tmp_path / "b" / "supplementary.pdf").exists()) == (
        0,
        False,
    )


# EOF
