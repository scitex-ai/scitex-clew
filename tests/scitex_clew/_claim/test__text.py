#!/usr/bin/env python3
"""Which numbers of a text are results (:mod:`scitex_clew._claim._text`)."""

from __future__ import annotations

import pytest

from scitex_clew._claim._text import number_words, stated_numbers, without_names


@pytest.mark.parametrize(
    "text, expected",
    [
        ("10.9 in COVID-19 patients (95% CI, Figure 3)", [10.9]),
        ("IL-6 rose by 45% in type 2 diabetes", [45.0]),
        ("Figures 3, 4 and 5b show 0.91", [0.91]),
        ("0.91 [0.88, 0.94]", [0.91, 0.88, 0.94]),
        ("10.9 kg/m^2.", [10.9]),
        ("45 per 1,000.", [45.0]),
        ("In 2024, 45 died", [45.0]),
        ("20歳-65歳", [20.0, 65.0]),
        ("3月−5月、10人–20人", [3.0, 5.0, 10.0, 20.0]),
        ("変化は-10.9", [-10.9]),
        ("20×65 mm", [20.0, 65.0]),
        ("12週は-2.3点", [12.0, -2.3]),
        ("24名で-0.52", [24.0, -0.52]),
        ("20%-65%、20℃－65℃", [20.0, 65.0, 20.0, 65.0]),
        ("10.9（95％信頼区間）", [10.9]),
        ("10.9 (95％CI)", [10.9]),
        ("用量: 50，100，200 mg", [50.0, 100.0, 200.0]),
        ("１，２３４ 人", [1234.0]),
        ("2024年は45人", [45.0]),
        ("図3に45", [45.0]),
        ("代表99人", [99.0]),
        ("Figures 3 and 4, 99 responded", [99.0]),
        (None, []),
        (0.5, [0.5]),
    ],
)
def test_only_results_are_read(text, expected):
    # Arrange
    tokens = stated_numbers(text)
    # Act
    values = [t.value for t in tokens]
    # Assert
    assert values == expected


def test_a_text_without_names_is_unchanged():
    # Arrange
    text = "10.9 mg/L in 45 samples (p < 0.001)"
    # Act
    cleaned = without_names(text)
    # Assert
    assert cleaned == text


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ninety-nine mice", ["ninety-nine"]),
        ("one hundred and five", ["one hundred and five"]),
        ("fifty-five point five", ["fifty-five point five"]),
        ("九十九人", ["九十九"]),
        ("two of the three groups", []),
        ("often, and a tender tent", []),
        ("十分に高い", []),
        ("数十年の間", []),
        ("九十九名", ["九十九"]),
        ("九十九 mg", ["九十九"]),
        ("two one-sided t-tests, zero-one loss", []),
        ("parts per million", []),
        ("ten-fold cross-validation", []),
        ("a ten-fold increase", ["ten"]),
    ],
)
def test_number_words_start_at_ten(text, expected):
    # Arrange
    sentence = text
    # Act
    found = number_words(sentence)
    # Assert
    assert found == expected


# EOF
