#!/usr/bin/env python3
"""Value and record of a checked claim, as two separate facts.

One outcome name cannot say both whether the number is right and whether
anyone knows how its file was made: a right number whose file came from no
recorded run ends as ``NO_LINEAGE``, an error under ``--strict``, and reads as
"wrong". Every machine answer of a claim check therefore carries ``facts``::

    {"value":  "matches" | "differs" | "not checked",
     "record": "found" | "none known",
     "sentence": what holds, and what to do}

The facts change no outcome, severity or exit code.
"""

from __future__ import annotations

__all__ = ["claim_facts"]

MATCHES, DIFFERS, NOT_CHECKED = "matches", "differs", "not checked"
FOUND, NONE_KNOWN = "found", "none known"

_RECORD_IT = (
    "How the file was made is not recorded: run the script as a recorded "
    "session and register the claim again."
)


def _value(result: dict) -> str:
    """What the check found out about the claimed value itself."""
    if result.get("value_verified") is False:
        return DIFFERS
    compared = [c for c in result.get("value_checks") or [] if c["field"] != "note"]
    # The text agreeing with the registered value says nothing about the file.
    from_file = [c for c in compared if not _is_text_check(c)]
    if (
        from_file
        and all(c["ok"] for c in from_file)
        and not result.get("value_unchecked")
        and "value_error" not in result
    ):
        return MATCHES
    return NOT_CHECKED


def _is_text_check(check: dict) -> bool:
    """A check of ``claim_value`` against ``value`` (no file was read)."""
    return check["detail"].startswith("claim text ")


def _record(result: dict, db) -> str:
    """Whether a recorded run is known to have written the claim's file."""
    status = result.get("chain_status")
    if status is not None and status != "error":
        return NONE_KNOWN if status == "no_lineage" else FOUND
    source = result["claim"].get("source_file")
    if not source or result.get("provenance_gap"):
        return NONE_KNOWN
    # The check stopped before the lineage: ask the store.
    return FOUND if db.find_producer_records([source]).get(source) else NONE_KNOWN


def _sentence(result: dict, value: str, record: str) -> str:
    claim = result["claim"]
    if not claim.get("source_file"):
        return _without_file(result)
    if result.get("source_reference_error") or claim.get("status") == "missing":
        return (
            "The value was not checked, because a file it rests on is missing or "
            "cannot be read: restore it, or run the script that writes it."
        )
    if result.get("provenance_gap"):
        return (
            "The value was not checked, because its file was saved while the "
            "store could not be reached: save the file again."
        )
    if value == DIFFERS:
        failed = [c for c in result.get("value_checks") or [] if not c["ok"]]
        if any(_is_text_check(c) for c in failed):
            return (
                "The number in the text is not the registered value: correct the "
                "text, or register the claim again with the right value."
            )
        return (
            "The value differs from its source: correct the text, or register "
            "the claim again with the right value."
        )
    if not result.get("source_verified"):
        return (
            "The value was not checked, because its file changed after the claim "
            "was registered: read the value from the file again and register the "
            "claim again."
        )
    if "value_error" in result:
        first = (
            "The value was not checked, because the place named in source_keys "
            "cannot be read: correct source_keys."
        )
    elif value == MATCHES:
        first = "The value matches its file."
    elif result.get("value_unchecked"):
        first = (
            "The value was not compared with its file: name its place in the "
            "file with source_keys."
        )
    else:
        first = "The file is as it was registered; the claim names no value to compare."
    return f"{first} {_about_record(result, record)}"


def _about_record(result: dict, record: str) -> str:
    if result.get("chain_status") == "error":
        return "The record of how the file was made could not be checked: see details."
    if record == NONE_KNOWN:
        return _RECORD_IT
    if result.get("external_only"):
        return (
            "The run that made the file is recorded, but a file it read from "
            "outside the project is not on this machine: restore it and verify again."
        )
    if result.get("chain_status") and not result.get("chain_verified"):
        return (
            "The run that made the file is recorded, but the record no longer "
            "holds (a file or script changed, or a run failed): run the script again."
        )
    return "The run that made the file is recorded."


def _without_file(result: dict) -> str:
    supports = result.get("supports")
    if supports:
        if all(s["outcome"] == "OK" for s in supports):
            return "The claim names no file; what it rests on holds."
        return (
            "The claim names no file, and something it rests on does not hold: "
            "see supports."
        )
    if result.get("source_references"):
        if all(r["status"] == "verified" for r in result["source_references"]):
            return "The claim points at places in files, and those files are unchanged."
        return (
            "The claim points at places in files that changed or are missing: "
            "restore them, or register the claim again."
        )
    return (
        "The claim names no file, so nothing was checked: register it again with "
        "its source file."
    )


def claim_facts(result: dict, db) -> dict:
    """The ``facts`` of one finished ``verify_claim`` result."""
    value, record = _value(result), _record(result, db)
    return {
        "value": value,
        "record": record,
        "sentence": _sentence(result, value, record),
    }


# EOF
