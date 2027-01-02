#!/usr/bin/env python3
"""The numbers of a claim's text that a reader takes for a RESULT.

``"10.9 in COVID-19 patients (95% CI, Figure 3)"`` states one result: 10.9. Every
check reads the text through :func:`stated_numbers`, so that the 19 is neither
asked for nor accepted as the claimed number.

Left out: the number of a figure, table, section or equation; a citation; the
level of an interval; a name in capitals with a number (``COVID-19``, ``IL-6``);
``type`` / ``phase`` / ``stage`` / ``grade`` with one digit; the exponent of a unit;
a base (``per 1,000``); and a year (``In 2024,``). The patterns are narrow on
purpose: what they miss is reported as unchecked, what they take too much would
hide a number.
"""

from __future__ import annotations

import re

from ._numbers import WrittenNumber, parse_numbers

__all__ = ["number_words", "stated_numbers", "without_names"]

_END = r"(?!\.?\d|\s*\\?%)"
_ID = r"(?:S?\d{1,3}(?:\.\d{1,2})*[a-z]?|\(S?\d{1,3}[a-z]?\))(?![A-Za-z0-9])" + _END
_LEVEL = r"(?:68|80|90|95|97\.5|98|99(?:\.9)?)\s*(?:\\?%|％)"
_KIND = r"bootstrap(?:ped)?|credible|confidence|bayesian|wald|percentile|profile"
_NO_RESULT = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\\(?:eq|auto|page|c)?ref\{[^}]*\}|\\cite\w*\*?(?:\[[^\]]*\])*\{[^}]*\}",
        # Figures 3 and 4 / Figures 3, 4 and 5b / Figs. 3-5
        r"\b(?:fig(?:ure)?s|tab(?:le)?s|sections|eq(?:uation)?s)\.?[\s~]*"
        + rf"{_ID}(?:(?:\s*,\s*{_ID})*\s*(?:,?\s*and|&|to|-|–)\s*{_ID})?",
        r"\b(?:fig(?:ure)?|tab(?:le)?|section|sec\.|eq(?:uation)?)\.?[\s~]*" + _ID,
        r"(?<![\u4e00-\u9fff])[図表式]\s*\d{1,3}(?![\d人件名例個匹頭回年月日歳倍点])"
        + _END,
        # 95% CI / 95% bootstrap CI / 95%-CI / CI 95%
        rf"{_LEVEL}[\s-]*(?:(?:{_KIND})\s+)*"
        + r"(?:(?:CIs?|CrIs?|HDI|intervals?|limits)(?![A-Za-z])|信頼区間)",
        r"\bCI[\s(]*" + _LEVEL,
        # COVID-19, IL-6, SARS-CoV-2 (capitals only: "up-99" is no name)
        r"(?-i:(?<![\\A-Za-z])[A-Z][A-Za-z]*[A-Z]-\d{1,3})" + _END,
        r"\b(?:type|phase|stage|grade)\s+[1-9][a-z]?(?!\w)" + _END,
        r"第\d{1,2}(?=[群相期章回])",
        # m^2, s^{-1}, R^2, CO$_{2}$
        r"(?<=[A-Za-z])\$?[\^_]\$?(?:\{[-−+]?\d+\}|[-−+]?\d+)(?!\.?\d)",
        r"\bper\s+\$?(?:10\s*\^\s*\{?\d+\}?|10[⁰¹²³⁴⁵⁶⁷⁸⁹]+|1(?:,?0)+)(?!\.?\d)",
        r"\b(?:in|since|until|during)\s+(?:19|20)\d\d(?=\s*(?:[,;)]|\.(?!\d)|$))",
        r"(?<!\d)(?:19|20)\d\d(?=年)",
    )
]


#: Papers write 10 and above in digits, and every measured result; one to nine
#: may stand in words ("in two groups") and are left alone.
_TEN_UP = (
    "ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen"
    "|(?:twen|thir|for|fif|six|seven|eigh|nine)ty"
)
_ONES = "zero|one|two|three|four|five|six|seven|eight|nine"
_BIG = "hundred|thousand|million|billion"
_ANY = f"(?:{_TEN_UP}|{_ONES}|{_BIG})"
_WORDS = re.compile(
    rf"(?<![A-Za-z\d])(?<!\d[ -]){_ANY}(?:[\s-]+(?:and[\s-]+|point[\s-]+)?{_ANY})*"
    r"(?![A-Za-z])",
    re.IGNORECASE,
)
_FROM_TEN = re.compile(
    rf"(?<![A-Za-z])(?:{_TEN_UP}|{_BIG}|point)(?![A-Za-z])", re.IGNORECASE
)
#: "parts per million", "ten-fold cross-validation", "billion-parameter model".
_NO_COUNT_BEFORE = re.compile(r"\bper\s+$", re.IGNORECASE)
_NO_COUNT_AFTER = re.compile(r"-(?:fold\s+cross|parameter\b)", re.IGNORECASE)
_KANJI = re.compile(
    r"(?<![数何〇一二三四五六七八九十百千万])[〇一二三四五六七八九]{0,4}[十百千]"
    r"[〇一二三四五六七八九十百千万]{0,16}"
    r"(?=[人名件例個匹頭回年日歳倍点％%、。]|\s*[A-Za-zμµ]|$)"
)


def number_words(text: str) -> list[str]:
    """Numbers from ten up written in words (``ninety-nine``, ``九十九``)."""
    english = [
        m.group(0)
        for m in _WORDS.finditer(text)
        if _FROM_TEN.search(m.group(0))
        and not _NO_COUNT_BEFORE.search(text[max(0, m.start() - 8) : m.start()])
        and not _NO_COUNT_AFTER.match(text, m.end())
    ]
    return english + [m.group(0) for m in _KANJI.finditer(text)]


def without_names(text: str) -> str:
    """``text`` without the numbers that belong to a name or a reference."""
    for pattern in _NO_RESULT:
        text = pattern.sub(" ", text)
    return text


def stated_numbers(text: object) -> list[WrittenNumber]:
    """The numbers ``text`` states as results, in order."""
    return parse_numbers(without_names(text) if isinstance(text, str) else text)


# EOF
