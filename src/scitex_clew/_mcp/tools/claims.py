#!/usr/bin/env python3
# Timestamp: "2026-05-05 (ywatanabe)"
"""MCP wrappers for the claim API (F1).

Each tool is a one-for-one mirror of the Python signature in
``scitex_clew._claim``. Output is always indented JSON, matching the style
of ``verification.py``.
"""

from __future__ import annotations

import json
from typing import Optional

try:
    from fastmcp import FastMCP
except ImportError as exc:
    if exc.name != "fastmcp":
        raise
    raise ImportError(
        "fastmcp is required for MCP support; install with: pip install 'scitex-clew[all]'"
    ) from exc


def _json(data) -> str:
    return json.dumps(data, indent=2, default=str)


def register_tools(mcp: FastMCP) -> None:
    """Register clew_add_claim / list_claims / verify_claim.

    Tool names mirror the Python-API names exactly (per §6 MCP-parity
    rule): `scitex_clew.add_claim` → `clew_add_claim`, etc. The earlier
    `clew_claim_<verb>` naming created spurious §6 misses.
    """

    @mcp.tool()
    async def clew_add_claim(
        file_path: str,
        claim_type: str,
        line_number: Optional[int] = None,
        claim_value: Optional[str] = None,
        source_file: Optional[str] = None,
        source_session: Optional[str] = None,
        claim_id: Optional[str] = None,
        source_references: list[dict] | None = None,
        supports: list[str] | None = None,
    ) -> str:
        """Register a manuscript claim linking an assertion to its source file/session.

        Mirrors ``scitex_clew.add_claim`` exactly.

        Parameters
        ----------
        file_path : str
            Path to the manuscript file (e.g., paper.tex).
        claim_type : str
            One of: statistic, figure, table, text, value.
        line_number : int, optional
            Line number in the manuscript.
        claim_value : str, optional
            The asserted value (e.g., 'p = 0.003').
        source_file : str, optional
            Path to the source file that produced the claim.
        source_session : str, optional
            Session ID that produced the source.
        claim_id : str, optional
            Explicit, stable claim id used verbatim (e.g. a figure save-path).
            When omitted, the id is derived from file/line/type/value so
            distinct values no longer collapse.
        source_references : list of dict, optional
            Hash-pinned project artifacts with spatial or temporal selectors.
        supports : list of str, optional
            What the claim rests on: value/statistic/figure/table claim ids,
            'cite:<key>' citation claims or 'file:<path>' code/config files.
            A sentence with supports and no source verifies through them.
        """
        from scitex_clew import add_claim

        try:
            c = add_claim(
                file_path=file_path,
                claim_type=claim_type,
                line_number=line_number,
                claim_value=claim_value,
                source_file=source_file,
                source_session=source_session,
                claim_id=claim_id,
                source_references=source_references,
                supports=supports,
            )
        except ValueError as exc:
            return _json({"error": str(exc), "claim": None})
        return _json(c.to_dict())

    @mcp.tool()
    async def clew_list_claims(
        file_path: Optional[str] = None,
        claim_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> str:
        """List registered claims with optional filters.

        Mirrors ``scitex_clew.list_claims``.
        """
        from scitex_clew import list_claims

        claims = list_claims(
            file_path=file_path,
            claim_type=claim_type,
            status=status,
            limit=limit,
        )
        return _json({"count": len(claims), "claims": [c.to_dict() for c in claims]})

    @mcp.tool()
    async def clew_verify_claim(
        claim_id_or_location: str,
    ) -> str:
        """Verify a registered claim by id or 'file.tex:L42'.

        Mirrors ``scitex_clew.verify_claim``, plus the verdict ``clew verify``
        gives this claim: ``outcome`` (its name) and ``passes``. Judge by
        these; ``details`` says what to do about a claim that does not pass.
        """
        from scitex_clew import verify_claim
        from scitex_clew._claim._support_pass import single_verdict

        result = verify_claim(claim_id_or_location)
        if result.get("status") != "not_found":
            result["passes"], result["outcome"] = single_verdict(result)
        return _json(result)

    @mcp.tool()
    async def clew_origin(asked: str, document: Optional[str] = None) -> str:
        """Say where a number in the text comes from: file, script and state.

        ``asked`` is the number as written ("31.9") or a claim id. When
        ``known`` is false, no registered claim holds it: answer "not known"
        and offer no explanation of your own. Mirrors ``scitex_clew.origin``.
        """
        from scitex_clew import origin

        return _json(origin(asked, document=document))

    @mcp.tool()
    async def clew_register_intermediate(
        name: str,
        value: str,
        supports: Optional[str] = None,
        session_id: Optional[str] = None,
        claim_type: str = "value",
    ) -> str:
        """Record a computed intermediate value (a scalar/array/result produced mid-pipeline) as a claim in the provenance DAG, with explicit upstream dependencies — so a future inspector can trace and re-verify how that number was derived. Use whenever an agent or script computes a non-trivial intermediate the user may later cite ("there were 42 significant pathways", "the median latency was 13ms") and asks to "record this value", "log this intermediate", "register this result with its inputs", or "make this number reproducible". Mirrors ``scitex_clew.register_intermediate``.

        Parameters
        ----------
        name : str
            Descriptive identifier (e.g. 'n_sig_pathways'). Avoid generic names
            like 'result_3' — this id is the only handle on the value later.
        value : str
            The computed value (stored as its repr for the hash chain).
        supports : str, optional
            Comma-separated entries this value rests on: claim ids (another
            intermediate's name), cite:<key> or file:<path>.
        session_id : str, optional
            Session this value belongs to. Defaults to $SCITEX_SESSION_ID.
        claim_type : str, optional
            One of: statistic, figure, table, text, value (default: value).
        """
        from scitex_clew import register_intermediate

        supports_list = (
            [s.strip() for s in supports.split(",") if s.strip()] if supports else None
        )
        try:
            c = register_intermediate(
                name=name,
                value=value,
                supports=supports_list,
                session_id=session_id,
                claim_type=claim_type,
            )
        except ValueError as exc:
            return _json({"error": str(exc), "claim": None})
        return _json(c.to_dict())

    @mcp.tool()
    async def clew_remove_claim(
        claim_id_or_location: str,
    ) -> str:
        """Hard-delete a claim from the database by claim_id, location string,
        or file path. After deletion, claims.json is re-exported. Returns
        ``{"removed": true}`` if a row was deleted, ``{"removed": false}``
        otherwise.

        Mirrors ``scitex_clew.remove_claim``.

        Parameters
        ----------
        claim_id_or_location : str
            A claim_id (e.g., 'claim_abc123'), a location string
            ('paper.tex:L42'), or a bare file path (first matching row).
        """
        from scitex_clew import remove_claim

        found = remove_claim(claim_id_or_location)
        return _json({"removed": found, "claim_id_or_location": claim_id_or_location})

    @mcp.tool()
    async def clew_supersede_claim(
        claim_id_or_location: str,
    ) -> str:
        """Soft-retire a claim by setting its status to 'superseded'. The row
        is kept in the database (audit trail) but excluded from
        ``verify_all_claims`` and the default claims list/export.

        Use this to retire stale/dead claims so ``clew verify`` can reach
        exit 0 without deleting the historical record.

        Mirrors ``scitex_clew.supersede_claim``.

        Parameters
        ----------
        claim_id_or_location : str
            A claim_id, location string ('paper.tex:L42'), or bare file path.
        """
        from scitex_clew import supersede_claim

        found = supersede_claim(claim_id_or_location)
        return _json({"superseded": found, "claim_id_or_location": claim_id_or_location})

    @mcp.tool()
    async def clew_sync_claims(
        registrar: str,
        document: str,
        claims: list[dict],
        dry_run: bool = False,
        project_root: Optional[str] = None,
    ) -> str:
        """Make ``claims`` the current claim set of one registrar and document.

        Registers or updates each claim (add_claim's keys: file_path,
        claim_type, claim_id, line_number, claim_value, source_file, value,
        source_keys, tolerance, metadata, source_references, supports), then
        withdraws the claims this
        registrar registered for this document that are not in the list.
        Other registrars' and documents' claims are never changed. Returns the
        added / updated / unchanged / withdrawn claim ids and conflicts.

        Mirrors ``scitex_clew.sync_claims``.
        """
        from scitex_clew import sync_claims

        try:
            report = sync_claims(
                registrar, document, claims, dry_run=dry_run, project_root=project_root
            )
        except ValueError as exc:
            return _json({"error": str(exc)})
        return _json(report.to_dict())

    @mcp.tool()
    async def clew_is_claim_grounded(
        claim_location: str,
        workdir: str = ".",
    ) -> str:
        """Per-claim grounding verdict — richer than a bare pass/fail bit.

        Mirrors ``scitex_clew.is_claim_grounded`` exactly. Reports WHY a
        claim is (or isn't) grounded — distinguishing "no manifest yet"
        (amber, fine) from "a manifest exists and this claim fails it" (red,
        a real problem) — plus the matched registered source (if any) and an
        actionable ``fix_hint``. The primitive a live inline editor (e.g.
        scitex-writer's SSOT paper editor) polls per claim.

        Parameters
        ----------
        claim_location : str
            A claim_id or a ``file.tex:L42``-style location.
        workdir : str, optional
            Directory the clew DB + sources manifest are resolved under
            (default ``"."``).
        """
        from scitex_clew import is_claim_grounded

        return _json(is_claim_grounded(claim_location, workdir=workdir))

    @mcp.tool()
    async def clew_export_manuscript_claims(
        path: Optional[str] = None,
        read_only: bool = True,
    ) -> str:
        """Emit the UNIFIED render feed (value + citation + figure) to claims.json.

        Reads both clew ledgers (claims + citations) and writes ONE ``claims``
        list in scitex-writer's frozen render schema. This is the compile-time
        exporter the writer "Clew Render" pre-flight calls.

        Mirrors ``scitex_clew.export_manuscript_claims``.

        Parameters
        ----------
        path : str, optional
            Output path (default: canonical .scitex/clew/runtime/claims.json).
        read_only : bool, optional
            chmod 0o444 the file after writing (default True).
        """
        from scitex_clew import export_manuscript_claims

        out = export_manuscript_claims(path=path, read_only=read_only)
        return _json({"path": str(out)})

    @mcp.tool()
    async def clew_export_manuscript_hints(
        path: Optional[str] = None,
        read_only: bool = True,
    ) -> str:
        """Emit clew's prose-level manuscript hints to hints.json.

        Reads clew's claim ledger + ingested citation ledger and writes ONE
        ``hints`` list in scitex-writer's ``manuscript-hints/1`` schema — the
        author-facing "what needs fixing" feed (citation problems, ungrounded
        claims, source-gate failures). This is a DIFFERENT, separate concern
        from ``clew_export_manuscript_claims`` (the per-claim render/
        verification feed) — do not confuse the two.

        Mirrors ``scitex_clew.export_manuscript_hints``.

        Parameters
        ----------
        path : str, optional
            Output path (default: canonical .scitex/writer/hints.json).
        read_only : bool, optional
            chmod 0o444 the file after writing (default True).
        """
        from scitex_clew import export_manuscript_hints

        out = export_manuscript_hints(path=path, read_only=read_only)
        return _json({"path": str(out)})

    @mcp.tool()
    async def clew_export_live_paper_bundle(
        out_dir: str,
        manuscript: str,
        project_root: Optional[str] = None,
        claims: bool = True,
        supplementary: Optional[str] = None,
        no_supplementary: bool = False,
        repository_url: Optional[str] = None,
    ) -> str:
        """Write a Live Paper bundle for a compiled manuscript.

        The directory scitex-live-paper renders: the manuscript copy,
        ``claims.json``, ``evidence-report.json`` and ``figz/`` for figure
        claims, swapped in whole. ``claims=False`` writes the manuscript with
        no claims and touches no store.

        Mirrors ``scitex_clew.export_live_paper_bundle``.

        Parameters
        ----------
        out_dir : str
            Bundle directory to write (replaced as a whole).
        manuscript : str
            The compiled manuscript (.pdf, or .tex).
        project_root : str, optional
            The clew project whose claims the bundle carries.
        claims : bool, optional
            False writes a claim-less bundle (default True).
        supplementary : str, optional
            The compiled supplementary PDF (default: a scitex-writer
            project's ``02_supplementary/supplementary.pdf``, when it exists).
        no_supplementary : bool, optional
            True bundles no supplementary PDF.
        repository_url : str, optional
            Web address of the project's repository, for the commit/history
            links in ``source-version.json`` (default: the origin remote).
        """
        from scitex_clew import export_live_paper_bundle

        return _json(
            export_live_paper_bundle(
                out_dir,
                manuscript=manuscript,
                project_root=project_root,
                claims=claims,
                supplementary=False if no_supplementary else supplementary,
                repository_url=repository_url,
            )
        )


# EOF
