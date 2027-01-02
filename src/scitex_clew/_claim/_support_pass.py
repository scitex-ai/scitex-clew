#!/usr/bin/env python3
"""One verification pass over claims and the claims they rest on.

:class:`VerifyPass` verifies a claim's own sources (:func:`._verify.verify_claim`),
then each of its supports (:mod:`._supports`), upstream first, depth-first
with memoisation: every claim is verified once per pass however many claims
rest on it, which is a topological order of the support graph. The outcome is
the worse of the claim's own check and its supports':

* ``SUPPORT_FAILED`` -- an upstream claim fails (at ERROR severity), a cited
  reference fails its check, or a pinned code/config file changed or is gone.
  The finding names the failing upstream and the path to it
  (``conclusion -> stat_a -> value_b``).
* ``SUPPORT_MISSING`` -- the entry names no registered claim or citation.
* ``CLAIM_CYCLE`` -- the claim's supports lead back to it (each claim on the
  cycle gets it; a claim that rests on a cycle gets ``SUPPORT_FAILED``).

Clew checks the chain of evidence, not whether the inference from it holds.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .._cli._exit_codes import (
    CHILD_PROCESS_UNRECORDED,
    CLAIM_CYCLE,
    CODE_BY_KEY,
    ENV_NOT_REPRODUCIBLE,
    EXCEPTION,
    OK,
    READ_UNRECORDED,
    SUPPORT_FAILED,
    SUPPORT_MISSING,
    UNSOURCED,
    UNSUPPORTED,
    VALUE_UNCHECKED,
    Severity,
    name_of,
    resolve_severity,
    worst_code,
)
from ._classify import _classify_own
from ._model import CLAIM_TYPES, Claim
from ._supports import CITE_PREFIX, FILE_PREFIX, legacy_name, resolve_file

__all__ = [
    "ClaimOutcome",
    "VerifyPass",
    "apply_support_status",
    "resolve_require_support",
]


#: Findings a claim reports besides its outcome, in the order they are asked.
_REPORTED = (
    ("child_processes", CHILD_PROCESS_UNRECORDED),
    ("unrecorded_reads", READ_UNRECORDED),
    ("environment_findings", ENV_NOT_REPRODUCIBLE),
    ("exceptions", EXCEPTION),
)


@dataclass
class ClaimOutcome:
    """One claim's verdict within a pass."""

    claim: Claim
    result: dict
    code: int
    #: Status override from a gate (``exception`` / ``unsourced``), else None.
    status: str | None = None
    #: Patterns surfaced at WARNING severity (they do not set ``code``).
    warnings: list[int] = field(default_factory=list)
    #: Claim ids from this claim down to the upstream whose failure this is
    #: (empty when the failure is the claim's own).
    path: list[str] = field(default_factory=list)
    #: The root cause in words, e.g. ``"value_b (HASH_MISMATCH)"``.
    cause: str = ""


def resolve_require_support(require_support, config=None) -> frozenset[str]:
    """Claim types that must rest on supports: the argument, else the config."""
    if require_support is None:
        from .._core import load_config

        cfg = load_config(explicit=config)
        require_support = (cfg.get("verify") or {}).get("require_support") or ()
    if isinstance(require_support, str):
        require_support = [require_support]
    types = frozenset(str(t).strip().lower() for t in require_support)
    unknown = sorted(types - set(CLAIM_TYPES))
    if unknown:
        raise ValueError(
            f"require_support: unknown claim type(s) {unknown}; valid: {list(CLAIM_TYPES)}"
        )
    return types


def _finding(entry, kind, outcome, detail, path=(), upstream=None, cause=None) -> dict:
    return {
        "cause": cause or detail,
        "entry": entry,
        "kind": kind,
        "outcome": outcome,
        "upstream_outcome": upstream,
        "path": list(path),
        "detail": detail,
    }


def single_verdict(result: dict) -> tuple[bool, str]:
    """``(passes, outcome name)`` of one finished ``verify_claim`` result.

    The verdict ``clew verify`` gives this claim: same classification, gates
    and severities.
    """
    from ._classify import _classify_claim
    from ._model import _resolve_claim

    verify_pass = VerifyPass()
    claim = _resolve_claim(result["claim"]["claim_id"], verify_pass.db)
    o = ClaimOutcome(claim, result, _classify_claim(result, strict=False))
    verify_pass._apply_gates(o)
    return not verify_pass._fails(o.code), name_of(o.code)


class VerifyPass:
    """Verify claims and their supports once each (see the module docstring)."""

    def __init__(
        self,
        *,
        strict: bool = False,
        severities=None,
        require_support=None,
        hash_cache: dict | None = None,
        env_cache: dict | None = None,
        record_status: Callable[[Claim, str], None] | None = None,
    ) -> None:
        from .._chain._hash_cache import new_hash_cache
        from .._chain._pass_cache import pass_records
        from .._db import get_db

        self.record_status = record_status
        self.strict = strict
        self.severities = severities or resolve_severity(strict=strict)
        self.require_support = resolve_require_support(require_support)
        self.db = get_db()
        self.hash_cache = hash_cache if hash_cache is not None else new_hash_cache()
        self.chain_cache: dict = {}
        self.env_cache = env_cache if env_cache is not None else {}
        self.records = pass_records(self.db)
        if hasattr(self.records, "reports_notes"):
            self.records.reports_notes = True  # the result of each claim has them
        self._memo: dict[str, ClaimOutcome] = {}
        self._stack: list[str] = []
        self._cycle: set[str] = set()
        self._claims: dict[str, Claim] | None = None
        self._names: dict[str, str] = {}
        self._citations: dict | None = None
        self._manifest = False  # not loaded yet

    # -- lookups (read once per pass) ------------------------------------
    def _index(self) -> dict[str, Claim]:
        if self._claims is None:
            from ._register import list_claims

            self._claims = {c.claim_id: c for c in list_claims(limit=1_000_000)}
            for cid, c in self._claims.items():
                name = legacy_name(c.claim_value)
                if name and name not in self._claims:
                    self._names.setdefault(name, cid)
        return self._claims

    def _resolve(self, entry: str) -> str | None:
        claims = self._index()
        if entry in claims:
            return entry
        return self._names.get(entry)

    def _citation(self, key: str):
        if self._citations is None:
            from .._citation import list_citations

            try:
                self._citations = {
                    c.cite_key: c for c in list_citations(limit=1_000_000)
                }
            except Exception:  # noqa: BLE001 - no citation ledger: nothing cited
                self._citations = {}
        return self._citations.get(key)

    def _gate(self):
        if self._manifest is False:
            from .._sources import load_sources_manifest

            manifest = load_sources_manifest()
            self._manifest = (
                manifest if manifest is not None and manifest.active else None
            )
        return self._manifest

    # -- verdicts --------------------------------------------------------
    def outcome(self, claim_id: str, claim: Claim | None = None) -> ClaimOutcome:
        """The memoised verdict of one claim (its supports verified first).

        ``claim`` is its record when the caller already holds it; otherwise it
        is looked up (the claim index is read only once a support needs it).
        """
        if claim_id in self._memo:
            return self._memo[claim_id]
        from ._classify import _classify_claim
        from ._verify import verify_claim

        if claim is None and self._claims is not None:
            claim = self._claims.get(claim_id)
        result = verify_claim(
            claim_id,
            hash_cache=self.hash_cache,
            chain_cache=self.chain_cache,
            env_cache=self.env_cache,
            records=self.records,
            _pass=self,
        )
        if claim is None:  # not an active claim (resolved by location, ...)
            from ._model import _resolve_claim

            claim = _resolve_claim(claim_id, self.db)
        code = _classify_claim(result, strict=self.strict)
        o = ClaimOutcome(claim=claim, result=result, code=code)
        self._apply_gates(o)
        failing = [f for f in result.get("supports") or [] if f["outcome"] != "OK"]
        if failing:
            o.path, o.cause = failing[0]["path"], failing[0]["cause"]
        else:
            o.cause = f"{claim_id} ({name_of(o.code)})"
        self._memo[claim_id] = o
        return o

    def _apply_gates(self, o: ClaimOutcome) -> None:
        """The checks after the classification: what it left out, then the
        child-process, unrecorded-read, environment, exception and
        registered-source gates and the required supports (claim-set mode).

        A tolerated finding ends nothing: only one that fails the claim makes
        the weaker checks after it needless. A claim whose value nothing
        checked is thus still asked for its registered source.
        """
        result = o.result
        # The classification names ONE outcome; where that one is tolerated,
        # the others it found still count.
        others = [_classify_own(result, strict=self.strict)]
        others += [
            CODE_BY_KEY[f["outcome"].lower()]
            for f in result.get("supports") or []
            if f["outcome"] != "OK"
        ]
        if result.get("value_unchecked"):
            others.append(VALUE_UNCHECKED)
        for code in others:
            self._found(o, code)
        for key, code in _REPORTED:
            if self._fails(o.code):
                break
            if result.get(key):
                if code == EXCEPTION and (o.code == OK or self._fails(code)):
                    o.status = "exception"
                self._found(o, code)
        if not self._fails(o.code):
            self._source_gate(o)
        if o.claim.claim_type in self.require_support and not o.claim.supports:
            if self._fails(o.code):
                o.code = worst_code([o.code, UNSUPPORTED])
            else:
                self._found(o, UNSUPPORTED)
            result.setdefault("details", []).append(
                f"Unsupported: a {o.claim.claim_type} claim must rest on supports"
            )

    def _found(self, o: ClaimOutcome, code: int) -> None:
        """Count one more finding: a failing one replaces a tolerated outcome,
        a tolerated one is added to the warnings."""
        if code in (OK, o.code) or self._fails(o.code):
            return
        if self._fails(code):
            o.warnings.extend([] if o.code == OK else [o.code])
            o.code = code
        elif code not in o.warnings:
            o.warnings.append(code)

    def _source_gate(self, o: ClaimOutcome) -> None:
        """The registered-source gate: UNSOURCED unless the claim is grounded."""
        manifest = self._gate()
        if manifest is None:
            return
        from .._sources import is_grounded
        from .._sources._gate import unsourced_message

        if is_grounded(o.claim, manifest, self.db):
            return
        if o.code == OK or self._fails(UNSOURCED):
            o.status = "unsourced"
        if o.code == OK:
            o.code = UNSOURCED
        else:
            self._found(o, UNSOURCED)
        o.result.setdefault("details", []).append(
            unsourced_message(o.claim, manifest, self.db)
        )

    def _fails(self, code: int) -> bool:
        return (
            code != OK and self.severities.get(code, Severity.ERROR) == Severity.ERROR
        )

    def support_findings(self, claim: Claim) -> list[dict]:
        """One finding per support entry of ``claim``."""
        self._stack.append(claim.claim_id)
        try:
            return [self._one(claim, entry) for entry in claim.supports]
        finally:
            self._stack.pop()

    def numbers_below(self, claim: Claim) -> list[tuple[float, ...]]:
        """The numbers registered by the claims ``claim`` rests on directly.

        Each once, in its readings: a written 3.2% is ``(3.2, 0.032)``.
        """
        from ._numbers import numeric_leaves
        from ._text import stated_numbers

        out: dict[tuple[float, ...], None] = {}
        for entry in claim.supports:
            up = self._index().get(self._resolve(entry) or "")
            if up is None or up.claim_type == "text":
                continue  # a file or a citation registers no number
            leaves = [(number,) for _, number in numeric_leaves(up.value)]
            written = [
                tuple(value for value, _ in t.candidates())
                for t in stated_numbers(up.checked_value)
                if not t.bound and not t.uncertainty
            ]
            out.update(dict.fromkeys(leaves or written))
        return list(out)

    def _one(self, claim: Claim, entry: str) -> dict:
        if entry.startswith(FILE_PREFIX):
            return self._file(claim, entry)
        if entry.startswith(CITE_PREFIX):
            return self._cite(entry)
        target = self._resolve(entry)
        if target is None:
            return _finding(
                entry,
                "claim",
                name_of(SUPPORT_MISSING),
                f"Support missing: {entry!r} is not a registered claim",
                cause=f"{entry} (not registered)",
            )
        if target in self._stack:
            cycle = [*self._stack[self._stack.index(target) :], target]
            self._cycle.update(cycle)
            return _finding(
                entry,
                "claim",
                name_of(CLAIM_CYCLE),
                f"Claim cycle: {' -> '.join(cycle)}",
                path=cycle,
                cause=f"cycle {' -> '.join(cycle)}",
            )
        up = self.outcome(target)
        if up.claim is not None and up.claim.claim_type == "text":
            return _finding(
                entry,
                "claim",
                name_of(SUPPORT_FAILED),
                f"Support failed: {target} is a text claim, not evidence",
                path=[target],
                upstream=name_of(up.code),
                cause=f"{target} (text claim, not evidence)",
            )
        if not self._fails(up.code):
            return _finding(
                entry,
                "claim",
                "OK",
                f"Support {target} verified",
                path=[target],
                upstream=name_of(up.code),
            )
        path = [target, *up.path]
        on_cycle = claim.claim_id in self._cycle and target in self._cycle
        outcome = CLAIM_CYCLE if on_cycle else SUPPORT_FAILED
        return _finding(
            entry,
            "claim",
            name_of(outcome),
            f"Support failed: {up.cause} via {' -> '.join([claim.claim_id, *path])}",
            path=path,
            upstream=name_of(up.code),
            cause=up.cause,
        )

    def _cite(self, entry: str) -> dict:
        key = entry[len(CITE_PREFIX) :]
        citation = self._citation(key)
        if citation is None:
            return _finding(
                entry,
                "citation",
                name_of(SUPPORT_MISSING),
                f"Support missing: no citation claim for {key!r}",
                cause=f"{entry} (not registered)",
            )
        from .._citation._claims import citation_state

        state = citation_state(citation)
        finding = self._cite_finding(entry, key, state)
        finding["group"] = state["group"]
        return finding

    @staticmethod
    def _cite_finding(entry: str, key: str, state: dict) -> dict:
        if state["group"] == "failed":
            return _finding(
                entry,
                "citation",
                name_of(SUPPORT_FAILED),
                f"Support failed: citation {key} ({state['outcome']}) {state['reason']}".rstrip(),
                path=[entry],
                upstream=state["outcome"],
                cause=f"{entry} ({state['outcome']})",
            )
        return _finding(
            entry,
            "citation",
            "OK",
            f"Support citation {key}: {state['group']}",
            path=[entry],
            upstream=state["outcome"],
        )

    def _file(self, claim: Claim, entry: str) -> dict:
        from .._db._paths import _find_project_root
        from .._hash import hash_file, hashes_match

        path = resolve_file(entry, _find_project_root())
        pinned = (claim.support_files or {}).get(entry)
        if not Path(path).is_file():
            problem = "is missing"
        elif pinned is None:
            problem = "has no hash pinned at registration"
        elif not hashes_match(pinned, hash_file(path, hash_cache=self.hash_cache)):
            problem = "changed since registration"
        else:
            return _finding(
                entry, "file", "OK", f"Support {entry} unchanged", path=[entry]
            )
        return _finding(
            entry,
            "file",
            name_of(SUPPORT_FAILED),
            f"Support failed: {entry} {problem}",
            path=[entry],
            cause=f"{entry} ({problem})",
        )


#: Statuses the support pass may replace. Others (mismatch, missing, exception,
#: frozen, ...) come from the claim's own check or an explicit declaration.
_SUPPORT_SET = ("registered", "verified", "suspect")


def apply_support_status(
    claim: Claim, result: dict, write_status: Callable[[str], None]
) -> None:
    """Fold the support findings into the claim's status and details.

    A failing support demotes the claim to ``suspect``. A claim with no
    source of its own (no source file, no source references) has nothing but
    its supports to rest on, so its status is recomputed from them on every
    pass: all verify -> ``verified``, any fails (or the claim states a number
    of its own, ``value_unchecked``) -> ``suspect``. A ``suspect``
    left by an earlier pass (e.g. a support not yet registered) therefore
    recovers once the supports do; it is never sticky.
    """
    findings = result.get("supports") or []
    failing = [f for f in findings if f["outcome"] != "OK"]
    details = result.setdefault("details", [])
    status = result["claim"].get("status")
    source_free = not claim.source_file and not claim.source_references
    new = None
    if failing:
        details.extend(f["detail"] for f in failing)
        if status in ("verified", "registered"):
            new = "suspect"
    else:
        details.append(f"All {len(findings)} support(s) verify")
        wanted = "suspect" if result.get("value_unchecked") else "verified"
        if source_free and status in _SUPPORT_SET and status != wanted:
            new = wanted
    if new:
        write_status(new)
        result["claim"]["status"] = new


# EOF
