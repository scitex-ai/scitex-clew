#!/usr/bin/env python3
"""The reader's status legend is defined once and every surface uses it."""

from __future__ import annotations

import hashlib
import json

from scitex_clew._claim._legend import (
    ATTRIBUTION_BASE,
    ICON_PDF,
    ICON_SVG,
    icon_data_uri,
    PROJECT_URL,
    STATUS_MEANINGS,
    STATUS_ORDER,
    attribution_text,
    legend_attribution,
    legend_line,
    legend_statuses,
)
from scitex_clew._claim._manuscript_tex import render_manuscript_tex
from scitex_clew._claim._model import _DISPLAY_GROUPS, _DISPLAY_PALETTE


class TestLegendDefinition:
    def test_covers_every_display_bucket(self):
        # Arrange
        buckets = set(_DISPLAY_GROUPS.values())
        # Act
        defined = set(STATUS_MEANINGS)
        # Assert
        assert defined == buckets

    def test_order_lists_each_bucket_once(self):
        # Arrange
        # Act
        # Assert
        assert sorted(STATUS_ORDER) == sorted(STATUS_MEANINGS)

    def test_meanings_are_one_short_line(self):
        # Arrange
        # Act
        longest = max(len(m) for m in STATUS_MEANINGS.values())
        # Assert -- one line in a PDF bullet and in a reader's Key row
        assert longest <= 64 and not any("\n" in m for m in STATUS_MEANINGS.values())

    def test_exception_is_not_described_as_a_failed_check(self):
        # Arrange -- an exception claim PASSED verification (_resolve_status)
        meaning = STATUS_MEANINGS["exception"]
        # Act
        # Assert
        assert meaning.startswith("matches its source")

    def test_verified_claims_provenance_not_correctness(self):
        # Arrange -- the manuscript explainer says a mark "does not show that
        # the analysis behind it is correct"; the verified line must agree
        meaning = STATUS_MEANINGS["verified"].lower()
        # Act
        overclaims = [w for w in ("checks out", "correct", "valid", "true") if w in meaning]
        # Assert
        assert overclaims == [] and meaning.startswith("matches its source")

    def test_legend_line_joins_status_and_meaning(self):
        # Arrange
        # Act
        line = legend_line("failed")
        # Assert
        assert line == "failed — " + STATUS_MEANINGS["failed"]


class TestLegendStatuses:
    def test_label_is_the_one_line_form(self):
        # Arrange
        # Act
        entries = legend_statuses(_DISPLAY_PALETTE)
        # Assert
        assert [e["label"] for e in entries] == [legend_line(s) for s in STATUS_ORDER]

    def test_meaning_field_carries_the_plain_line(self):
        # Arrange
        # Act
        entries = legend_statuses(_DISPLAY_PALETTE)
        # Assert
        assert {e["status"]: e["meaning"] for e in entries} == STATUS_MEANINGS

    def test_colours_come_from_the_palette(self):
        # Arrange
        # Act
        entries = legend_statuses(_DISPLAY_PALETTE)
        # Assert
        assert all(e["color"] == _DISPLAY_PALETTE[e["status"]] for e in entries)


class TestAttribution:
    def test_text_names_the_tool_and_version(self):
        # Arrange
        # Act
        text = attribution_text("1.2.3")
        # Assert
        assert text == "Provenance marks provided by SciTeX Clew v1.2.3"

    def test_unknown_version_drops_the_suffix(self):
        # Arrange
        # Act
        texts = {attribution_text(v) for v in (None, "", "0.0.0", "0.0.0+local")}
        # Assert
        assert texts == {ATTRIBUTION_BASE}

    def test_is_one_short_line(self):
        # Arrange
        # Act
        text = attribution_text("10.20.30")
        # Assert -- one small line under the box / Key
        assert len(text) <= 64 and "\n" not in text

    def test_url_is_https_without_tracking_query(self):
        # Arrange
        # Act
        url = legend_attribution("1.2.3")["url"]
        # Assert
        assert url.startswith("https://") and "?" not in url

    def test_block_without_known_version_has_all_fields(self):
        # Arrange
        # Act
        block = legend_attribution("0.0.0")
        # Assert
        assert block == {
            "text": ATTRIBUTION_BASE,
            "url": PROJECT_URL,
            "address": "github.com/scitex-ai/scitex-clew",
            "icon": icon_data_uri(),
            "tool": "scitex-clew",
            "version": None,
        }

    def test_tex_defines_the_attribution_text(self):
        # Arrange
        feed = {"claims": [], "attestation": {"version": "1.2.3"}}
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert (
            "\\def\\clewAttributionText{Provenance marks provided by SciTeX Clew v1.2.3}"
            in tex
        )

    def test_project_page_is_the_scitex_ai_repository(self):
        # Arrange
        # Act
        url = legend_attribution("1.2.3")["url"]
        # Assert
        assert url == "https://github.com/scitex-ai/scitex-clew"

    def test_tex_defines_the_short_address(self):
        # Arrange
        feed = {"claims": [], "attestation": {"version": "1.2.3"}}
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert "\\def\\clewAttributionAddress{github.com/scitex-ai/scitex-clew}" in tex

    def test_tex_defines_the_attribution_url(self):
        # Arrange
        feed = {"claims": []}
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert f"\\def\\clewAttributionURL{{{PROJECT_URL}}}" in tex


class TestAttributionIcon:
    def test_icon_is_an_inline_svg_data_uri(self):
        # Arrange
        # Act
        uri = icon_data_uri()
        # Assert
        assert uri.startswith("data:image/svg+xml;base64,")

    def test_icon_pdf_was_converted_from_the_current_svg(self):
        # Arrange -- the sidecar written when the PDF was converted
        sidecar = json.loads(ICON_PDF.with_name(ICON_PDF.name + ".source.json").read_text())
        # Act
        current = hashlib.sha256(ICON_SVG.read_bytes()).hexdigest()
        # Assert -- reconvert the PDF when the mark changes
        assert sidecar["source_sha256"] == current

    def test_icon_pdf_is_a_pdf(self):
        # Arrange
        # Act
        head = ICON_PDF.read_bytes()[:5]
        # Assert
        assert head == b"%PDF-"

    def test_tex_names_the_icon_when_given(self):
        # Arrange
        # Act
        tex = render_manuscript_tex({"claims": []}, icon_file="clew.pdf")
        # Assert
        assert "\\def\\clewAttributionIcon{clew.pdf}" in tex

    def test_tex_without_icon_defines_no_icon(self):
        # Arrange
        # Act
        tex = render_manuscript_tex({"claims": []})
        # Assert
        assert "clewAttributionIcon" not in tex

    def test_tex_refuses_an_icon_name_with_a_path(self):
        # Arrange
        # Act
        tex = render_manuscript_tex({"claims": []}, icon_file="../x.pdf")
        # Assert
        assert "clewAttributionIcon" not in tex


class TestTexUsesTheSameLegend:
    def test_every_meaning_is_emitted(self):
        # Arrange
        feed = {"claims": []}
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert all(
            f"\\@namedef{{clew@meaning@{s}}}{{{STATUS_MEANINGS[s]}}}" in tex
            for s in STATUS_ORDER
        )


# EOF
