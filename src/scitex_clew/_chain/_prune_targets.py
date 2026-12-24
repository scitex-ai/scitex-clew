#!/usr/bin/env python3
"""What a prune starts from: files, claims, and claims that rest on claims.

A value or a figure claim names its source file. A sentence names none: it
rests on other claims (``supports``), so its graph is the graph of what those
claims rest on. This module turns any mix of targets, up to every claim of a
paper, into the source files the pruning walks back from.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING

from .._claim._supports import CITE_PREFIX, FILE_PREFIX, resolve_file
from ._prune import _LOCATION, _lookup_claim, current_hash_or_none

if TYPE_CHECKING:
    from .._claim._model import Claim

__all__ = ["all_claim_targets", "expand_prune_targets"]

#: ``(resolved path, content hash)``
Seed = tuple[str, "str | None"]


def expand_prune_targets(targets: Iterable[str | Path]) -> list[Seed]:
    """The source files ``targets`` rest on, each once, in first-seen order.

    A claim without a source file is followed to the claims and files it rests
    on. A cited reference is not a file of the project and adds nothing.
    Raises ``ValueError`` for a claim that rests on nothing that can be traced.
    """
    targets = [str(target) for target in targets]
    lookup = _claim_lookup(preload=len(targets) > 1)
    out: dict[Seed, None] = {}
    for target in targets:
        out.update(dict.fromkeys(_expand(target, lookup)))
    return list(out)


def all_claim_targets() -> tuple[list[str], list[str]]:
    """``(claims that can be pruned to, claims that cannot)`` of this project."""
    return select_claim_targets(["*"])


def select_claim_targets(
    targets: Iterable[str | Path], exclude: Iterable[str] = ()
) -> tuple[list[str], list[str]]:
    """``(targets to prune to, matched claims that cannot be traced)``.

    A target with ``*``, ``?`` or ``[...]`` that is not a file selects the
    current claims whose id matches; ``*`` is every claim. ``exclude`` takes
    ids and patterns, and removes claims from the selection. Its files stay in
    the graph when another selected claim needs them.

    A target or an exclusion that matches nothing raises ``ValueError``: a
    typing error must not change the graph without a word.
    """
    from .._claim import list_claims

    current = [claim.claim_id for claim in list_claims(limit=10**9)]
    lookup = _claim_lookup(preload=True)
    selected: dict[str, None] = {}
    untraceable: dict[str, None] = {}
    for target in map(str, targets):
        if not _is_pattern(target):
            selected[target] = None
            continue
        for claim_id in _matching(target, current):
            try:
                _expand(claim_id, lookup)
            except ValueError:
                untraceable[claim_id] = None
            else:
                selected[claim_id] = None
    for pattern in exclude:
        chosen = [*selected, *untraceable]
        for claim_id in _matching(pattern, chosen, "selected claim"):
            selected.pop(claim_id, None)
            untraceable.pop(claim_id, None)
    return list(selected), list(untraceable)


def _is_pattern(text: str) -> bool:
    return any(c in text for c in "*?[") and not Path(text).exists()


def _matching(pattern: str, claim_ids: list[str], what: str = "claim") -> list[str]:
    found = [c for c in claim_ids if fnmatchcase(c, pattern)]
    if not found:
        raise ValueError(f"no {what} matches {pattern!r}")
    return found


def _claim_lookup(preload: bool) -> Callable[[str], Claim | None]:
    """Find a claim by id or location, each claim read from the store once.

    Opening the claim store checks its schema, so a lookup per claim costs
    minutes on a paper with hundreds of them. ``preload`` reads all at once.
    """
    from .._claim import list_claims

    known: dict[str, Claim | None] = {}
    if preload:
        rows = list_claims(limit=10**9, include_superseded=True)
        known = {claim.claim_id: claim for claim in rows}

    def lookup(text: str) -> Claim | None:
        if text not in known:
            known[text] = _lookup_claim(text)
        return known[text]

    return lookup


def _expand(text: str, lookup) -> list[Seed]:
    if not Path(text).exists() or _LOCATION.match(text):
        claim = lookup(text)
        if claim is not None:
            seeds = _claim_seeds(claim, set(), lookup)
            if not seeds:
                raise ValueError(
                    f"claim {claim.claim_id} has no source_file to prune, and rests "
                    "on no claim or file that has one"
                )
            return seeds
    resolved = str(Path(text).resolve())
    return [(resolved, current_hash_or_none(resolved))]


def _claim_seeds(claim, seen: set[str], lookup) -> list[Seed]:
    if claim.claim_id in seen:
        return []
    seen.add(claim.claim_id)
    if claim.source_file:
        return [(str(Path(claim.source_file).resolve()), claim.source_hash)]
    seeds: list[Seed] = []
    for entry in claim.supports or []:
        if entry.startswith(CITE_PREFIX):
            continue
        if entry.startswith(FILE_PREFIX):
            from .._db._paths import _find_project_root

            path = resolve_file(entry, _find_project_root()).resolve()
            seeds.append((str(path), (claim.support_files or {}).get(entry)))
            continue
        support = lookup(entry)
        if support is None:
            raise ValueError(
                f"claim {claim.claim_id} rests on {entry}, which is not registered"
            )
        seeds.extend(_claim_seeds(support, seen, lookup))
    return seeds


# EOF
