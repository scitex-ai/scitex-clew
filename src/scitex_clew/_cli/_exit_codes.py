#!/usr/bin/env python3
"""Nuanced, fail-loud exit codes for ``clew verify`` (claim-set mode).

Motivation
----------
Clew's value is making fabricated-then-claimed-success catchable. A
solver agent can register Clew claims that point at a hand-written
``results.json`` and then print ``DONE`` — but those claims are
``status="registered"`` with ``verified_at=NULL`` and no ``@stx.session``
computation behind the source. Recording that (lack of) provenance is
not enough on its own; ``clew verify`` must *fail loud* with a distinct,
machine-actionable exit code per outcome so a harness can gate ``DONE``
on it.

The contract
------------
A solver MUST run ``clew verify [--strict]`` before signalling ``DONE``.
``DONE`` is legitimate **only** on exit ``0`` (:data:`OK`). Any nonzero
exit means the agent must emit an honest abstention (``null`` + reason)
per the scitexification honest-grounding rule rather than claim success.

Codes
-----
The codes are spread out (10+) so they never collide with click's usage
error (exit ``2``) or a generic Python traceback (exit ``1``). They are a
stable, documented contract — downstream harnesses branch on the integer.

============  =====  ====================================================
Constant      Code   Meaning
============  =====  ====================================================
OK            0      Every registered claim is source-verified (its value
                     hashes to a recorded source). In ``--strict`` mode,
                     every source additionally has upstream
                     ``@stx.session`` lineage (chain verified).
NO_CLAIMS     20     No claims registered at all. There is nothing to
                     stand behind a ``DONE`` — treat as a hard failure for
                     a task that was supposed to produce verifiable claims.
UNVERIFIED    10     Claims exist but at least one is registered-but-
                     unverified: ``verified_at`` is NULL / no source is
                     linked / it never went through a verification pass.
                     THIS IS THE FABRICATION CASE (hand-coded metrics with
                     no computation behind them).
HASH_MISMATCH 12     At least one claim's source file changed after the
                     claim was registered (stored hash != current hash).
                     The artifact was edited / regenerated out of band.
SOURCE_MISSING 11    At least one claim's source file is gone (deleted or
                     never written).
NO_LINEAGE    13     ``--strict`` only: a claim's source hashes fine but
                     has NO upstream computation lineage — it is a
                     hand-written leaf (e.g. a hand-edited ``results.json``)
                     with no ``@stx.session`` / processing chain. Source
                     integrity is intact but provenance is absent.
CITATION_STUB 14     At least one ``\\cite{}`` key resolves to a scholar
                     STUB (note="Auto-generated stub" / journal="Pending
                     scitex-scholar metadata lookup" / no DOI) — a
                     hallucinated / placeholder reference. THE FLAGSHIP
                     "一発アウト" catch (per-key status ``stub``).
CITATION_UNRESOLVED 15  At least one cited key has no confirmed real
                     source yet — registered but scholar has not resolved
                     it to a DOI-bearing source (per-key status
                     ``unverified``).
STALE_LINEAGE 18     A claim's source hashes fine and HAS recorded
                     ``@stx.session`` lineage, but that lineage no longer
                     holds: an upstream input / output / script changed
                     since it was recorded, or a run in it FAILED. The
                     claimed value may no longer follow from its inputs.
                     Fires in BOTH default and ``--strict`` mode (a
                     stale claim is never reported verified).
VERIFY_ERROR  19     Verification of a claim could not complete (the
                     lineage walk raised, or a declared source locator
                     could not be read). Never reported OK: an unchecked
                     claim is not a verified claim.
VALUE_MISMATCH 21    The claim carries ``source_keys`` and a value
                     read from the source at that locator disagrees with
                     ``claim_value`` beyond the declared tolerance.
EXTERNAL_MISSING 22  The claim's lineage depends on an input read from
                     OUTSIDE the project (a shared dataset, a sibling
                     project's output, a symlink target) that is absent on
                     this machine, and nothing else in the lineage failed.
                     Not stale — unverifiable here: mount/restore the data
                     at its recorded path, then verify again.
ENV_NOT_REPRODUCIBLE 23  The claim's lineage holds, but a distribution its
                     runs imported is not reproducible from the record: it
                     was installed from a local directory / local archive /
                     editable source / VCS rather than a package index, its
                     installed files were edited after installation, or the
                     same version installed here has other content (another
                     fingerprint). Re-installing ``name==version`` from the
                     index would run other code. WARNING by default (the
                     recorded hashes still hold on this machine — nothing
                     recorded is false); ``--strict`` makes it an ERROR
                     unless the project config sets its severity
                     explicitly (``env_not_reproducible``).
VALUE_UNCHECKED 24   A claim states a value (a structured ``value``, or a
                     number in a value/statistic claim's text) but declares
                     no ``source_keys``, and searching its structured source
                     did not find that value at exactly one location. Nothing
                     contradicts the value; nothing checked it either. A
                     WARNING by default, an ERROR under ``--strict`` (the
                     same posture as NO_LINEAGE: absent evidence, not a
                     contradiction). Fix: declare ``source_keys``.
EXCEPTION     25     A claim verifies, but its lineage passes through a step
                     declared by hand (an ``exception`` node, e.g. an
                     offline run ingested from a manifest) that was not
                     re-run or checked automatically. The claim reads
                     ``exception``, not ``verified``. A WARNING by default,
                     ALSO under ``--strict`` (the exception is allowed but
                     always reported, with its declared reason); severity
                     key ``exception``, or ``--fail-on-exception``, makes
                     it an ERROR.
CITATION_UNLINKED 16  At least one ``\\cite{}`` key present in the
                     manuscript has no clew citation node at all — never
                     registered by scholar and nothing to judge it against
                     (per-key status ``unknown``).
SUPPORT_FAILED 26    A claim it rests on (its ``supports``) fails; the detail
                     names the failing upstream id and the path to it.
SUPPORT_MISSING 27   A support names no registered claim, citation or file.
CLAIM_CYCLE   28     The claim's supports lead back to itself.
UNSUPPORTED   29     Opt-in (``--require-support TYPE`` / config
                     ``verify.require_support``): a claim of that type rests
                     on nothing (no supports). An error when enabled.
CITATION_ABSENT 30   ``clew bundle rerun --strict`` only: a cited DOI was
                     looked up again and the resolver answered, but the
                     record is gone, now resolves to another DOI, or
                     changed since export (re-check state ``absent``). A
                     resolver that could not answer (``unavailable``) is not
                     evidence of absence and never fires it. Without
                     ``--strict`` it is only reported; under ``--strict`` it
                     is an ERROR unless the project config sets
                     ``citation_absent`` explicitly.
CHILD_PROCESS_UNRECORDED 31  The claim's lineage holds, but a run in it
                     started another program (``subprocess``, ``os.system``,
                     a multiprocessing worker). clew records the files the
                     run itself opens, not those the program read, so a
                     change to them would not be noticed. WARNING by default;
                     ``--strict`` makes it an ERROR unless the project config
                     sets ``child_process_unrecorded`` explicitly. Fix: read
                     the file in the run through ``stx.io.load``, or call
                     ``clew.record_input(path, read_by=PROGRAM)`` for each
                     file the program reads. Runs recorded before clew noted
                     child processes never fire it (nothing is known).
READ_UNRECORDED  32  The claim's lineage holds, but a run in it read a file
                     that clew noticed and could not record: compiled code
                     opened a file too large to hash automatically, or the
                     system dropped events. WARNING by default; ``--strict``
                     makes it an ERROR unless the project config sets
                     ``read_unrecorded`` explicitly. Fix: call
                     ``clew.record_input(path)`` in the run, and run again.
LINT_ERROR    33     ``--lint`` only: the SciTeX linter found an error in a
                     file behind a claim, or could not check the project (not
                     importable, a rule package missing, no files, a file that
                     does not parse). WARNING by default; ``--strict`` makes it
                     an ERROR unless the project config sets ``lint_error``.
                     Never fires without ``--lint``.
============  =====  ====================================================

When more than one failure class is present across the claim set, the
single returned code is the highest-severity one per :data:`SEVERITY`
(see :func:`worst_code`). Severity is ordered by "what the agent must fix
first": tampering / missing artifacts (hard integrity failures) outrank
the never-computed fabrication case, which outranks missing lineage,
which outranks the empty set.
"""

from __future__ import annotations

from collections.abc import Iterable

# --- The documented contract ------------------------------------------------
OK: int = 0
UNVERIFIED: int = 10
SOURCE_MISSING: int = 11
HASH_MISMATCH: int = 12
NO_LINEAGE: int = 13
# Citation gate (``\cite`` -> scholar-verified source). The per-key status
# vocabulary {verified, stub, unverified, unknown} (returned by
# :func:`scitex_clew.verify_citations`) reduces onto these aggregate codes:
#   stub       -> CITATION_STUB        (hallucinated / auto-generated stub)
#   unverified -> CITATION_UNRESOLVED  (cited but no confirmed real source)
#   unknown    -> CITATION_UNLINKED    (cited key with no clew citation node)
CITATION_STUB: int = 14
CITATION_UNRESOLVED: int = 15
CITATION_UNLINKED: int = 16
# Registered-source gate: a claim is link-hash-verified but its provenance
# chain reaches NO registered source (see :mod:`scitex_clew._sources`). The
# gate colour is amber, but it still FAILS the run (colour != exit severity).
# Outranked by the hard integrity failures (mismatch/missing) per the status
# precedence; only fires when the gate is active (a non-empty valid manifest).
UNSOURCED: int = 17
# A claim's recorded lineage exists but no longer verifies (changed upstream
# input / failed run). Distinct from NO_LINEAGE (no lineage at all).
STALE_LINEAGE: int = 18
# Verification itself failed (e.g. the lineage walk raised): never OK.
VERIFY_ERROR: int = 19
NO_CLAIMS: int = 20
# The claimed value disagrees with the value read at one of its source_keys.
VALUE_MISMATCH: int = 21
# The claim's lineage reads a file from OUTSIDE the project that is absent on
# this machine (and nothing else failed). Distinct from STALE_LINEAGE: nothing
# recorded changed, the dependency is simply not here.
EXTERNAL_MISSING: int = 22
# The lineage holds but a distribution its runs imported cannot be reinstalled
# from the record (not from an index / edited after install / other content
# here under the same version). Warning by default; --strict -> error.
ENV_NOT_REPRODUCIBLE: int = 23
# The claim states a value with no locator that a search of its source could
# not justify: unchecked, not contradicted (warning; --strict makes it fatal).
# 23 is ENV_NOT_REPRODUCIBLE (scitex-clew PR #204).
VALUE_UNCHECKED: int = 24
# The claim verifies, but its lineage passes through a step declared by hand
# (an ``exception`` node, e.g. an offline run ingested from a manifest): that
# step was not re-run or checked automatically. A warning by default, in both
# modes — the exception is allowed but always reported; set the ``exception``
# severity to ``error`` (``clew verify --fail-on-exception``) to refuse it.
EXCEPTION: int = 25
# Claim-to-claim supports (scitex_clew._claim._supports): an upstream fails,
# is not registered, or the supports form a cycle; UNSUPPORTED is opt-in.
SUPPORT_FAILED: int = 26
SUPPORT_MISSING: int = 27
CLAIM_CYCLE: int = 28
UNSUPPORTED: int = 29
# `clew bundle rerun --strict`: a cited record the resolver no longer holds
# (gone / moved to another DOI / changed). Reported only without --strict.
CITATION_ABSENT: int = 30
# The lineage holds, but a run in it started a program whose reads clew did not
# record: a change to those files goes unnoticed. Warning; --strict -> error.
CHILD_PROCESS_UNRECORDED: int = 31
# The lineage holds, but a run in it read a file that was noticed and not
# recorded (too large to hash, or events were lost). Warning; --strict -> error.
READ_UNRECORDED: int = 32
# `clew verify --lint`: the linter found an error in a file behind a claim, or
# did not check the project. Warning; --strict -> error.
LINT_ERROR: int = 33

# Human-readable name per code (for summaries / JSON payloads).
NAMES: dict[int, str] = {
    OK: "OK",
    UNVERIFIED: "UNVERIFIED",
    SOURCE_MISSING: "SOURCE_MISSING",
    HASH_MISMATCH: "HASH_MISMATCH",
    NO_LINEAGE: "NO_LINEAGE",
    CITATION_STUB: "CITATION_STUB",
    CITATION_UNRESOLVED: "CITATION_UNRESOLVED",
    CITATION_UNLINKED: "CITATION_UNLINKED",
    UNSOURCED: "UNSOURCED",
    STALE_LINEAGE: "STALE_LINEAGE",
    VERIFY_ERROR: "VERIFY_ERROR",
    NO_CLAIMS: "NO_CLAIMS",
    VALUE_MISMATCH: "VALUE_MISMATCH",
    EXTERNAL_MISSING: "EXTERNAL_MISSING",
    ENV_NOT_REPRODUCIBLE: "ENV_NOT_REPRODUCIBLE",
    VALUE_UNCHECKED: "VALUE_UNCHECKED",
    EXCEPTION: "EXCEPTION",
    SUPPORT_FAILED: "SUPPORT_FAILED",
    SUPPORT_MISSING: "SUPPORT_MISSING",
    CLAIM_CYCLE: "CLAIM_CYCLE",
    UNSUPPORTED: "UNSUPPORTED",
    CITATION_ABSENT: "CITATION_ABSENT",
    CHILD_PROCESS_UNRECORDED: "CHILD_PROCESS_UNRECORDED",
    READ_UNRECORDED: "READ_UNRECORDED",
    LINT_ERROR: "LINT_ERROR",
}

# One-line reason per code (printed in the human summary; embedded in JSON).
REASONS: dict[int, str] = {
    OK: "all registered claims are source-verified",
    UNVERIFIED: (
        "claims registered but not verified (verified_at is null / no "
        "computation behind the source) — possible fabrication"
    ),
    SOURCE_MISSING: "a claim's source file is missing",
    HASH_MISMATCH: "a claim's source file changed since registration (hash mismatch)",
    NO_LINEAGE: (
        "a claim's source has no upstream @stx.session lineage "
        "(hand-written leaf) — strict mode"
    ),
    CITATION_STUB: (
        "a cited source is a scholar stub (auto-generated / journal pending "
        "/ no DOI) — a hallucinated or placeholder reference"
    ),
    CITATION_UNRESOLVED: (
        "a cited key has no confirmed real source yet "
        "(registered but not resolved to a DOI-bearing source)"
    ),
    CITATION_UNLINKED: (
        "a cited key has no clew citation node at all (never registered by scholar)"
    ),
    UNSOURCED: (
        "a claim is link-hash-verified but its provenance chain reaches no "
        "registered source (ungrounded) — register the source or ground the "
        "chain"
    ),
    STALE_LINEAGE: (
        "a claim's recorded lineage no longer holds (an upstream input, "
        "output or script changed, or a run in it failed) — re-run the "
        "pipeline"
    ),
    VERIFY_ERROR: (
        "a claim's verification could not complete (lineage walk or source "
        "locator read raised) — it is NOT verified"
    ),
    VALUE_MISMATCH: (
        "a claim's value disagrees with the value read from its source at the "
        "declared locator (beyond tolerance)"
    ),
    NO_CLAIMS: "no claims registered — nothing to verify",
    EXTERNAL_MISSING: (
        "a claim's lineage depends on a file outside the project that is "
        "missing on this machine — restore/mount it at its recorded path"
    ),
    ENV_NOT_REPRODUCIBLE: (
        "a distribution a claim's runs imported is not reproducible from the "
        "record (installed from a local build / edited after install / other "
        "content here under the same version) — install it from an index and "
        "re-run"
    ),
    VALUE_UNCHECKED: (
        "a claim states a number or value that was compared with nothing — the "
        "detail names it: declare source_keys, register the number in value, or "
        "take it out of the text"
    ),
    EXCEPTION: (
        "a claim's lineage passes through a hand-declared step (an exception "
        "node, e.g. an offline run) that was not re-run or checked "
        "automatically — its declared reason is reported"
    ),
    SUPPORT_FAILED: "a claim this claim rests on does not verify",
    SUPPORT_MISSING: "a claim's support names nothing registered",
    CLAIM_CYCLE: "a claim's supports lead back to itself (a cycle)",
    UNSUPPORTED: "a claim of a type that must rest on evidence has no supports",
    CITATION_ABSENT: (
        "a cited reference is no longer in the DOI database (removed, moved "
        "to another DOI, or changed since export)"
    ),
    CHILD_PROCESS_UNRECORDED: (
        "a run behind a claim started another program, and the files that "
        "program read were not recorded — read them in the run through "
        "stx.io.load, or declare each with clew.record_input(path, "
        "read_by=PROGRAM), and re-run"
    ),
    READ_UNRECORDED: (
        "a run behind a claim read a file that could not be recorded — "
        "declare it with clew.record_input(path), and re-run"
    ),
    LINT_ERROR: (
        "the linter found an error in a file behind a claim, or could not "
        "check the project — see the lint section"
    ),
}

# Severity ranking: higher wins when several failure classes co-occur.
# Ordered by "what the agent must fix first". Citation failures rank above the
# value-integrity failures: a hallucinated source (CITATION_STUB) is the
# flagship "一発アウト" catch and should be the reported code when it co-occurs.
# UNSOURCED sits just above NO_LINEAGE and below the fabrication/integrity
# failures: a hash-failing OR never-verified claim reports its stronger code,
# never the amber source-gate one. This mirrors the status-colour precedence
# (mismatch/missing outrank unsourced).
SEVERITY: dict[int, int] = {
    OK: 0,
    # About the scripts, not about a claim: every finding on a claim wins.
    LINT_ERROR: 1,
    NO_CLAIMS: 2,
    # A declared exception is the weakest finding: everything checked holds,
    # one step was declared by hand instead of checked.
    EXCEPTION: 3,
    # Absent evidence ranks next: an unchecked value below a missing
    # lineage.
    VALUE_UNCHECKED: 4,
    NO_LINEAGE: 5,
    # The weakest failure that is not about the claim set itself: the lineage
    # holds; only a replay elsewhere is at risk.
    ENV_NOT_REPRODUCIBLE: 6,
    # The lineage holds as far as it was recorded, but part of it was not.
    CHILD_PROCESS_UNRECORDED: 7,
    READ_UNRECORDED: 8,
    UNSOURCED: 9,
    UNSUPPORTED: 10,
    UNVERIFIED: 11,
    SUPPORT_MISSING: 12,
    EXTERNAL_MISSING: 13,
    # Below the claim's own failures: fix this claim first, then upstream.
    SUPPORT_FAILED: 14,
    STALE_LINEAGE: 15,
    CLAIM_CYCLE: 16,
    VERIFY_ERROR: 17,
    VALUE_MISMATCH: 18,
    SOURCE_MISSING: 19,
    HASH_MISMATCH: 20,
    # A cited record that has since disappeared ranks below the citation
    # failures of the manuscript itself.
    CITATION_ABSENT: 21,
    CITATION_UNLINKED: 22,
    CITATION_UNRESOLVED: 23,
    CITATION_STUB: 24,
}


def worst_code(codes: Iterable[int]) -> int:
    """Return the highest-severity code from ``codes`` (``OK`` if empty)."""
    worst = OK
    for code in codes:
        if SEVERITY.get(code, 0) > SEVERITY.get(worst, 0):
            worst = code
    return worst


def name_of(code: int) -> str:
    """Human-readable name for ``code`` (falls back to ``CODE_<n>``)."""
    return NAMES.get(code, f"CODE_{code}")


def reason_of(code: int) -> str:
    """One-line reason string for ``code`` (empty if unknown)."""
    return REASONS.get(code, "")


# The per-pattern severity layer lives in ._severity (512-line limit), which
# imports the codes above. Its names resolve here lazily (PEP 562), so
# ``from ._exit_codes import Severity`` keeps working without an import cycle.
_SEVERITY_NAMES = frozenset(
    {
        "CODE_BY_KEY",
        "DEFAULT_SEVERITY",
        "KEY_BY_CODE",
        "Severity",
        "classify_exit",
        "resolve_severity",
    }
)


def __getattr__(name: str):
    if name in _SEVERITY_NAMES:
        from . import _severity

        return getattr(_severity, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    *NAMES.values(),  # every code constant, by its own name
    "NAMES",
    "REASONS",
    "SEVERITY",
    "name_of",
    "reason_of",
    "worst_code",
    # Also importable from here (lazily, see __getattr__): the ._severity
    # names CODE_BY_KEY, DEFAULT_SEVERITY, KEY_BY_CODE, Severity,
    # classify_exit, resolve_severity.
]

# EOF
