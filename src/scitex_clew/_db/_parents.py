#!/usr/bin/env python3
# Timestamp: "2026-03-04 (ywatanabe)"
# File: src/scitex_clew/_db/_parents.py
"""Backward-compat shim: parent/child operations live in _db_chain."""

from ._chain import ChainMixin as ParentsMixin

__all__ = ["ParentsMixin"]

# EOF
