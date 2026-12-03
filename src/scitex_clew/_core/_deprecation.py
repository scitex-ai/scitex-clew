#!/usr/bin/env python3
"""Deprecated names kept as working aliases after a rename.

scitex-clew 0.40.0 renamed the ``slice`` operation to ``prune``
(``clew.slice`` -> ``clew.prune``, ``clew slice`` -> ``clew prune``,
``ProvenanceSlice`` -> ``PrunedGraph``, ``LEVEL_PATH_PRUNED`` ->
``LEVEL_ON_PATH``, ...). Every old name still works and emits a
:class:`DeprecationWarning` naming its replacement; none is removed before
1.0.0.
"""

from __future__ import annotations

import warnings

#: The release that introduced the rename (named in every warning).
RENAMED_IN = "0.40.0"

__all__ = ["RENAMED_IN", "warn_renamed"]


def warn_renamed(old: str, new: str, *, stacklevel: int = 3) -> None:
    """Emit the DeprecationWarning for a renamed public name.

    ``stacklevel=3`` points at the caller of the deprecated alias (alias
    wrapper -> this helper -> warnings).
    """
    warnings.warn(
        f"{old} is deprecated since scitex-clew {RENAMED_IN}; use {new}.",
        DeprecationWarning,
        stacklevel=stacklevel,
    )


# EOF
