"""The real evidence project (module scope, own schema) for the level tests.

Reuses the evidence-provider fixtures: one project built per module from
real ``@session`` runs and real claims (see ``_evidence_provider/_clew_project``).
"""

from __future__ import annotations

from tests.scitex_clew._evidence_provider.conftest import (  # noqa: F401
    clew_project,
    isolated_store,
    journal_dir,
)
