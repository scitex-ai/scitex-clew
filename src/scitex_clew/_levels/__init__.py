#!/usr/bin/env python3
"""Verification levels (1 link .. 4 rebuild) and honest verdicts.

See :mod:`._vocabulary` for the level ladder, the verdict names
(``verified`` / ``unverifiable`` / ``contradicted``) and their labels, and
:mod:`._verify` for :func:`verify_levels`.
"""

from __future__ import annotations

from ._verify import claim_level_history, verdict_of, verify_levels
from ._vocabulary import (
    CONTRADICTED,
    LEVELS,
    OUTCOME_VERDICTS,
    UNVERIFIABLE,
    VERDICTS,
    VERIFIED,
    label,
)

__all__ = [
    "CONTRADICTED",
    "LEVELS",
    "OUTCOME_VERDICTS",
    "UNVERIFIABLE",
    "VERDICTS",
    "VERIFIED",
    "claim_level_history",
    "label",
    "verdict_of",
    "verify_levels",
]


# EOF
