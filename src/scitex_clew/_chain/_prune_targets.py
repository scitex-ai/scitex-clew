#!/usr/bin/env python3
"""What a prune starts from: files, claims, and claims that rest on claims.

A value or a figure claim names its source file. A sentence names none: it
rests on other claims (``supports``), so its graph is the graph of what those
claims rest on. This module turns any mix of targets, up to every claim of a
paper, into the source files the pruning walks back from.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from .._claim._supports import CITE_PREFIX, FILE_PREFIX, resolve_file
from ._prune import _LOCATION, _lookup_claim, current_hash_or_none

__all__ = ["all_claim_targets", "expand_prune_targets"]

#: ``(resolved path, content hash)``
Seed = tuple[str, "str | None"]


def expand_prune_targets(targets: Iterable[str | Path]) -> list[Seed]:
    """The source files ``targets`` rest on, each once, in first-seen order.

    A claim without a source file is followed to the claims and files it rests
    on. A cited reference is not a file of the project and adds nothing.
    Raises ``ValueError`` for a claim that rests on nothing that can be traced.
    """
    out: dict[Seed, None] = {}
    for target in targets:
        out.update(dict.fromkeys(_expand(str(target))))
    return list(out)


def all_claim_targets() -> tuple[list[str], list[str]]:
    """``(claims that can be pruned to, claims that cannot)`` of this project.

    Superseded claims are left out. A claim that rests on nothing traceable is
    returned in the second list, so a caller can say so.
    """
    from .._claim import list_claims

    usable: list[str] = []
    untraceable: list[str] = []
    for claim in list_claims(limit=10**9):
        try:
            _expand(claim.claim_id)
        except ValueError:
            untraceable.append(claim.claim_id)
        else:
            usable.append(claim.claim_id)
    return usable, untraceable


def _expand(text: str) -> list[Seed]:
    if not Path(text).exists() or _LOCATION.match(text):
        claim = _lookup_claim(text)
        if claim is not None:
            seeds = _claim_seeds(claim, set())
            if not seeds:
                raise ValueError(
                    f"claim {claim.claim_id} has no source_file to prune, and rests "
                    "on no claim or file that has one"
                )
            return seeds
    resolved = str(Path(text).resolve())
    return [(resolved, current_hash_or_none(resolved))]


def _claim_seeds(claim, seen: set[str]) -> list[Seed]:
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
        support = _lookup_claim(entry)
        if support is None:
            raise ValueError(
                f"claim {claim.claim_id} rests on {entry}, which is not registered"
            )
        seeds.extend(_claim_seeds(support, seen))
    return seeds


# EOF
