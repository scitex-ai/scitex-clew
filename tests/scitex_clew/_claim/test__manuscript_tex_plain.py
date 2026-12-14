#!/usr/bin/env python3
"""``claim_value_format: plain`` through the real export path.

A claim registered with ``metadata={"claim_value_format": "plain"}`` carries
reader text (a sentence as the PDF shows it). The flag must reach the TeX
renderer through :func:`build_manuscript_feed`, so ``clew export-tex`` escapes
the text; without it a ``%`` comments out the closing brace of
``\\@namedef{clew@val@<id>}{...}`` and the manuscript does not compile.
A claim without the flag stays a display-ready LaTeX string, written
verbatim. Real isolated store (no mocks); AAA, one assertion each.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest
import scitex_clew as clew
import scitex_clew._db as _db_module
from click.testing import CliRunner
from scitex_clew._claim._manuscript import build_manuscript_feed
from scitex_clew._claim._manuscript_tex import render_manuscript_tex

#: Every TeX special a sentence can carry.
PLAIN_TEXT = r"10 % of #3 & a_b {x} \y ~z ^w $5"
ESCAPED = (
    r"10 \% of \#3 \& a\_b \{x\} \textbackslash{}y \textasciitilde{}z "
    r"\textasciicircum{}w \$5"
)
LATEX_VALUE = r"$p < 0.05$, \SI{3}{\percent}"


@pytest.fixture(autouse=True)
def isolated_db():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield _db_module.get_db()
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _register(tmp_path):
    """One plain sentence claim and one LaTeX-ready value claim."""
    paper = tmp_path / "paper.tex"
    paper.write_text("x\n")
    clew.add_claim(file_path=str(paper), claim_type="text", claim_id="sent",
                   line_number=1, claim_value=PLAIN_TEXT,
                   metadata={"claim_value_format": "plain"})  # fmt: skip
    clew.add_claim(file_path=str(paper), claim_type="value", claim_id="val",
                   line_number=2, claim_value=LATEX_VALUE)  # fmt: skip


def _entry(feed, claim_id):
    return next(e for e in feed["claims"] if e["claim_id"] == claim_id)


def _export_tex(tmp_path):
    out = clew.export_manuscript_tex(tmp_path / "clew_rendered.tex", verify=False)
    return out.read_text()


class TestFeedCarriesValueFormat:
    def test_plain_claim_entry_says_plain(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        # Act
        entry = _entry(build_manuscript_feed(), "sent")
        # Assert
        assert entry["claim_value_format"] == "plain"

    def test_unflagged_claim_entry_has_no_format(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        # Act
        entry = _entry(build_manuscript_feed(), "val")
        # Assert
        assert entry["claim_value_format"] is None

    def test_metadata_itself_stays_out_of_the_feed(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        # Act
        entry = _entry(build_manuscript_feed(), "sent")
        # Assert
        assert "metadata" not in entry

    def test_claims_json_carries_the_format(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        out = clew.export_manuscript_claims(tmp_path / "claims.json", read_only=False)
        # Act
        entry = _entry(json.loads(out.read_text()), "sent")  # stx-allow: STX-IO006
        # Assert
        assert entry["claim_value_format"] == "plain"


class TestExportTexEscapesPlainText:
    def test_plain_value_is_escaped(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        # Act
        tex = render_manuscript_tex(build_manuscript_feed())
        # Assert
        assert f"\\@namedef{{clew@val@sent}}{{{ESCAPED}}}" in tex

    def test_latex_value_is_verbatim(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        # Act
        tex = render_manuscript_tex(build_manuscript_feed())
        # Assert
        assert f"\\@namedef{{clew@val@val}}{{{LATEX_VALUE}}}" in tex

    def test_export_tex_file_escapes(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        # Act
        tex = _export_tex(tmp_path)
        # Assert
        assert f"\\@namedef{{clew@val@sent}}{{{ESCAPED}}}" in tex

    def test_cli_export_tex_escapes(self, isolated_db, tmp_path):
        # Arrange
        from scitex_clew._cli._main import main

        _register(tmp_path)
        target = tmp_path / "cli" / "clew_rendered.tex"
        # Act
        CliRunner().invoke(main, ["export-tex", "--path", str(target), "--no-verify"])
        # Assert
        assert f"\\@namedef{{clew@val@sent}}{{{ESCAPED}}}" in target.read_text()

    def test_plain_line_has_no_live_comment_char(self, isolated_db, tmp_path):
        # Arrange: a bare % would comment out the closing brace.
        _register(tmp_path)
        tex = _export_tex(tmp_path)
        # Act
        line = next(ln for ln in tex.splitlines() if "clew@val@sent" in ln)
        # Assert
        assert "%" not in line.replace("\\%", "")


_LATEX = shutil.which("pdflatex") or shutil.which("lualatex")


@pytest.mark.skipif(_LATEX is None, reason="no LaTeX engine on this host")
class TestRenderedTexCompiles:
    def test_document_using_both_values_compiles(self, isolated_db, tmp_path):
        # Arrange
        _register(tmp_path)
        _export_tex(tmp_path)
        (tmp_path / "doc.tex").write_text(
            "\\documentclass{article}\\usepackage{xcolor}\\usepackage{siunitx}\n"
            "\\input{clew_rendered.tex}\n\\makeatletter\n\\begin{document}\n"
            "\\@nameuse{clew@val@sent} and \\@nameuse{clew@val@val}\n"
            "\\end{document}\n"
        )
        # Act
        run = subprocess.run(
            [_LATEX, "-interaction=nonstopmode", "-halt-on-error", "doc.tex"],
            cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
        # Assert
        assert run.returncode == 0, run.stdout[-2_000:]


# EOF
