#!/usr/bin/env python3
"""MCP wrappers for offline runs (``scitex_clew._offline``).

One-for-one mirrors of ``scitex_clew.read_offline_manifest``,
``scitex_clew.ingest_offline_run`` and ``scitex_clew.write_offline_manifest``
(and of ``clew offline-run validate`` / ``ingest`` / ``write``). Output is
indented JSON; a malformed manifest returns ``{"error": ...}``.
"""

from __future__ import annotations

import json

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
    """Register clew_read_offline_manifest / clew_ingest_offline_run / clew_write_offline_manifest."""

    @mcp.tool()
    async def clew_read_offline_manifest(manifest: str) -> str:
        """Parse and check an offline-run manifest (manifest.yaml + files.csv); no store.

        Mirrors ``scitex_clew.read_offline_manifest``. Returns the node id the
        run would get, the step, the exception reason, per-role counts and
        warnings; or ``{"error": ...}`` when a required field is missing, a
        sha256 is malformed, or a stated ``n_*`` count disagrees with the list.

        Parameters
        ----------
        manifest : str
            ``manifest.yaml`` or its directory.
        """
        from scitex_clew._offline import OfflineManifestError, read_offline_manifest

        try:
            run = read_offline_manifest(manifest)
        except OfflineManifestError as exc:
            return _json({"error": str(exc)})
        return _json(
            {
                "session_id": run.session_id,
                "step": run.step,
                "exception_reason": run.exception_reason(),
                "counts": run.counts(),
                "warnings": run.warnings,
            }
        )

    @mcp.tool()
    async def clew_ingest_offline_run(
        manifest: str,
        project_root: str | None = None,
        dry_run: bool = False,
    ) -> str:
        """Record an offline run in the store as an ``exception`` run node.

        Mirrors ``scitex_clew.ingest_offline_run``. Paths resolve against this
        host's project root; claims whose lineage passes through the node
        verify as ``exception`` with its declared reason.

        Parameters
        ----------
        manifest : str
            ``manifest.yaml`` or its directory.
        project_root : str, optional
            This host's project root (default: resolved here).
        dry_run : bool
            Check and summarise; write nothing.
        """
        from scitex_clew._offline import OfflineManifestError, ingest_offline_run

        try:
            return _json(
                ingest_offline_run(manifest, project_root=project_root, dry_run=dry_run)
            )
        except OfflineManifestError as exc:
            return _json({"error": str(exc)})

    @mcp.tool()
    async def clew_write_offline_manifest(
        out_dir: str,
        step: str,
        reason: str,
        inputs: dict[str, list[str]],
        outputs: dict[str, list[str]],
        script: str | None = None,
        config: list[str] | None = None,
        project_root: str | None = None,
        hash_inputs: bool = True,
    ) -> str:
        """Hash declared files and write manifest.yaml + files.csv (on the host where a step ran).

        Mirrors ``scitex_clew.write_offline_manifest``.

        Parameters
        ----------
        out_dir : str
            Directory to write into.
        step, reason : str
            Name of the step; why it cannot be re-run where claims are verified.
        inputs, outputs : dict
            ``{role label: [files or directories]}``.
        script : str, optional
            The script that ran (sha256 and git commit recorded).
        config : list of str, optional
            Config files the step read.
        project_root : str, optional
            Root the paths are written relative to (default: cwd).
        hash_inputs : bool
            False records inputs by size and mtime only.
        """
        from scitex_clew._offline import write_offline_manifest

        try:
            path = write_offline_manifest(
                out_dir,
                step=step,
                reason=reason,
                inputs=inputs,
                outputs=outputs,
                script=script,
                config=config or (),
                project_root=project_root,
                hash_inputs=hash_inputs,
            )
        except FileNotFoundError as exc:
            return _json({"error": str(exc)})
        return _json({"manifest": str(path)})

    @mcp.tool()
    async def clew_declare_exception(
        session_id: str, reason: str, dry_run: bool = False
    ) -> str:
        """Declare a recorded run a step that is not re-run, with a reason.

        Mirrors ``scitex_clew.declare_exception``: the run becomes an
        ``exception`` node; its files present here are still hash-checked,
        files not on this host stand as declared, it is never re-executed,
        and claims downstream read ``exception`` with the reason.

        Parameters
        ----------
        session_id : str
            The run to declare.
        reason : str
            Why it is not re-run, e.g. "GPU computation is heavy; rerunning it
            under Clew is impractical".
        dry_run : bool
            Report what would change; write nothing.
        """
        from scitex_clew._offline import declare_exception

        try:
            return _json(declare_exception(session_id, reason, dry_run=dry_run))
        except (ValueError, LookupError) as exc:
            return _json({"error": str(exc)})


    @mcp.tool()
    async def clew_declare_withheld(
        path: str, reason: str, sha256: str | None = None, dry_run: bool = False
    ) -> str:
        """Declare an input withheld: real content private, a redacted stand-in published.

        Mirrors ``scitex_clew.declare_withheld``. Where the real file is
        present it is hash-checked; where absent or a stand-in, runs that
        read it are exceptions with the reason and claims read ``exception``.

        Parameters
        ----------
        path : str
            The input as the runs read it.
        reason : str
            Why it is withheld, e.g. "withheld for privacy (data agreement)".
        sha256 : str, optional
            sha256 of the real content (default: computed from ``path``).
        dry_run : bool
            List the runs that would be marked; write nothing.
        """
        from scitex_clew._offline import declare_withheld

        try:
            return _json(declare_withheld(path, reason, sha256=sha256, dry_run=dry_run))
        except ValueError as exc:
            return _json({"error": str(exc)})


# EOF
