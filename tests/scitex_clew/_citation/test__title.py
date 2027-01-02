#!/usr/bin/env python3
r"""The one citation-title normaliser (``scitex_clew._citation._title``).

A bib title is LaTeX; a registry title is Unicode, sometimes with HTML. Each
case below is one way the two spellings of the same title differ. No network,
no project data. AAA markers, one assertion per test.
"""

from __future__ import annotations

import pytest

from scitex_clew import normalize_title as public_normalize_title
from scitex_clew import title_similarity as public_title_similarity
from scitex_clew._citation._title import (
    compare_title,
    normalize_title,
    plain_text,
    title_similarity,
    titles_match,
)

#: (bib spelling, registry spelling) of the same title, one per case.
SAME_TITLE = {
    "case-protecting braces": (
        "Seizure states of intracranial {EEG} and {fMRI}",
        "Seizure states of intracranial EEG and fMRI",
    ),
    "text commands": (
        r"The \emph{Drosophila} and \textit{in vivo} models",
        "The Drosophila and in vivo models",
    ),
    "symbol accents": (
        r"M\"{u}ller's caf\'e d\'ej\`a vu",
        "Müller's café déjà vu",
    ),
    "letter accents": (
        r"Pokorn\'y and \v{C}ech: \c{c}a",
        "Pokorný and Čech: ça",
    ),
    "dotless i in an accent": (
        r"Mar{\'\i}a and Garc{\'i}a",
        "María and García",
    ),
    "special letters": (
        r"Stra{\ss}e, {\o}stergaard and {\AE}sop",
        "Straße, Østergaard and Æsop",
    ),
    "escapes": (
        r"Signal \& noise: 5\% of the \#1 cases",
        "Signal & noise: 5% of the #1 cases",
    ),
    "math mode Greek letter": (
        r"$\alpha$-synuclein and $\beta$-amyloid",
        "α-synuclein and β-amyloid",
    ),
    "math mode superscript": (
        r"$^{13}$C labelling",
        "<sup>13</sup>C labelling",
    ),
    "en and em dashes": (
        r"Dose--response --- a review",
        "Dose–response — a review",
    ),
    "ties": (
        r"Phase~II trial",
        "Phase II trial",
    ),
    "HTML entities and tags": (
        r"Cats \& dogs in \textit{Felis}",
        "Cats &amp; dogs in <i>Felis</i>",
    ),
    "MathML markup": (
        r"$\gamma$ oscillations",
        '<mml:math><mml:mi mathvariant="normal">γ</mml:mi></mml:math> oscillations',
    ),
    "case": (
        "A Study Of Brain Networks",
        "A study of brain networks",
    ),
    "NFKC ligature and full-width": (
        "Efficient ﬁltering of ＥＥＧ",
        "Efficient filtering of EEG",
    ),
    "decomposed unicode": (
        "Café society",
        "Café society",
    ),
    "subtitle separator": (
        "Preictal states in epilepsy: evidence from intracranial recordings",
        "Preictal states in epilepsy - evidence from intracranial recordings",
    ),
    "trailing period (PubMed)": (
        "Seizure forecasting with multiple timescales",
        "Seizure forecasting with multiple timescales.",
    ),
}


@pytest.mark.parametrize("case", sorted(SAME_TITLE))
def test_same_title_spelled_two_ways_is_one_title(case):
    # Arrange
    bib, registry = SAME_TITLE[case]
    # Act
    score = title_similarity(bib, registry)
    # Assert
    assert score == 1.0, (case, normalize_title(bib), normalize_title(registry))


def test_braced_acronym_title_scores_one_not_a_truncation_score():
    # Arrange: the shape of a real report -- a braced {EEG} in mid-title.
    bib = (
        "Preictal high-connectivity states in epilepsy: evidence of "
        "intracranial {EEG}, interplay with the seizure onset zone and "
        "network modeling"
    )
    registry = bib.replace("{EEG}", "EEG")
    # Act
    score = title_similarity(bib, registry)
    # Assert
    assert score == 1.0


def test_longer_commands_are_not_read_as_accents():
    # Arrange: \textbf starts with \t, \url with \u, \ldots with \l.
    text = r"\textbf{Bold} \url{x} and \ldots{} $\omega$"
    # Act
    plain = plain_text(text)
    # Assert
    assert plain == "Bold x and ω"


def test_less_than_sign_is_not_a_tag():
    # Arrange
    text = "Effects at p &lt; 0.05 and p < 0.01 > chance"
    # Act
    plain = plain_text(text)
    # Assert
    assert plain == "Effects at p < 0.05 and p < 0.01 > chance"


def test_omitted_subtitle_still_matches():
    # Arrange
    short = "Seizure forecasting with multiple timescales and features"
    long_ = short + ": a long-term intracranial study"
    # Act
    score = title_similarity(short, long_)
    # Assert
    assert score == 1.0


def test_a_too_short_prefix_does_not_match():
    # Arrange
    # Act
    score = title_similarity("Neural", "Neural networks for seizure forecasting")
    # Assert
    assert score < 0.9


def test_different_titles_do_not_match():
    # Arrange
    a = "Seizure forecasting with multiple timescales and features"
    b = "No evidence for modulation of the readiness potential by breathing"
    # Act
    matched = titles_match(a, b)
    # Assert
    assert matched is False


def test_empty_title_scores_zero():
    # Arrange
    # Act
    score = title_similarity("", "Anything")
    # Assert
    assert score == 0.0


def test_non_latin_letters_are_kept():
    # Arrange
    # Act
    folded = normalize_title("Ελληνικά δεδομένα")
    # Assert
    assert folded == "ελληνικα δεδομενα"


def test_public_api_is_the_same_function():
    # Arrange
    # Act
    same = (public_title_similarity, public_normalize_title)
    # Assert
    assert same == (title_similarity, normalize_title)


@pytest.mark.parametrize(
    ("suffix", "expected"),
    [("", True), (": a long-term study", True), (": a field guide", False)],
    ids=["main-only", "with-registered-subtitle", "with-different-subtitle"],
)
def test_split_registry_subtitle_checks_the_subtitle_if_cited(suffix, expected):
    # Arrange
    main = "Field measurements of water quality across several seasons"
    record = {"title": main, "subtitle": "A long-term study"}
    # Act
    comparison = compare_title(main + suffix, record, same_work=True)
    # Assert
    assert comparison["match"] is expected


# EOF
