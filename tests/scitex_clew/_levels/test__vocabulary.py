#!/usr/bin/env python3
"""The level ladder and the honest verdict labels (pure data, no mocks)."""

from __future__ import annotations

from scitex_clew._levels import LEVELS, OUTCOME_VERDICTS, VERDICTS, label


def test_verdict_names_are_the_three_honest_ones():
    # Arrange
    expected = ("verified", "unverifiable", "contradicted")
    # Act
    names = VERDICTS
    # Assert
    assert names == expected


def test_rerun_and_rebuild_levels_are_premium():
    # Arrange
    ladder = LEVELS
    # Act
    premium = {n for n, lv in ladder.items() if lv["premium"]}
    # Assert
    assert premium == {3, 4}


def test_changed_source_is_unverifiable_not_contradicted():
    # Arrange
    outcome = "HASH_MISMATCH"
    # Act
    verdict = OUTCOME_VERDICTS[outcome][0]
    # Assert
    assert verdict == "unverifiable"


def test_value_mismatch_is_contradicted_at_level_two():
    # Arrange
    outcome = "VALUE_MISMATCH"
    # Act
    verdict, level = OUTCOME_VERDICTS[outcome][:2]
    # Assert
    assert (verdict, level) == ("contradicted", 2)


def test_unverifiable_label_says_the_result_may_be_right():
    # Arrange
    args = ("unverifiable", 0, "the source changed", "元資料が変わった")
    # Act
    text = label(*args)["ja"]
    # Assert
    assert text == "つながりを確認できません（元資料が変わった）。結果が誤りとは限りません"


def test_no_japanese_label_calls_a_result_broken():
    # Arrange
    labels = [label(v, max(lv, 1), en, ja)["ja"] for v, lv, en, ja in OUTCOME_VERDICTS.values()]
    # Act
    broken = [t for t in labels if "壊れ" in t]
    # Assert
    assert broken == []


def test_passed_labels_name_what_agreed_in_japanese():
    # Arrange
    levels = sorted(LEVELS)
    # Act
    labels = [label("verified", n, "why", "理由")["ja"] for n in levels]
    # Assert
    assert labels == ["記録一致：理由", "元資料一致：理由", "再計算一致：理由", "隔離環境一致：理由"]


def test_passed_labels_name_what_agreed_in_english():
    # Arrange
    levels = sorted(LEVELS)
    # Act
    labels = [label("verified", n, "why", "理由")["en"] for n in levels]
    # Assert
    assert labels == [
        "Record match: why",
        "Source match: why",
        "Re-run match: why",
        "Clean-room match: why",
    ]
