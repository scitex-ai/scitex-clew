#!/usr/bin/env python3
"""Deprecated: renamed :mod:`scitex_clew._chain._prune` in 0.40.0.

Importing this module emits a :class:`DeprecationWarning`. The old names map
to the new ones:

==========================  ===========================
old (``_chain._slice``)     new (``_chain._prune``)
==========================  ===========================
``build_slice``             ``build_pruned_graph``
``ProvenanceSlice``         ``PrunedGraph``
``SliceEdge``               ``PrunedEdge``
``resolve_slice_target``    ``resolve_prune_target``
``LEVEL_PATH_PRUNED``       ``LEVEL_ON_PATH``
==========================  ===========================

``compare_levels``, ``LEVELS``, ``LEVEL_RUN_CLOSURE`` and ``LEVEL_DECLARED``
keep their names. Kept until 1.0.0; no hard break.
"""

from __future__ import annotations

from .._core._deprecation import warn_renamed
from ._prune import (
    LEVEL_DECLARED,
    LEVEL_ON_PATH,
    LEVEL_RUN_CLOSURE,
    LEVELS,
    PrunedEdge,
    PrunedGraph,
    build_pruned_graph,
    compare_levels,
    resolve_prune_target,
)

warn_renamed("scitex_clew._chain._slice", "scitex_clew._chain._prune", stacklevel=2)

build_slice = build_pruned_graph
ProvenanceSlice = PrunedGraph
SliceEdge = PrunedEdge
resolve_slice_target = resolve_prune_target
LEVEL_PATH_PRUNED = LEVEL_ON_PATH

__all__ = [
    "LEVELS",
    "LEVEL_DECLARED",
    "LEVEL_PATH_PRUNED",
    "LEVEL_RUN_CLOSURE",
    "ProvenanceSlice",
    "SliceEdge",
    "build_slice",
    "compare_levels",
    "resolve_slice_target",
]

# EOF
