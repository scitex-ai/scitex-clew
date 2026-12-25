#!/usr/bin/env python3
"""What a claim's lineage shows beyond hashes: reported, next to the verdict."""

from __future__ import annotations


def add_chain_findings(result: dict, chain, db) -> None:
    """Add to ``result`` (and its ``details``) what ``chain`` shows.

    ``order_not_certain``, ``child_processes``, ``unrecorded_reads`` and
    ``exceptions``, each only when there is something to say.
    """
    if chain.order_notes:
        result["order_not_certain"] = chain.order_notes
        result["details"].extend(chain.order_notes)
    from .._chain._child_processes import child_process_findings

    children = child_process_findings(chain.runs, db)
    if children:
        result["child_processes"] = children
        result["details"].extend(f"child process: {c['message']}" for c in children)
    from .._chain._unrecorded_reads import unrecorded_read_findings

    unrecorded = unrecorded_read_findings(chain.runs, db)
    if unrecorded:
        result["unrecorded_reads"] = unrecorded
        result["details"].extend(f"unrecorded read: {u['message']}" for u in unrecorded)
    from .._chain._types import exception_nodes

    exceptions = exception_nodes(chain.runs)
    if exceptions:
        # A hand-declared step on the lineage: reported, and the claim
        # reads "exception" (never "verified") when the rest holds.
        result["exceptions"] = exceptions
        for e in exceptions:
            result["details"].append(
                f"Lineage passes through hand-declared step "
                f"{e['session_id']} (not re-run): {e['reason']}"
            )


# EOF
