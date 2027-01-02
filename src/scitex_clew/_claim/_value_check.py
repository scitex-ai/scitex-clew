#!/usr/bin/env python3
"""The value half of claim verification: is the claimed value the source's?

``verify_claim`` checks a claim's source FILE (hash, lineage); this module
checks the claimed VALUE, in three steps, each recorded in
``result["value_checks"]`` / ``result["details"]``:

1. **Text vs registered value** (:func:`text_value_checks`). The manuscript
   shows ``claim_value``; the source check compares the structured
   ``value``. When both are registered they must state the same numbers —
   otherwise a drifted manuscript number verifies against a correct
   registration. Disagreement -> ``VALUE_MISMATCH``.
2. **Located value vs source** (``source_keys``; see
   :mod:`scitex_clew._claim._locator`). Disagreement -> ``VALUE_MISMATCH``;
   an unreadable locator -> ``VERIFY_ERROR``; a PDF page, whose value is not
   read -> ``VALUE_UNCHECKED``.
3. **No locator**: the value is justified by a unique match in the source
   or reported as unchecked (see :mod:`scitex_clew._claim._justify`) ->
   ``VALUE_UNCHECKED``, a warning by default and an error under
   ``--strict``. Never silent.
4. **The rest of the claim**: a number in the text that no registered value
   states, a value written in words, a field without a locator (see
   :mod:`scitex_clew._claim._coverage`) -> ``VALUE_UNCHECKED``.
"""

from __future__ import annotations

__all__ = ["check_claim_value", "text_value_checks"]


def text_value_checks(claim) -> list[dict]:
    """Does the display text (``claim_value``) state the registered ``value``?

    Rule: when a claim registers BOTH a display string and a structured
    ``value``, every numeric leaf of ``value`` must be written in the text —
    as a number that agrees within the claim's declared tolerance, else
    within the precision the TEXT wrote it with (``"0.25"`` agrees with
    0.2534; ``"25%"`` with 0.253 or 25.3; ``"1.2 × 10^-3"`` with 0.00121).
    Formats: plain, scientific, ``× 10^n`` / LaTeX ``\\times 10^{n}``,
    thousands separators, ``%`` / ``\\%``; a number after ``±`` is an
    uncertainty and never stands for the value. So ``value`` should hold the
    numbers the sentence states; other data belongs in ``metadata``.

    Not compared (returns ``[]``): no structured value, no text, or a text
    that writes no number at all (a label such as ``"AUC"``; reported as
    unchecked by :mod:`._coverage`). A string
    ``value`` must appear in the text verbatim (case-insensitive).
    """
    if claim.value is None or claim.claim_value is None:
        return []
    from ._numbers import numeric_leaves, parse_numbers, text_agrees_with

    text = str(claim.claim_value)
    if isinstance(claim.value, str):
        ok = claim.value.strip().lower() in text.lower()
        verb = "states" if ok else "does not state"
        return [
            {
                "field": "text",
                "ok": ok,
                "error": False,
                "detail": f"claim text {text!r} {verb} the registered value "
                f"{claim.value!r}",
            }
        ]
    points = [t for t in parse_numbers(text) if not t.uncertainty]
    if not points:
        return []
    # "患者は3.2万人" with 32000: the unit is not read, so nothing is contradicted.
    unsure = all(t.unsure for t in points)
    tolerance = claim.tolerance or {}
    how = "declared" if tolerance else "implied by the text's precision"
    checks = []
    leaves = numeric_leaves(claim.value)
    # "0.91 ± 0.02" states two registered numbers; a lone value is never the ±.
    several = len(leaves) > 1 and any(
        text_agrees_with(text, n, tolerance) for _, n in leaves
    )
    for path, number in leaves:
        hit = text_agrees_with(text, number, tolerance, uncertainties=several)
        if hit is not None:
            detail = (
                f"claim text {text!r} states the registered value {number!r} "
                f"(as {hit.raw}; tolerance {how})"
            )
        elif unsure or any(t.may_be_dash(number, tolerance) for t in points):
            detail = (
                f"value unchecked: a number of claim text {text!r} may carry a "
                f"scale or a dash that is not read; none agrees with {number!r}"
            )
        else:
            detail = (
                f"claim text {text!r} disagrees with the registered value "
                f"{number!r}: no number written in the text agrees "
                f"(tolerance {how})"
            )
        check = {
            "field": "text" if path == "." else f"text{path}",
            "ok": hit is not None,
            "error": False,
            "detail": detail,
        }
        if detail.startswith("value unchecked"):
            check["unchecked"] = True
        checks.append(check)
    return checks


def _record(result: dict, checks: list[dict]) -> None:
    result["value_checks"] = result.get("value_checks", []) + checks
    result["details"].extend(f"value[{c['field']}]: {c['detail']}" for c in checks)
    unchecked = [c["detail"] for c in checks if c.get("unchecked")]
    if unchecked:
        result["value_unchecked"] = result.get("value_unchecked", []) + unchecked


def check_claim_value(claim, result: dict) -> str | None:
    """Run the value checks for ``claim`` into ``result``, then list what the
    claim says beyond them (:func:`._coverage.unchecked_statements`).

    Returns the claim status to stop verification with (``"mismatch"`` for a
    contradicted value, ``"suspect"`` for an unreadable locator), or ``None``
    to go on to the lineage check. A value that could only be left unchecked
    sets ``result["value_unchecked"]`` and does not stop.
    """
    status = _check_registered(claim, result)
    if status is not None:
        return status
    from ._coverage import unchecked_statements

    verbatim = any(
        c["ok"] and c["detail"].endswith("(exact match)")
        for c in result.get("value_checks", [])
    )
    loose = unchecked_statements(claim, verbatim)
    if loose:
        result["details"].extend(f"value[text]: unchecked: {line}" for line in loose)
        result["value_unchecked"] = result.get("value_unchecked", []) + loose
    if result.get("value_unchecked"):
        result.pop("value_verified", None)
    return None


def _check_registered(claim, result: dict) -> str | None:
    text_checks = text_value_checks(claim)
    if text_checks:
        _record(result, text_checks)
        if not all(c["ok"] or c.get("unchecked") for c in text_checks):
            result["value_verified"] = False
            return "mismatch"

    if claim.source_keys:
        from ._locator import check_claim_against_source

        checks = check_claim_against_source(
            claim.checked_value,
            claim.source_file,
            claim.source_keys,
            claim.tolerance or {},
        )
        _record(result, checks)
        if any(c["error"] for c in checks):
            # Could not READ a located value: unverifiable, never OK.
            result["value_error"] = "; ".join(c["detail"] for c in checks if c["error"])
            return "suspect"
        unchecked = [c["detail"] for c in checks if c.get("unchecked")]
        agrees = all(c["ok"] for c in checks if not c.get("unchecked"))
        if not unchecked or not agrees:
            result["value_verified"] = agrees
        return None if agrees else "mismatch"

    from ._justify import justify_by_search, states_a_value

    if not states_a_value(claim):
        return None
    checks = justify_by_search(claim, claim.tolerance or {})
    if not any(c["field"] != "note" for c in checks):
        checks.append(
            {
                "field": ".",
                "ok": False,
                "error": False,
                "unchecked": True,
                "matched_by": "search",
                "locator": None,
                "detail": "value unchecked: the claim states no number or "
                "string clew can search for, and has no source_keys",
            }
        )
    _record(result, checks)
    return None


# EOF
