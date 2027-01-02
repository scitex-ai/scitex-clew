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
   searched in the source (``_justify``) and only the uncertainties are listed
   here; the numbers of a ``text`` / ``figure`` / ``table`` claim are listed.
2. **A value is written in digits.** A text that writes no number, although the
   claim registers one or is a ``value`` / ``statistic`` claim, is unchecked:
   ``"ninety-nine"`` cannot be compared.
3. **Every stated field is located.** With ``source_keys`` for some fields of a
   dict ``value``, the other fields were compared with nothing: those that hold a
   number, and those whose words stand in the text. A field the text does not show
   (a ``template``) is not asked for.
4. **A tolerance does not carry a number.** A declared tolerance may bridge 1 %
   (:data:`._numbers.NEAR`); a value that agrees only because of a wider one was
   not checked (``_locator``, ``_justify``).
5. **A number has a source.** A claim without ``source_file`` rests on its
   ``supports``; a number it states was compared with nothing
   (:func:`numbers_without_source`).

Not counted as numbers a reader takes for a result: the number of a figure,
table, section or equation (``Figure 3``), and the level of a confidence
interval (``95% CI``). Not seen: digits glued to a Latin letter (``CO2``,
``F1``), which are names, and a number in words inside a ``text`` / ``figure`` /
``table`` claim. A claim without value and text states nothing and is not listed.
"""

from __future__ import annotations

import re

from ._numbers import WrittenNumber, near, numeric_leaves, parse_numbers, satisfies

__all__ = ["numbers_without_source", "unchecked_statements"]

_VALUE_TYPES = ("value", "statistic")
_TYPES = (*_VALUE_TYPES, "text", "figure", "table")
_REFERENCE = re.compile(
    r"(?:\b(?:fig(?:ure|s|ures)?|tab(?:le|les)?|sec(?:tion)?|eq(?:uation)?)\b\.?|[図表式])"
    r"[\s~]*S?\d+(?:\.\d+)*[a-z]?\b",
    re.IGNORECASE,
)
_LEVEL = re.compile(
    r"\d+(?:\.\d+)?\s*\\?%\s*(?:CIs?\b|confidence\b|信頼区間)", re.IGNORECASE
)


def _covers(token: WrittenNumber, number: float) -> bool:
    for value, implied in token.candidates():
        if token.bound:
            if satisfies(number, value, token.relation):
                return True
        elif near(number, value, implied):
            return True
    return False


def _stated(text: str) -> list[WrittenNumber]:
    return parse_numbers(_LEVEL.sub(" ", _REFERENCE.sub(" ", text)))


def _unlocated(claim, text: str) -> list[str]:
    keys = claim.source_keys or {}
    if not isinstance(claim.value, dict) or not keys or "." in keys:
        return []
    return [
        f"field {name!r} of the value has no source_keys"
        for name, field in claim.value.items()
        if name not in keys
        and (
            numeric_leaves(field)
            or (isinstance(field, str) and field.strip().lower() in text.lower())
        )
    ]


def unchecked_statements(claim, verbatim: bool = False) -> list[str]:
    """One line for each part of ``claim`` that was compared with nothing.

    ``verbatim``: the whole text was compared with the source word for word.
    """
    if verbatim:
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
        loose = _stated(rest)
    elif has_value:
        leaves = [number for _, number in numeric_leaves(claim.value)]
        stated = _stated(text)
        if leaves and not parse_numbers(text):
            out.append(
                f"claim text {text!r} writes no number in digits, so it was not "
                f"compared with the registered value"
            )
        loose = [t for t in stated if not any(_covers(t, n) for n in leaves)]
    elif claim.claim_type in _VALUE_TYPES:
        # Point numbers are searched or located elsewhere (_justify, _locator).
        stated = _stated(text)
        loose = [t for t in stated if t.uncertainty]
        if not stated:
            out.append(f"claim text {text!r} writes no number in digits")
        elif claim.source_keys:
            points = [t for t in stated if not t.uncertainty]
            loose += points[1:]  # a located text is compared as ONE number
    else:
        loose = _stated(text)
    out.extend(
        f"claim text {text!r} also writes {t.raw}, which no registered value "
        f"states: register it in value, or take it out of the text"
        for t in loose
    )

    return out + _unlocated(claim, text)


def numbers_without_source(claim) -> list[str]:
    """The numbers of a claim that names no source file and rests on supports."""
    if claim.claim_type not in _TYPES:
        return []
    shown = [t.raw for t in _stated(str(claim.claim_value or ""))]
    shown += [repr(n) for _, n in numeric_leaves(claim.value)]
    return [
        f"{raw} has no source: what the claim rests on was checked, not this "
        f"number; name its source_file"
        for raw in dict.fromkeys(shown)
    ]


# EOF
