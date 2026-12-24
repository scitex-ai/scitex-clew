#!/usr/bin/env python3
"""clew per-claim outcome -> evidence-report state + plain reason.

The four states are the contract's provider-neutral vocabulary
(``scitex-live-paper.evidence-report`` 1.x). The outcome names and codes are
clew's own (:mod:`scitex_clew._cli._exit_codes`); the code reported in
``provider_status`` is read from that module, never restated here.

An outcome this table does not know is reported ``not_supported`` with the raw
name as its reason, never ``supported``: an unknown verdict is not evidence.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from .._cli import _exit_codes as _codes
from .._levels._vocabulary import SUPPORTS_ONLY

__all__ = [
    "NOT_CHECKABLE",
    "NOT_SUPPORTED",
    "NO_EVIDENCE_GRAPH",
    "OUTCOME_STATES",
    "STATES",
    "SUPPORTED",
    "classify_outcome",
    "value_difference",
]

SUPPORTED = "supported"
NOT_SUPPORTED = "not_supported"
NOT_CHECKABLE = "not_checkable"
NO_EVIDENCE_GRAPH = "no_evidence_graph"
STATES = (SUPPORTED, NOT_SUPPORTED, NOT_CHECKABLE, NO_EVIDENCE_GRAPH)

#: clew outcome name -> (state, plain reason).
OUTCOME_STATES: Mapping[str, tuple[str, str]] = {
    "OK": (SUPPORTED, "the source and the run behind it are as recorded"),
    "VALUE_MISMATCH": (
        NOT_SUPPORTED,
        "value in source differs from the stated value",
    ),
    "HASH_MISMATCH": (
        NOT_SUPPORTED,
        "source changed after the claim was registered",
    ),
    "STALE_LINEAGE": (
        NOT_SUPPORTED,
        "source changed after the run (an input, script or run changed)",
    ),
    "EXTERNAL_MISSING": (
        NOT_SUPPORTED,
        "an input from outside the project is absent here, so the run "
        "cannot be checked",
    ),
    "ENV_NOT_REPRODUCIBLE": (
        NOT_SUPPORTED,
        "the recorded software environment cannot be reproduced from the record",
    ),
    "SOURCE_MISSING": (NOT_SUPPORTED, "the source file is missing"),
    "VERIFY_ERROR": (NOT_SUPPORTED, "verification could not complete"),
    "UNSOURCED": (NOT_SUPPORTED, "the lineage reaches no registered source"),
    "VALUE_UNCHECKED": (NOT_CHECKABLE, "no locator, value not checked"),
    "CHILD_PROCESS_UNRECORDED": (
        NOT_CHECKABLE,
        "a run started another program, and the files it read were not recorded",
    ),
    "READ_UNRECORDED": (
        NOT_CHECKABLE,
        "a run read a file that could not be recorded",
    ),
    "SUPPORT_FAILED": (NOT_SUPPORTED, "a claim it rests on does not hold"),
    "SUPPORT_MISSING": (NOT_SUPPORTED, "a claim it rests on is not registered"),
    "CLAIM_CYCLE": (NOT_SUPPORTED, "the claims it rests on lead back to it"),
    "UNSUPPORTED": (
        NO_EVIDENCE_GRAPH,
        "no evidence graph: it rests on no evidence claim",
    ),
    "NO_LINEAGE": (
        NO_EVIDENCE_GRAPH,
        "no evidence graph: the source has no recorded computation behind it",
    ),
    "UNVERIFIED": (
        NO_EVIDENCE_GRAPH,
        "no evidence graph: no source is linked to the claim",
    ),
}

#: clew's own VALUE_MISMATCH detail: ``value[<field>]: claimed X vs source Y``.
_VALUE_DIFF = re.compile(
    r"value\[[^\]]*\]: claimed (?P<claimed>\S+) vs source (?P<source>\S+)"
)

_CODE_BY_NAME: Mapping[str, int] = {name: code for code, name in _codes.NAMES.items()}


def value_difference(details: Iterable[str]) -> tuple[str, str] | None:
    """``(source value, claimed value)`` from clew's first differing value detail."""
    for detail in details:
        m = _VALUE_DIFF.search(str(detail))
        if m and m["claimed"] != m["source"]:
            return m["source"], m["claimed"]
    return None


#: Said of an OK claim only when its value was read from the source again; a
#: figure, or a number without a locator, has only its files checked.
VALUE_READ = "value and sources check out against the recorded run"

#: What ``_claim._locator.compare`` writes for every value it read again.
_VALUE_COMPARED = re.compile(r"value\[[^\]]*\]: claimed .+ vs source ", re.DOTALL)

#: Written by ``_claim._locator.check_claim_against_source`` for a PDF page.
_CITED_PAGE = re.compile(r"is cited to page (\d+) of ")


#: The only detail of a claim that has no source of its own and rests on others
#: (``_claim._support_pass.apply_support_status``).
_SUPPORTS_VERIFY = re.compile(r"All \d+ support\(s\) verify")


def _specific_reason(outcome: str, details: Iterable[str]) -> str | None:
    """A sharper reason read from clew's details (it only rephrases them)."""
    if outcome == "OK":
        found = [str(d) for d in details]
        if len(found) == 1 and _SUPPORTS_VERIFY.fullmatch(found[0]):
            return SUPPORTS_ONLY[0]
        if any(_VALUE_COMPARED.match(d) for d in found):
            return VALUE_READ
        return None
    if outcome == "VALUE_UNCHECKED":
        pages = {m[1] for d in details if (m := _CITED_PAGE.search(d))}
        if len(pages) == 1:
            return f"cites page {pages.pop()}; the value was not read from the page"
        return None
    if outcome != "VALUE_MISMATCH":
        return None
    diff = value_difference(details)
    if diff is None:
        return None
    return f"value in source differs: {diff[0]} in source vs {diff[1]} stated"


def classify_outcome(
    outcome: str, details: Iterable[str] = ()
) -> tuple[str, str, dict]:
    """``(state, reason, provider_status)`` for one clew per-claim outcome."""
    status = {"name": outcome, "code": _CODE_BY_NAME.get(outcome)}
    if outcome not in OUTCOME_STATES:
        return NOT_SUPPORTED, f"clew reported {outcome}", status
    state, reason = OUTCOME_STATES[outcome]
    return state, _specific_reason(outcome, details) or reason, status



def with_declared_step(reason: str, steps: int) -> str:
    """*reason* of a supported claim, saying that *steps* behind it were not re-run."""
    matched = "value matches" if reason == VALUE_READ else reason
    many = "one step was" if steps == 1 else f"{steps} steps were"
    return f"{matched}; {many} declared by hand and not re-run"


# EOF
