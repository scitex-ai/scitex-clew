#!/usr/bin/env python3
"""What a claim says that nothing was compared with.

The value checks answer "does the registered value agree?". They say nothing
about the REST of the sentence: in ``"10.9 (99 upland)"`` the 10.9 agrees and
the 99 came from nowhere. This module lists such parts. Each one is *unchecked*
(``VALUE_UNCHECKED``: a warning by default, an error under ``--strict``), never
a mismatch, because nothing contradicts it either.

Rule
----
1. **Every number in the text is covered.** With a structured ``value``, each
   number written in the text (also one after ``±``) agrees with a numeric leaf
   of it. Without one, the numbers of a ``value`` / ``statistic`` claim are
   searched in the source (``_justify``) and only the uncertainties
   and bounds are listed here; the numbers of a ``text`` / ``figure`` / ``table``
   claim are listed. A bound (``p < 0.001``) needs a registered number of its own:
   in ``"-0.52 (p < 0.001)"`` the -0.52 does not stand for p.
2. **A value is written in digits.** A text that writes no number, although the
   claim registers one or is a ``value`` / ``statistic`` claim, is unchecked:
   ``"ninety-nine"`` cannot be compared. Beside digits, and in a sentence, a number
   from ten up in words is listed too; papers write those in digits.
3. **Every stated field is located.** With ``source_keys`` for some fields of a
   dict ``value``, the other fields were compared with nothing: those that hold a
   number, and those whose words stand in the text. A field the text does not show
   (a ``template``) is not asked for.
4. **A tolerance does not carry a number.** A declared tolerance may bridge 1 %
   (:data:`._numbers.NEAR`); a value that agrees only because of a wider one was
   not checked (``_locator``, ``_justify``).
5. **A number has a source.** A claim without ``source_file`` rests on its
   ``supports``: it may repeat a number one of them registers, and no other
   (:func:`numbers_without_source`).

Numbers of a name or a reference are not counted (:mod:`._text`).

Not seen: digits glued to a letter or to a full stop (``CO2``, ``μ99``, ``No.99``),
a symbol such as ``⑨``, a number written like one of the names, one to nine in
words, 0.5 written
as 0.5% (a percent reads both ways), a registered number that happens to satisfy a
bound it does not belong to, and two registered numbers that changed places. A
claim without value and text states nothing and is not listed.
"""

from __future__ import annotations

import re

from ._numbers import (
    WrittenNumber,
    agrees,
    near,
    numeric_leaves,
    parse_numbers,
    satisfies,
)
from ._text import number_words, stated_numbers

__all__ = ["numbers_without_source", "unchecked_statements"]

_VALUE_TYPES = ("value", "statistic")
_TYPES = (*_VALUE_TYPES, "text", "figure", "table")


#: One registered number in its readings: ``(3.2, 0.032)`` for a written 3.2%.
Readings = tuple[float, ...]


def _agrees(token: WrittenNumber, held: Readings, tolerance: dict) -> bool:
    return any(
        agrees(number, value, implied, None)
        or (
            bool(tolerance)
            and agrees(number, value, implied, tolerance)
            and near(number, value, implied)
        )
        for value, implied in token.candidates()
        for number in held
    )


def _distance(token: WrittenNumber, held: Readings) -> float:
    return min(abs(number - v) for v, _ in token.candidates() for number in held)


def _without_own(
    bounds: list[WrittenNumber], free: list[Readings]
) -> list[WrittenNumber]:
    """The bounds that get no number of ``free`` of their own (a matching)."""
    owner: dict[int, int] = {}

    def holds(b: int, held: Readings) -> bool:
        relation = bounds[b].relation or ""
        return any(
            satisfies(number, value, relation)
            for value, _ in bounds[b].candidates()
            for number in held
        )

    def assign(b: int, seen: set[int]) -> bool:
        for i, number in enumerate(free):
            if i in seen or not holds(b, number):
                continue
            seen.add(i)
            if i not in owner or assign(owner[i], seen):
                owner[i] = b
                return True
        return False

    return [t for b, t in enumerate(bounds) if not assign(b, set())]


def _uncovered(
    stated: list[WrittenNumber], leaves: list[Readings], tolerance: dict
) -> list[WrittenNumber]:
    """The written numbers that no registered number stands for.

    A bound is satisfied by half of all numbers, so it needs a registered number
    of its own: one the text does not already write as a point (each point takes
    the registered number nearest to it), and that serves no other bound of the same direction (``0.1 < x < 0.3`` may share one).
    """
    points = [t for t in stated if not t.bound]
    loose = [t for t in points if not any(_agrees(t, n, tolerance) for n in leaves)]
    written = set()
    for t in points:  # "0 of 24 (p < 0.001)": the 0 stands for 0, not for p
        near_by = [i for i, n in enumerate(leaves) if _agrees(t, n, tolerance)]
        written.update(sorted(near_by, key=lambda i: _distance(t, leaves[i]))[:1])
    free = [n for i, n in enumerate(leaves) if i not in written]
    for side in "<>":
        loose += _without_own(
            [t for t in stated if (t.relation or "")[:1] == side], free
        )
    return loose


def _unlocated(claim, text: str) -> list[str]:
    keys = claim.source_keys or {}
    if not isinstance(claim.value, dict) or not keys or "." in keys:
        return []
    return [
        f"field {name!r} of the value has no source_keys"
        for name, field in claim.value.items()
        if name not in keys
        and not (str(name).lower() in ("unit", "units") and isinstance(field, str))
        and (
            numeric_leaves(field)
            or (
                isinstance(field, str)
                and field.strip()
                and field.strip().lower() in text.lower()
            )
        )
    ]


def _in_words(text: str) -> list[str]:
    return [
        f"{words!r} is a number in words, which is not compared: write it in digits"
        for words in number_words(text)
    ]


def unchecked_statements(claim, verbatim: bool = False) -> list[str]:
    """One line for each part of ``claim`` that was compared with nothing.

    ``verbatim``: the claimed string (``value``, else the text) was compared with
    the source word for word.
    """
    if verbatim and claim.value is None:
        return []
    if claim.claim_type not in _TYPES:
        return []
    out: list[str] = []
    has_value = claim.value is not None
    text = claim.claim_value
    if text is None:
        return _unlocated(claim, "")
    text = str(text)

    if isinstance(claim.value, str):
        rest = re.sub(re.escape(claim.value.strip()), " ", text, flags=re.IGNORECASE)
        loose = stated_numbers(rest)
        if claim.source_keys and not verbatim:
            loose += stated_numbers(claim.value)[1:]  # compared as ONE number
    elif has_value:
        leaves = [(number,) for _, number in numeric_leaves(claim.value)]
        stated = stated_numbers(text)
        if leaves and not parse_numbers(text):
            out.append(
                f"claim text {text!r} writes no number in digits, so it was not "
                f"compared with the registered value"
            )
        loose = _uncovered(stated, leaves, claim.tolerance or {})
    else:
        loose = stated = stated_numbers(text)
        if claim.source_keys:
            # A located text is compared as ONE number (_locator).
            points = [t for t in stated if not t.uncertainty]
            loose = [t for t in stated if t.uncertainty] + points[1:]
        elif claim.claim_type in _VALUE_TYPES:
            # Point numbers are searched one by one (_justify); nothing else is.
            loose = [t for t in stated if t.uncertainty or t.bound]
        if claim.claim_type in _VALUE_TYPES and not (
            stated or (claim.source_keys and parse_numbers(text))
        ):
            out.append(f"claim text {text!r} writes no number in digits")
    out.extend(
        f"claim text {text!r} also writes {t.raw}, which no registered value "
        f"states: register it in value, or take it out of the text"
        for t in loose
    )

    return out + _in_words(text) + _unlocated(claim, text)


def numbers_without_source(claim, below: list[Readings]) -> list[str]:
    """The numbers of a claim without source file that no claim ``below`` holds.

    ``below``: the numbers registered by the claims it rests on. A sentence may
    repeat them (``"0.91"`` resting on the AUC claim); any other number of it was
    compared with nothing.
    """
    if claim.claim_type not in _TYPES:
        return []
    written = stated_numbers(str(claim.claim_value or ""))
    for _, number in numeric_leaves(claim.value):
        written += parse_numbers(number)
    loose = _uncovered(written, below, claim.tolerance or {})
    return [
        f"{raw} is stated by none of the claims it rests on, and the claim names "
        f"no source_file to compare it with"
        for raw in dict.fromkeys(t.raw for t in loose)
    ] + _in_words(str(claim.claim_value or ""))


# EOF
