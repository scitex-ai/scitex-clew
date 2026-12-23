#!/usr/bin/env python3
"""Tests for the manuscript provenance marks (``clew export-tex``).

``export_manuscript_tex`` re-verifies the claims and writes the TeX include
scitex-writer's ``clew_presentation.tex`` renders: palette, counts, the
reader's explanation (``\\clewExplainerBody``) and per-claim value / colour /
status / source. Real isolated store (no mocks); AAA, one assertion each.
"""

from __future__ import annotations

import os

import pytest
import scitex_clew as clew
import scitex_clew._db as _db_module
from click.testing import CliRunner
from scitex_clew._claim._manuscript_tex import (
    EXPLAINER_BODY,
    render_manuscript_tex,
    sanitize_claim_id,
)
from scitex_clew._hash import hash_file


@pytest.fixture(autouse=True)
def isolated_db():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield _db_module.get_db()
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _tracked_source(db, tmp_path, name, text):
    """A source file produced by a recorded run (so it verifies)."""
    src = tmp_path / name
    src.write_text(text)
    sid = f"2026Y-12M-07D-00h00m00s_{name.replace('.', '')}-main"
    db.add_run(sid, str(tmp_path / "analysis.py"))
    db.add_file_hash(sid, str(src.resolve()), hash_file(src), "output")
    db.finish_run(sid, status="success")
    return src


def _three_claims(db, tmp_path):
    """Two claims on unchanged sources, one whose source changed after binding."""
    paper = tmp_path / "paper.tex"
    paper.write_text("x\n")
    acc = _tracked_source(db, tmp_path, "acc.json", '{"acc": 0.94}\n')
    n = _tracked_source(db, tmp_path, "n.json", '{"n": 15}\n')
    auc = _tracked_source(db, tmp_path, "auc.json", '{"auc": 0.81}\n')
    clew.add_claim(file_path=str(paper), claim_type="value", claim_id="acc",
                   claim_value="0.94", source_file=str(acc))  # fmt: skip
    clew.add_claim(file_path=str(paper), claim_type="value", claim_id="n_patients",
                   claim_value="15", source_file=str(n))  # fmt: skip
    clew.add_claim(file_path=str(paper), claim_type="value", claim_id="auc",
                   claim_value="0.81", source_file=str(auc))  # fmt: skip
    auc.write_text('{"auc": 0.77}\n')  # drifted after the claim was bound


def _export(tmp_path, **kwargs):
    out = clew.export_manuscript_tex(tmp_path / "clew_rendered.tex", **kwargs)
    return out.read_text()


class TestExportManuscriptTex:
    def test_counts_reflect_verification(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path)
        # Assert
        assert "\\def\\clew@total{3}" in tex and "\\def\\clew@verified{2}" in tex

    def test_drifted_claim_is_failed(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path)
        # Assert
        assert "\\@namedef{clew@status@auc}{failed}" in tex

    def test_export_places_clews_mark_beside_the_file(self, isolated_db, tmp_path):
        # Arrange
        from scitex_clew._claim._legend import ICON_PDF

        _three_claims(isolated_db, tmp_path)
        # Act
        _export(tmp_path)
        # Assert
        assert (tmp_path / "clew.pdf").read_bytes() == ICON_PDF.read_bytes()

    def test_export_names_the_placed_mark(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path)
        # Assert
        assert "\\def\\clewAttributionIcon{clew.pdf}" in tex

    def test_not_all_verified_flag(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path)
        # Assert
        assert "\\def\\clew@allverified{0}" in tex

    def test_explainer_body_is_supplied(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path)
        # Assert
        assert f"\\def\\clewExplainerBody{{{EXPLAINER_BODY}}}" in tex

    def test_claim_id_is_sanitized(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path)
        # Assert
        assert "\\@namedef{clew@val@npatients}{15}" in tex

    def test_no_verify_keeps_registered_status(self, isolated_db, tmp_path):
        # Arrange
        _three_claims(isolated_db, tmp_path)
        # Act
        tex = _export(tmp_path, verify=False)
        # Assert -- never verified: the amber bucket, not green
        assert "\\def\\clew@verified{0}" in tex

    def test_default_path_is_project_00_shared(self, isolated_db, tmp_path):
        # Arrange
        (tmp_path / ".git").mkdir()
        cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            # Act
            out = clew.export_manuscript_tex(verify=False)
        finally:
            os.chdir(cwd)
        # Assert
        assert out == (tmp_path / "00_shared" / "clew_rendered.tex").resolve()


def _two_claims_one_citation(tmp_path):
    """A manuscript with two value claims and one cited reference."""
    paper = tmp_path / "paper.tex"
    paper.write_text("x\n")
    clew.add_claim(file_path=str(paper), claim_type="value", claim_id="acc",
                   line_number=1, claim_value="0.94")  # fmt: skip
    clew.add_claim(file_path=str(paper), claim_type="value", claim_id="n",
                   line_number=2, claim_value="15")  # fmt: skip
    clew.add_citation("Smith2020", doi="10.1/example")


class TestCitationsAreNotClaims:
    def test_total_counts_claims_only(self, isolated_db, tmp_path):
        # Arrange
        _two_claims_one_citation(tmp_path)
        # Act
        tex = _export(tmp_path, verify=False)
        # Assert
        assert "\\def\\clew@total{2}" in tex

    def test_citations_get_their_own_count(self, isolated_db, tmp_path):
        # Arrange
        _two_claims_one_citation(tmp_path)
        # Act
        tex = _export(tmp_path, verify=False)
        # Assert
        assert "\\def\\clew@citations{1}" in tex

    def test_total_matches_claims_json_count(self, isolated_db, tmp_path):
        # Arrange
        import json

        _two_claims_one_citation(tmp_path)
        tex = _export(tmp_path, verify=False)
        out = clew.export_claims_json(tmp_path / "claims.json", read_only=False)
        claims_count = json.loads(out.read_text())["claims_count"]
        # Act
        line = f"\\def\\clew@total{{{claims_count}}}"
        # Assert
        assert line in tex

    def test_render_fallback_skips_citation_entries(self):
        # Arrange -- a feed without attestation counts
        feed = {"claims": [
            {"claim_id": "a", "claim_type": "value", "status": "verified"},
            {"claim_id": "Smith2020", "claim_type": "citation", "status": "verified"},
        ]}  # fmt: skip
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\def\\clew@total{1}" in tex


class TestRenderManuscriptTex:
    def test_explainer_states_provenance_not_correctness(self):
        # Arrange
        # Act
        # Assert
        assert "does not show that the analysis" in EXPLAINER_BODY

    def test_explainer_says_what_a_mark_on_a_sentence_means(self):
        # Arrange
        promise = "not that the sentence is true"
        # Act
        text = EXPLAINER_BODY
        # Assert
        assert promise in text

    def test_external_source_shows_file_name_only(self):
        # Arrange
        feed = {"claims": [{"claim_id": "a", "status": "verified", "claim_value": "1",
                            "link": "/hpc/run/out.csv", "source_file": "/hpc/run/out.csv",
                            "source_file_external": True}]}  # fmt: skip
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\@namedef{clew@link@a}{external: out.csv}" in tex

    def test_link_is_latex_escaped(self):
        # Arrange
        feed = {"claims": [{"claim_id": "a", "status": "verified", "claim_value": "1",
                            "link": "results/my_file%1.csv"}]}  # fmt: skip
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "results/my\\_file\\%1.csv" in tex

    def test_plain_text_value_is_latex_escaped(self):
        # Arrange: a sentence claim whose claim_value is reader text.
        feed = {"claims": [{"claim_id": "s", "status": "verified",
                            "claim_value": "25% of runs_a failed (Fig. 2B)",
                            "metadata": {"claim_value_format": "plain"}}]}  # fmt: skip
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\@namedef{clew@val@s}{25\\% of runs\\_a failed (Fig. 2B)}" in tex

    def test_latex_ready_value_is_written_verbatim(self):
        # Arrange
        feed = {"claims": [{"claim_id": "v", "status": "verified",
                            "claim_value": "$0.96$"}]}  # fmt: skip
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\@namedef{clew@val@v}{$0.96$}" in tex

    def test_writer_envelope_shows_display_value(self):
        # Arrange
        value = '{"schema": "scitex-writer-claim/1", "display": "$p<0.05$"}'
        feed = {
            "claims": [{"claim_id": "a", "status": "suspect", "claim_value": value}]
        }
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\@namedef{clew@val@a}{$p<0.05$}" in tex

    def test_failed_bucket_uses_writer_red_name(self):
        # Arrange
        feed = {"palette": {"failed": "cf222e"}, "claims": []}
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\definecolor{clewUnverified}{HTML}{CF222E}" in tex

    def test_sanitize_matches_writer_transform(self):
        # Arrange
        # Act
        # Assert
        assert sanitize_claim_id("fig-2/auc_v1.0") == "fig2aucv10"


class TestExportTexCli:
    def test_cli_writes_file(self, isolated_db, tmp_path):
        # Arrange
        from scitex_clew._cli._main import main

        target = tmp_path / "out" / "clew_rendered.tex"
        # Act
        CliRunner().invoke(main, ["export-tex", "--path", str(target), "--no-verify"])
        # Assert
        assert target.read_text().startswith("%% AUTO-GENERATED by scitex-clew")


def test_exceptions_are_counted_apart_from_open_claims():
    # Arrange
    from scitex_clew._claim._manuscript_tex import render_manuscript_tex

    states = ("verified", "exception", "exception", "suspect")
    feed = {
        "claims": [
            {"claim_id": f"c{i}", "claim_type": "value", "claim_value": "1", "status": state}
            for i, state in enumerate(states)
        ]
    }
    # Act
    tex = render_manuscript_tex(feed)
    # Assert
    assert "\\def\\clew@verified{1}\n\\def\\clew@exceptions{2}\n" in tex
