#!/usr/bin/env python3
"""Claim export — enriched claims.json + provenance-chain flag resolution."""

from __future__ import annotations

import importlib.metadata
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .._db import get_db
from ._legend import legend_attribution as _legend_attribution
from ._legend import legend_citations as _legend_citations
from ._legend import legend_kinds as _legend_kinds
from ._legend import legend_statuses as _legend_statuses
from ._model import (
    _CLAIM_PALETTE,
    _DISPLAY_GROUPS,
    _DISPLAY_PALETTE,
    _PALETTE_FALLBACK,
    _resolve_display_group,
    _resolve_status,
)


def _resolve_chain_flags(claim) -> tuple:
    """Derive ``chain_has_exception`` and ``chain_has_frozen`` for a claim.

    Walks the provenance DAG reachable from the claim's ``source_session``
    (or the newest producer of ``source_file`` when only that is available)
    using the **existing** :func:`scitex_clew._chain._routes.resolve_file_dag`
    walk — no custom DAG traversal here.

    Rules
    -----
    * ``chain_has_exception``: any run reachable from the starting session has
      ``provenance == 'exception'`` in the ``runs`` table.
    * ``chain_has_frozen``: any ``file_hashes`` row whose ``session_id`` is in
      the resolved session set has ``frozen == 1``.
    * If neither ``source_session`` nor ``source_file`` is present (claim has
      no computable provenance), both flags default to ``False`` — safe.
    * Never re-hashes anything: DB-metadata only, cheap per claim.

    Returns
    -------
    tuple of (bool, bool)
        ``(chain_has_exception, chain_has_frozen)``.
    """
    from .._chain._routes import resolve_file_dag, resolve_producer

    db = get_db()

    # Determine the leaf session to start the backward DAG walk.
    session_id = claim.source_session
    if not session_id and claim.source_file:
        # Producer of the bytes the claim was registered against.
        session_id = resolve_producer(
            db, str(Path(claim.source_file).resolve()), claim.source_hash
        )

    if not session_id:
        # No provenance link at all — safe defaults.
        return False, False

    # Walk the provenance DAG from the leaf session backward.
    _, all_ids = resolve_file_dag([session_id], db=db)

    if not all_ids:
        return False, False

    # chain_has_exception: any `runs` row in the resolved session set has
    # provenance == 'exception'. chain_has_frozen: any `file_hashes` row in
    # the resolved session set has frozen == True. Read per session (one
    # filtered query each), never a scan of the whole tables: an ingested
    # offline run alone can hold tens of thousands of file rows.
    from .._offline._withheld import unchecked_withheld

    runs = [db.get_run(sid) or {} for sid in all_ids]
    chain_has_exception = any(
        r.get("provenance") == "exception" or unchecked_withheld(r) for r in runs
    )
    chain_has_frozen = any(
        r.get("frozen") for sid in all_ids for r in db.session_file_records(sid)
    )

    return chain_has_exception, chain_has_frozen


def _resolve_exception_reasons(claim) -> list[tuple]:
    """Return the list of exception nodes in a claim's provenance chain.

    Walks the SAME provenance DAG that :func:`_resolve_chain_flags` walks,
    reusing :func:`scitex_clew._chain._routes.resolve_file_dag` exactly —
    no custom traversal.

    Returns
    -------
    list of (str, str)
        ``[(session_id, reason), ...]`` for every run in the resolved session
        set whose ``provenance == 'exception'``. A NULL/empty ``exception_reason``
        in the DB is replaced by the string ``"no reason given"``.
        Returns an empty list when the claim has no provenance link or there
        are no exception nodes in the chain.
    """
    from .._chain._routes import resolve_file_dag, resolve_producer

    db = get_db()

    # Determine the leaf session to start the backward DAG walk.
    session_id = claim.source_session
    if not session_id and claim.source_file:
        # Producer of the bytes the claim was registered against.
        session_id = resolve_producer(
            db, str(Path(claim.source_file).resolve()), claim.source_hash
        )

    if not session_id:
        return []

    # Walk the provenance DAG from the leaf session backward.
    _, all_ids = resolve_file_dag([session_id], db=db)

    if not all_ids:
        return []

    # `runs` rows in the resolved session set with provenance == 'exception',
    # sorted by session_id — Store has no WHERE/ORDER-BY, so this is a plain
    # Python filter + sort over db._runs.rows() (see _resolve_chain_flags).
    matches = [
        r.values
        for r in db._runs.rows()
        if r.values.get("session_id") in all_ids
        and r.values.get("provenance") == "exception"
    ]
    matches.sort(key=lambda values: values.get("session_id") or "")

    result = []
    for values in matches:
        sid = values.get("session_id")
        reason = values.get("exception_reason")
        if not reason:
            reason = "no reason given"
        result.append((sid, reason))

    # Inputs withheld (real content private) and not present here.
    from .._offline._withheld import unchecked_withheld, withheld_reason

    listed = {sid for sid, _ in result}
    for sid in sorted(all_ids - listed):
        held = unchecked_withheld(db.get_run(sid))
        if held:
            result.append((sid, withheld_reason(held)))

    return result


def figure_identity(claim_type: str, source_file: str | None) -> dict:
    """``figure_id`` / ``figure_path`` of a figure claim, else ``{}``.

    A figure claim is registered against the figure file itself (its
    ``source_file``), the way a value claim is registered against the file
    holding the value. ``figure_path`` is that file as exported (project-
    relative when inside the root); ``figure_id`` is its stem, the name a
    bundle builder gives the copy it places in ``figz/<figure_id>.<ext>``.
    Claims of any other type, or a figure claim without a source file, get
    no figure fields.
    """
    if claim_type != "figure" or not source_file:
        return {}
    return {
        "figure_id": PurePosixPath(source_file.replace("\\", "/")).stem,
        "figure_path": source_file,
    }


def _ensure_runtime_gitignore(runtime_dir: Path) -> None:
    """Mark ``.scitex/clew/runtime/`` as regenerable, never-committed state.

    The runtime export is rebuilt from the store at any time, so the
    directory carries its own ``*`` ``.gitignore`` (ecosystem rule PS-234),
    whatever the enclosing project's ignore rules say. An existing file is
    left alone.
    """
    ignore = runtime_dir / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")


def export_claims_json(
    path: str | Path | None = None,
    *,
    file_path_filter: str | None = None,
    read_only: bool = True,
    include_superseded: bool = False,
    include_source_references: bool = True,
) -> Path:
    """Export every registered claim to a canonical JSON artifact.

    The exported file is the single human-readable + machine-consumable
    view of the claims store. The store remains the
    source of truth; this JSON is a regenerable artifact.

    Path resolution for the artifact (the STORE has no path)::

        1. Explicit ``path`` argument.
        2. ``$SCITEX_CLEW_CLAIMS_JSON`` env var (escape hatch).
        3. ``<project_root>/.scitex/clew/runtime/claims.json``
           (project root = nearest ancestor dir with ``.git`` or
           ``pyproject.toml``; falls back to cwd if none found).

    Parameters
    ----------
    path : str | Path, optional
        Override the resolved path. Useful for tests / one-off dumps.
    file_path_filter : str, optional
        When set, only claims registered against this manuscript file
        path are exported. Default: every claim in the DB.
    read_only : bool, optional
        After writing, ``chmod 0o444`` the file so accidental edits
        fail loudly at the OS layer. Default True (the file IS
        derived). Set False for tests that need to mutate the file.
    include_superseded : bool, optional
        When False (default), superseded claims are excluded from the
        exported JSON — consumers should only see active claims.
        Pass True to include them (audit/debug use).
    include_source_references : bool, optional
        Include located artifact paths, hashes and selectors in local
        exports. Public consumers can pass False to omit this metadata.

    Returns
    -------
    Path
        The path the artifact was written to (absolute).

    Examples
    --------
    >>> import scitex_clew as clew
    >>> clew.add_claim("paper.tex", "value", 42, "0.94", source_file="r.csv")
    >>> # claims.json now auto-exported under ./.scitex/clew/runtime/
    >>> clew.export_claims_json()  # idempotent — re-emit on demand
    PosixPath('.../.scitex/clew/runtime/claims.json')
    """
    from ._batch import Progress
    from ._register import list_claims

    path, runtime_default = resolve_export_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if runtime_default:
        _ensure_runtime_gitignore(path.parent)

    claims = list_claims(
        file_path=file_path_filter,
        limit=EXPORT_LIMIT,
        include_superseded=include_superseded,
    )
    context = EnrichContext.load(include_source_references)

    progress = Progress("exporting claims.json", total=len(claims))
    enriched_claims = []
    # Accumulate all exception nodes across all claims for top-level dedup list.
    all_exception_pairs: dict[str, str] = {}  # session_id -> reason (deduped)
    for c in claims:
        base, exc_pairs = enrich_claim(c, context)
        for sid, reason in exc_pairs:
            all_exception_pairs.setdefault(sid, reason)
        enriched_claims.append(base)
        progress.step()
    progress.finish()

    payload = build_payload(
        [c.status for c in claims],
        enriched_claims,
        all_exception_pairs,
        citations(context.root),
    )
    write_payload(path, payload, read_only)
    return path


#: ``export_claims_json`` exports at most this many claims (list_claims limit).
EXPORT_LIMIT = 10_000

#: Schema of the document :func:`build_payload` writes.
SCHEMA_VERSION = "1.7"


def resolve_export_path(path: str | Path | None) -> tuple[Path, bool]:
    """The artifact path (see :func:`export_claims_json`) and whether it is
    the default runtime location."""
    from .._db import _core as _db_core

    if path is not None:
        return Path(path).resolve(), False
    env_path = os.environ.get("SCITEX_CLEW_CLAIMS_JSON")
    if env_path:
        return Path(env_path).resolve(), False
    default = _db_core._default_claims_json_path(_db_core._find_project_root())
    return Path(default).resolve(), True


class EnrichContext:
    """What every claim's enrichment reads once per export."""

    def __init__(self, manifest, db, root: Path, include_source_references: bool):
        self.manifest = manifest
        self.gate_active = manifest is not None and manifest.active
        self.db = db
        self.root = root
        self.include_source_references = include_source_references

    @classmethod
    def load(cls, include_source_references: bool = True) -> "EnrichContext":
        # Registered-source gate (opt-in): load the manifest ONCE. Absent ->
        # None -> gate inactive (grounded stays None -> zero behavior change).
        # Malformed -> ValueError (fail loud).
        from .._sources import load_sources_manifest
        from ._portable import export_root

        return cls(
            load_sources_manifest(), get_db(), export_root(), include_source_references
        )


def enrich_claim(c, context: EnrichContext) -> tuple[dict, list[tuple]]:
    """One claim's exported entry, and the exception nodes of its chain.

    The v1.1+ enrichment fields are appended AFTER all existing fields so the
    existing field order (and thus byte-positions for streaming parsers) is
    unchanged. New fields are purely additive.
    """
    from .._sources import is_grounded
    from ._portable import portable_fields

    base = c.to_dict()  # all existing fields, byte-identical
    if not context.include_source_references:
        base.pop("source_references", None)
    if base.get("git"):
        # the host's absolute checkout path stays out of a shared export
        base["git"] = {k: v for k, v in base["git"].items() if k != "root"}
    chain_has_exception, chain_has_frozen = _resolve_chain_flags(c)
    # Schema v1.4: registered-source gate. grounded is None when the gate
    # is inactive (no manifest) -> identical to v1.3. When active, False
    # demotes an otherwise-green claim to "unsourced".
    grounded = None
    if context.gate_active:
        grounded = is_grounded(c, context.manifest, context.db)
    # Schema v1.3/1.4: resolved full-8 status via color precedence —
    # mismatch/missing > unsourced > [verified claims only: exception >
    # frozen] > suspect > verified > registered
    resolved_status = _resolve_status(
        c.status, chain_has_exception, chain_has_frozen, grounded
    )
    base["color"] = _CLAIM_PALETTE.get(resolved_status, _PALETTE_FALLBACK)
    base["resolved_status"] = resolved_status
    base["chain_has_exception"] = chain_has_exception
    base["chain_has_frozen"] = chain_has_frozen
    # Schema v1.4 additive: per-claim groundedness (None => gate inactive).
    base["grounded"] = grounded
    # Schema v1.3: display group + display color (color-only)
    display_group = _resolve_display_group(
        c.status, chain_has_exception, chain_has_frozen, grounded
    )
    base["display_group"] = display_group
    base["display_color"] = _DISPLAY_PALETTE[display_group]
    # Schema v1.3 additive: exception_reasons for this claim's chain.
    exc_pairs = _resolve_exception_reasons(c) if chain_has_exception else []
    base["exception_reasons"] = [reason for _, reason in exc_pairs]
    # Schema v1.5: in-project paths relative to the project root; paths
    # outside it stay absolute and are flagged ``<field>_external``.
    portable_fields(base, ("file_path", "source_file"), context.root)
    # Schema v1.6 additive: a figure claim's registered source file IS the
    # figure, so name it for consumers that show the image.
    base.update(figure_identity(c.claim_type, base["source_file"]))
    return base, exc_pairs


def citations(root: Path) -> list[dict]:
    """Schema v1.7: the project's citation claims (the source is the cited
    work), listed and counted apart from ``claims`` so ``claims_count`` and
    the attestation counts stay about data claims."""
    from .._citation._claims import citation_entries

    return citation_entries(root)


def package_version() -> str:
    try:
        return importlib.metadata.version("scitex-clew")
    except importlib.metadata.PackageNotFoundError:
        return "0.0.0"


def build_payload(
    statuses: list[str],
    enriched_claims: list[dict],
    exception_pairs: dict[str, str],
    citation_list: list[dict],
) -> dict:
    """The claims.json document around the per-claim entries.

    ``statuses`` are the claims' (normalised) stored statuses, in order.
    """
    from .._citation._claims import citation_counts as _citation_counts
    from ._portable import PATHS_NOTE

    # Schema v1.3: attestation + legend blocks (4-state, no subbadges).
    _pkg_version = package_version()
    claims_count = len(statuses)
    verified_count = sum(1 for status in statuses if status == "verified")
    unverified_count = claims_count - verified_count
    # Schema v1.4 additive: how many claims the source gate demoted to amber.
    unsourced_count = sum(
        1 for e in enriched_claims if e["resolved_status"] == "unsourced"
    )
    # Schema v1.3: 4 display buckets — the reader's legend (color-only, no
    # icons). v1.4.1: NO separate `unsourced` row — it folds into `suspect`.
    # The wording is defined once in ._legend (also used by `clew export-tex`).
    legend_statuses = _legend_statuses(_DISPLAY_PALETTE)

    return {
        "_note": (
            "AUTO-GENERATED by scitex_clew.export_claims_json() from "
            "the clew store. Do NOT edit by hand — re-emit by calling "
            "scitex_clew.export_claims_json() (default-on after every "
            "clew.add_claim()) or by re-running your pipeline."
        ),
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        # Full-8 status palette (author tooling + DAG fidelity).
        "palette": dict(_CLAIM_PALETTE),
        # 4-bucket reader palette (color-only, no icons).
        "display_palette": dict(_DISPLAY_PALETTE),
        # Per-status collapse map: full-7 status -> display bucket.
        "display_groups": dict(_DISPLAY_GROUPS),
        "claims_count": claims_count,
        # Schema v1.5: what the per-claim paths are relative to.
        "paths": dict(PATHS_NOTE),
        "attestation": {
            "text": "Provenance checked by SciTeX Clew.",
            "tool": "scitex-clew",
            "version": _pkg_version,
            "url": "https://github.com/scitex-ai/scitex-clew",
            "color": _CLAIM_PALETTE["verified"],
            "verified_count": verified_count,
            "unverified_count": unverified_count,
            # Schema v1.4: source-gate demotions (0 when the gate is inactive).
            "unsourced_count": unsourced_count,
            # Schema v1.7: citations, counted on their own (never above).
            "citation_counts": _citation_counts(citation_list),
        },
        "legend": {
            "statuses": legend_statuses,
            "badge": {
                "template": "{verified} verified · {unverified} unverified",
                "all_clear": "Clew Verified — all {n} claims match source",
            },
            # Additive: what provided the marks -- one small line a host may
            # show under its key (text + project link; generic, ._legend).
            "attribution": _legend_attribution(_pkg_version),
            # Schema v1.7: what each citation state means (._legend).
            "citations": _legend_citations(_DISPLAY_PALETTE),
            # Additive: kinds a reader must tell apart -- a sentence is linked
            # to its evidence by the author, who is responsible (._legend).
            "kinds": _legend_kinds(),
        },
        # Schema v1.3 additive: deduped exception nodes across all claims.
        # Stable sort by session_id for determinism.
        "exceptions": [
            {"session_id": sid, "reason": reason}
            for sid, reason in sorted(exception_pairs.items())
        ],
        "claims": enriched_claims,
        # Schema v1.7: citation claims (claim_type "citation"), see above.
        "citations_count": len(citation_list),
        "citations": citation_list,
    }


def write_payload(path: Path, payload: dict, read_only: bool) -> None:
    """Write ``payload`` to ``path`` atomically (see :mod:`._export_text`)."""
    from ._export_text import dump_document, remember, write_atomic

    write_atomic(path, dump_document(payload), read_only)
    remember(path, payload)


# EOF
