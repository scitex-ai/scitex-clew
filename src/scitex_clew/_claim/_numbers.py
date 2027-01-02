#!/usr/bin/env python3
"""Numbers as a manuscript writes them, and whether one agrees with a value.

A claim's display text (``claim_value``) is what the reader sees: ``"0.91"``,
``"p = 0.003"``, ``"45.3%"``, ``"1.2 × 10^-3"``, ``"12,345"``,
``"0.91 ± 0.02"``, ``"$0.91 \\pm 0.02$"``. Verification compares numbers, so
the text is parsed into :class:`WrittenNumber` tokens, each carrying the
precision it was written with:

* ``0.91`` -> 0.91, implied ±0.005 (half a unit in the last written place);
* ``1.2e-3`` / ``1.2 × 10^-3`` / ``1.2 \\times 10^{-3}`` -> 0.0012, ±0.00005;
* ``12,345`` -> 12345 (comma groups of exactly three digits are thousands
  separators), ±0.5;
* ``45.3%`` / ``45.3\\%`` -> 45.3 *percent*: it agrees with 45.3 or with
  0.453 (the two ways a proportion is stored);
* the number right after ``±`` / ``\\pm`` / ``+/-`` is an *uncertainty*;
* the number right after ``<`` / ``>`` / ``≤`` / ``≥`` (also ``<=``, ``>=``,
  ``\\lt``, ``\\le``, ``\\leq``, ``\\leqslant`` and the ``g`` forms) is a
  *bound*: ``"p < 0.001"`` states that p is below 0.001, not that it equals
  0.001.

A point token agrees with a value when ``|token - value| <= tolerance``. The
tolerance is the claim's DECLARED ``abs_tol`` / ``rel_tol`` when it has one,
else the token's implied precision — the rounding the text asserts. A bound
agrees with a value that satisfies it (``0.0002`` satisfies ``< 0.001``); a
bound is exact as written, so no tolerance widens it.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

__all__ = [
    "WrittenNumber",
    "agrees",
    "near",
    "numeric_leaves",
    "parse_numbers",
    "satisfies",
    "text_agrees_with",
]


@dataclass(frozen=True)
class WrittenNumber:
    """One number as written in a text."""

    raw: str
    value: float
    #: Half a unit in the last written place (in ``value``'s scale).
    implied_tol: float
    percent: bool = False
    #: Written right after a ``±``: an uncertainty, not a point value.
    uncertainty: bool = False
    #: ``"<"``, ``"<="``, ``">"`` or ``">="`` when written as a bound, else None.
    relation: str | None = None
    #: Written so that a unit or a scale may be part of it (``3.2万``, ``約3割``,
    #: ``令和8年``, ``¾``). It can agree with a value; a disagreement proves nothing.
    unsure: bool = False

    @property
    def bound(self) -> bool:
        """Written as a bound (``< 0.001``), not as a point value."""
        return self.relation is not None

    def may_be_dash(self, number: float, tolerance: Mapping[str, float] | None) -> bool:
        """``"変化は-10.9"`` and 10.9: the sign right after a kana may be a dash."""
        return (
            self.unsure
            and self.value < 0
            and any(agrees(number, -v, tol, tolerance) for v, tol in self.candidates())
        )

    def candidates(self) -> list[tuple[float, float]]:
        """``(value, implied_tol)`` readings: a percent also reads as a fraction."""
        out = [(self.value, self.implied_tol)]
        if self.percent:
            out.append((self.value / 100.0, self.implied_tol / 100.0))
        return out


_FULLWIDTH = str.maketrans("０１２３４５６７８９．％＋－±＜＞", "0123456789.%+-±<>")
_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")

# Token: sign? mantissa (thousands-grouped or plain, optional decimals)
# exponent? (e-notation or "x 10^n") percent?
_TOKEN = re.compile(
    r"""
    (?<![A-Za-z0-9_.\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0370-\u03ff])  # not inside a name or a number;
                                                # a kana or kanji before it is fine
    (?P<sign>[-+](?=[\d.]))?
    (?:
      10\s*\^\s*(?P<pow>[-+]?\d+)              # a bare power of ten: 10^-3
    |
      (?P<mant>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)
      (?:[eE](?P<exp>[-+]?\d+))?
      (?:\s*(?:×|\*|x|X)\s*10\s*\^\s*(?P<exp10>[-+]?\d+))?
    )
    (?P<pct>\s*%)?
    """,
    re.VERBOSE,
)
#: Marks a number that was a fraction in one character (a word joiner).
_FRACTION = "\u2060"
#: Right after a kana or kanji (every other letter bars a number), or a fraction.
_UNSURE = re.compile(rf"[\w{_FRACTION}]$")
#: A dash right after a number and its counter or sign joins a range: 20歳-65歳,
#: 3月-5月, 20%-65%. After a particle it is a minus: 12週は-2.3.
_RANGE = re.compile(
    r"\d\s*(?:%|°C?|℃|[^\W\d_a-zA-Z]{0,3}[^\W\d_a-zA-Zはがでにのもをへと])$"
)
_PM = re.compile(r"(?:±|\+/-|\+-)\s*$")
# A relation written right before the number (after _normalize: ≤ ≥ < >).
_REL = re.compile(r"(≤|≥|<|>)\s*$")
_RELATION = {"<": "<", ">": ">", "≤": "<=", "≥": ">="}
# LaTeX / ASCII spellings of the relations; longest first so "\leq" is not
# read as "\le" + "q".
_REL_SPELLINGS = (
    (r"\\leqslant(?![A-Za-z])", "≤"),
    (r"\\geqslant(?![A-Za-z])", "≥"),
    (r"\\leq(?![A-Za-z])", "≤"),
    (r"\\geq(?![A-Za-z])", "≥"),
    (r"\\le(?![A-Za-z])", "≤"),
    (r"\\ge(?![A-Za-z])", "≥"),
    (r"\\lt(?![A-Za-z])", "<"),
    (r"\\gt(?![A-Za-z])", ">"),
    (r"<=|=<|⩽", "≤"),
    (r">=|=>|⩾", "≥"),
)


def _normalize(text: str) -> str:
    # "１，２３４" is one number; "50，100，200" is a list.
    t = re.sub(r"(?<=[０-９])，(?=[０-９]{3}(?![０-９]))", ",", text)
    t = (
        t.translate(_FULLWIDTH)
        .replace("−", "-")
        .replace("–", "-")
        .replace("\u2009", "")
    )
    t = t.replace("\u202f", "").replace("\u00a0", " ")
    t = re.sub(r"\\num\{([^}]*)\}", r"\1", t)
    # LaTeX thousands separators: 12{,}345 and 12\,345
    t = re.sub(r"(?<=\d)(?:\{,\}|\\,)(?=\d{3}(?!\d))", ",", t)
    # Fractions in one character: ½ -> 0.5, 10½ -> 10.5
    t = re.sub(
        r"(?<![\d.,])(\d*)([¼½¾⅐-⅞])",
        lambda m: (
            _FRACTION + repr(round(int(m[1] or 0) + unicodedata.numeric(m[2]), 3))
        ),
        t,
    )
    for pattern, symbol in _REL_SPELLINGS:
        t = re.sub(pattern, symbol, t)
    t = t.replace("\\%", "%").replace("\\pm", "±").replace("\\times", "×")
    t = t.replace("\\cdot", "×").replace("$", " ")
    t = re.sub(r"\^\{\s*([-+]?\d+)\s*\}", r"^\1", t)
    # Unicode superscript exponents: 10⁻³ -> 10^-3
    t = re.sub(
        r"10([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
        lambda m: "10^" + m.group(1).translate(_SUPERSCRIPT),
        t,
    )
    return t


def parse_numbers(text: Any) -> list[WrittenNumber]:
    """Every number written in ``text``, in order (``[]`` for non-text)."""
    if text is None or isinstance(text, bool):
        return []
    if isinstance(text, (int, float)):
        text = repr(text)
    if not isinstance(text, str):
        return []
    norm = _normalize(text)
    out: list[WrittenNumber] = []
    for m in _TOKEN.finditer(norm):
        if m.group("pow") is not None:
            # "10^-3": one significant figure at that power.
            dec, exp_digits, exponent = Decimal(1), 0, int(m.group("pow"))
        else:
            try:
                dec = Decimal(m.group("mant").replace(",", ""))
            except InvalidOperation:
                continue
            exp_digits = dec.as_tuple().exponent
            exponent = int(m.group("exp") or 0) + int(m.group("exp10") or 0)
        dash = m.group("sign") == "-" and bool(_RANGE.search(norm[: m.start()]))
        sign = -1.0 if m.group("sign") == "-" and not dash else 1.0
        try:
            scale = 10.0**exponent
        except OverflowError:  # 1e999: larger than any number a source can hold
            scale = math.inf
        value = sign * float(dec) * scale if dec else 0.0
        implied = 0.5 * 10.0 ** (exp_digits if isinstance(exp_digits, int) else 0)
        unsure = bool(_UNSURE.search(norm[: m.start()]))
        before = norm[: m.start()].removesuffix(_FRACTION)
        rel = _REL.search(before)
        relation = _RELATION[rel.group(1)] if rel else None
        raw = m.group(0).strip().removeprefix("-" if dash else "")
        out.append(
            WrittenNumber(
                raw=f"{rel.group(1)} {raw}" if rel else raw,
                value=value,
                implied_tol=implied * scale if math.isfinite(scale) else 0.0,
                percent=bool(m.group("pct")),
                uncertainty=bool(_PM.search(before)),
                relation=relation,
                unsure=unsure,
            )
        )
    return out


def satisfies(number: float, bound: float, relation: str) -> bool:
    """``number`` lies on the stated side of ``bound`` (exact; float slack only)."""
    slack = 1e-12 * max(1.0, abs(number), abs(bound))
    if relation == "<":
        return number < bound - slack
    if relation == "<=":
        return number <= bound + slack
    if relation == ">":
        return number > bound + slack
    if relation == ">=":
        return number >= bound - slack
    raise ValueError(f"unknown relation {relation!r}")


def agrees(
    number: float,
    written_value: float,
    implied_tol: float,
    tolerance: Mapping[str, float] | None,
) -> bool:
    """``number`` agrees with a written value within the claim's tolerance.

    A declared ``abs_tol`` / ``rel_tol`` is used verbatim; otherwise the
    written value's own precision (``implied_tol``) is the tolerance.
    """
    tol = dict(tolerance or {})
    if tol.get("abs_tol") is None and tol.get("rel_tol") is None:
        abs_tol, rel_tol = implied_tol, 0.0
    else:
        abs_tol, rel_tol = tol.get("abs_tol") or 0.0, tol.get("rel_tol") or 0.0
    # float slack so 4.235 vs 4.23 (±0.005) passes despite binary rounding
    slack = 1e-12 * max(1.0, abs(number), abs(written_value))
    return math.isclose(number, written_value, rel_tol=rel_tol, abs_tol=abs_tol + slack)


#: How far a DECLARED tolerance may carry a number: 1 % of it. Beyond that the
#: agreement is owed to the tolerance, not to the numbers (55.5 against 10.1
#: with ``abs_tol: 50``).
NEAR = 0.01


def near(number: float, written_value: float, implied_tol: float) -> bool:
    """The two agree as written, or differ by no more than :data:`NEAR`."""
    return agrees(number, written_value, implied_tol, None) or agrees(
        number, written_value, implied_tol, {"rel_tol": NEAR}
    )


def text_agrees_with(
    text: Any,
    number: float,
    tolerance: Mapping[str, float] | None = None,
    uncertainties: bool = False,
) -> WrittenNumber | None:
    """The first number written in ``text`` that ``number`` agrees with.

    Uncertainties (after ``±``) are not point values and match only when
    ``uncertainties`` is set. A bound
    (``< 0.001``) matches a ``number`` that satisfies it.
    """
    for tok in parse_numbers(text):
        if tok.uncertainty and not uncertainties:
            continue
        for value, implied in tok.candidates():
            if tok.bound:
                if satisfies(number, value, tok.relation):
                    return tok
            elif agrees(number, value, implied, tolerance):
                return tok
    return None


def numeric_leaves(value: Any, prefix: str = "") -> list[tuple[str, int | float]]:
    """``(path, number)`` for every numeric leaf of a structured claim value.

    A bare scalar yields ``[(".", x)]``; a dict/list yields JSON-Pointer-like
    paths. Booleans and strings are not numeric leaves. Numbers keep their
    type so the precision they were registered with stays readable
    (``120`` is ±0.5, ``120.0`` ±0.05).
    """
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        try:
            if not math.isfinite(value):
                return []
        except OverflowError:  # an int beyond the range of a float
            return []
        return [(prefix or ".", value)]
    if isinstance(value, dict):
        out: list[tuple[str, int | float]] = []
        for k, v in value.items():
            out.extend(numeric_leaves(v, f"{prefix}/{k}"))
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for i, v in enumerate(value):
            out.extend(numeric_leaves(v, f"{prefix}/{i}"))
        return out
    return []


# EOF
