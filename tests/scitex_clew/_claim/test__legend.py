#!/usr/bin/env python3
"""The reader's status legend is defined once and every surface uses it."""

from __future__ import annotations

from scitex_clew._claim._legend import (
    ATTRIBUTION_BASE,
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

    def test_tex_defines_the_attribution_url(self):
        # Arrange
        feed = {"claims": []}
        # Act
        tex = render_manuscript_tex(feed)
        # Assert
        assert f"\\def\\clewAttributionURL{{{PROJECT_URL}}}" in tex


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
