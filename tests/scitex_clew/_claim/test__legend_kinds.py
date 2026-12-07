#!/usr/bin/env python3
"""A sentence claim is its own kind: linked to its evidence by the author.

Its wording and its author mark are defined once in ``_legend`` and reach
every surface: the ``legend.kinds`` block of ``claims.json`` and the
manuscript's ``clew_rendered.tex``.
"""

from __future__ import annotations

import base64
import hashlib
import json

from scitex_clew._claim._legend import (
    AUTHOR_ICON_CREDIT,
    AUTHOR_ICON_PDF,
    AUTHOR_ICON_SVG,
    KIND_SENTENCE,
    claim_kind,
    legend_kinds,
)
from scitex_clew._claim._manuscript_tex import render_manuscript_tex

SENTENCE = {
    "claim_id": "key-finding",
    "claim_type": "value",
    "status": "verified",
    "claim_value": "x",
    "kind": "sentence",
}
VALUE = {
    "claim_id": "n_runs",
    "claim_type": "value",
    "status": "verified",
    "claim_value": "3",
}


class TestLegendKinds:
    def test_sentence_block_has_the_contract_keys(self):
        # Arrange
        # Act
        block = legend_kinds()["sentence"]
        # Assert
        assert set(block) == {"kind", "label", "meaning", "line", "icon", "icon_credit"}

    def test_sentence_label_and_line_wording(self):
        # Arrange
        # Act
        block = legend_kinds()["sentence"]
        # Assert
        assert (block["label"], block["line"]) == (
            "Sentence · author's responsibility",
            "sentence — linked to its evidence by the author; the author is responsible.",
        )

    def test_icon_is_the_vendored_author_svg(self):
        # Arrange
        uri = legend_kinds()["sentence"]["icon"]
        # Act
        raw = base64.b64decode(uri.split(",", 1)[1])
        # Assert
        assert raw == AUTHOR_ICON_SVG.read_bytes()

    def test_icon_keeps_its_licence_credit(self):
        # Arrange
        # Act
        svg = AUTHOR_ICON_SVG.read_text()
        # Assert
        assert "Font Awesome Free" in svg and "CC BY 4.0" in AUTHOR_ICON_CREDIT

    def test_author_pdf_was_converted_from_the_current_svg(self):
        # Arrange
        sidecar = json.loads(
            AUTHOR_ICON_PDF.with_name(AUTHOR_ICON_PDF.name + ".source.json").read_text()
        )
        # Act
        current = hashlib.sha256(AUTHOR_ICON_SVG.read_bytes()).hexdigest()
        # Assert
        assert sidecar["source_sha256"] == current

    def test_author_pdf_is_a_pdf(self):
        # Arrange
        # Act
        head = AUTHOR_ICON_PDF.read_bytes()[:5]
        # Assert
        assert head == b"%PDF-"


class TestClaimKind:
    def test_writer_sentence_is_a_sentence(self):
        # Arrange
        # Act
        kind = claim_kind("text", {"type": "sentence"})
        # Assert
        assert kind == KIND_SENTENCE

    def test_plain_text_claim_is_a_sentence(self):
        # Arrange
        # Act
        kind = claim_kind("text", None)
        # Assert
        assert kind == KIND_SENTENCE

    def test_writer_citation_stored_as_text_is_not_a_sentence(self):
        # Arrange
        # Act
        kind = claim_kind("text", {"type": "citation"})
        # Assert
        assert kind is None

    def test_value_is_not_a_sentence(self):
        # Arrange
        # Act
        kind = claim_kind("value", {"type": "value"})
        # Assert
        assert kind is None


class TestTexSentenceMarks:
    def test_sentence_claim_is_tagged_as_sentence(self):
        # Arrange
        # Act
        tex = render_manuscript_tex(
            {"claims": [SENTENCE, VALUE]}, author_icon_file="author.pdf"
        )
        # Assert
        assert "\\@namedef{clew@kind@keyfinding}{sentence}" in tex

    def test_value_claim_is_not_tagged(self):
        # Arrange
        # Act
        tex = render_manuscript_tex(
            {"claims": [SENTENCE, VALUE]}, author_icon_file="author.pdf"
        )
        # Assert
        assert "clew@kind@nruns" not in tex

    def test_author_icon_file_is_named(self):
        # Arrange
        # Act
        tex = render_manuscript_tex(
            {"claims": [SENTENCE]}, author_icon_file="author.pdf"
        )
        # Assert
        assert "\\def\\clewAuthorIcon{author.pdf}" in tex

    def test_author_mark_macro_is_defined(self):
        # Arrange
        # Act
        tex = render_manuscript_tex(
            {"claims": [SENTENCE]}, author_icon_file="author.pdf"
        )
        # Assert
        assert "\\def\\clewAuthorMark{\\begingroup" in tex

    def test_sentence_line_uses_legend_wording(self):
        # Arrange
        # Act
        tex = render_manuscript_tex(
            {"claims": [SENTENCE]}, author_icon_file="author.pdf"
        )
        # Assert
        assert "\\def\\clewSentenceLine{sentence --- linked to its evidence" in tex

    def test_explainer_ends_with_the_sentence_line(self):
        # Arrange
        # Act
        tex = render_manuscript_tex(
            {"claims": [SENTENCE]}, author_icon_file="author.pdf"
        )
        # Assert
        assert "\\clewAuthorMark\\clewSentenceLine}" in tex

    def test_no_sentences_no_sentence_macros(self):
        # Arrange
        # Act
        tex = render_manuscript_tex({"claims": [VALUE]}, author_icon_file="author.pdf")
        # Assert
        assert "clewAuthor" not in tex and "clewSentenceLine" not in tex

    def test_without_icon_the_mark_draws_nothing(self):
        # Arrange
        # Act
        tex = render_manuscript_tex({"claims": [SENTENCE]})
        # Assert
        assert "\\def\\clewAuthorMark{}" in tex and "clewAuthorIcon" not in tex


# EOF
