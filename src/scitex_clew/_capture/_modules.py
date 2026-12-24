#!/usr/bin/env python3
"""Look at ``sys.modules`` without loading anything.

A module imported through :class:`importlib.util.LazyLoader` is loaded by the first
access to ANY of its attributes, ``__dict__`` included, and so also by ``vars()``.
A scan that did this would run code that the script never asked for: it costs
seconds, and recording a run must not change the run.
"""

from __future__ import annotations

import importlib.util

#: The type of a lazily imported module until it is loaded.
_LAZY = getattr(importlib.util, "_LazyModule", None)

__all__ = ["attributes", "is_unloaded"]


def attributes(module) -> dict:
    """The module's own attributes as they are now; empty when it has none."""
    try:
        return object.__getattribute__(module, "__dict__")
    except (AttributeError, TypeError):
        return {}


def is_unloaded(module) -> bool:
    """Imported lazily and not used yet: none of its code has run."""
    return _LAZY is not None and type(module) is _LAZY


# EOF
