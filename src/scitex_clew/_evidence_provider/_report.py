#!/usr/bin/env python3
"""Build a ``scitex-live-paper.evidence-report`` from clew's own records.

Per registered claim of the project at ``project_root``:

* the verdict of ``clew verify --strict`` (:func:`verify_all_claims` with
  ``strict=True``), mapped to a contract state by :mod:`._states`;
* the claim record (manuscript location, stated text and value, source file
  and locator) from :func:`list_claims`;
* the minimal evidence graph: the claim's level-1 pruned graph
  (:func:`build_pruned_graph`), converted by :mod:`._graph`, with the nodes where
  verification failed marked ``failure`` (contract 1.1.0) by
  :mod:`._failures`. A claim clew cannot prune (no source file) gets
  ``graph: null`` and a ``graph_error``. The part of the graph that is not
  the claim node is stored once per report in ``graphs`` and referenced
  (contract 1.5.0, :mod:`._shared`); graphs carry data only unless drawings
  are asked for (``render_graphs``).

Every clew call runs inside a :func:`project_root` block, so the project
scope resolves from ``project_root`` and not from the working directory.

The report is shown to Live Paper readers, so it never names where the
project lives on the build host (contract 1.3.0): ``project_root`` is
omitted and ``project_name`` (the root's basename) names the project; every
path, including those inside ``details``, ``reason``, ``graph_error`` and a
node's ``failure.detail``, is project-relative. A ``source`` or ``location``
file outside the root stays absolute and is flagged ``external``, as the
contract says; a graph node outside the root is flagged too, and named without
its path (:mod:`._graph`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import scitex_logging as slogging

from .._exchange._relpaths import portable_text, text_without_host_paths
from ._author import mark_registered, mark_relation, registered_sources, relation
from ._failures import mark_failures
from ._graph import is_external, pruned_to_graph, relative_to_root
from ._shared import share_graphs
from ._states import SUPPORTED, classify_outcome, with_declared_step
from .._levels._verify import verdict_of
from ._supports import add_support_nodes

__all__ = [
    "PROVIDER_NAME",
    "SCHEMA_ID",
    "SCHEMA_VERSION",
    "build_evidence_graph",
    "build_evidence_report",
]

#: Contract implemented (the vendored schema in this package pins it).
SCHEMA_ID = "scitex-live-paper.evidence-report"
SCHEMA_VERSION = "1.7.0"
PROVIDER_NAME = "clew"
#: Prune level of the evidence graph: on-path (clew's default).
PRUNE_LEVEL = 1
_CLAIM_LIMIT = 10_000

logger = slogging.getLogger(__name__)


_NO_RENDER = object()


#: Default ``max_drawn_boxes``: a drawing that still has more boxes than this
#: after stacking is left out (the reader lists the graph's nodes instead).
MAX_DRAWN_BOXES = 300


class _DrawPlan:
    """How one report (or one graph request) draws its graphs.

    ``memo`` is shared by every graph of the report, so each distinct graph
    is drawn once (see :func:`scitex_clew._viz._graph_render.render_graph`).
    """

    def __init__(self, renderer, max_boxes):
        self.renderer = renderer
        self.max_boxes = max_boxes
        self.memo: dict = {}


def _render_option(options: Mapping[str, Any] | None):
    """How to pre-render graphs: a :class:`_DrawPlan`, or no drawing.

    ``render_graphs`` (bool, default False: the reader draws the graph data
    itself; True is for offline viewers that cannot draw); ``graph_renderer``
    (a callable in ``figrecipe.diagram.render_graph`` form, default
    figrecipe's own); ``max_drawn_boxes`` (int, default
    :data:`MAX_DRAWN_BOXES`; ``None`` for no limit).
    """
    opts = options or {}
    if not opts.get("render_graphs", False):
        return _NO_RENDER
    return _DrawPlan(
        opts.get("graph_renderer"), opts.get("max_drawn_boxes", MAX_DRAWN_BOXES)
    )


def _attach_rendering(graph: dict | None, plan, *, state, claim_type) -> dict | None:
    """Add the contract 1.4.0 ``rendering`` to *graph* (in place).

    figrecipe draws (clew only supplies the data). Without figrecipe, or when
    a drawing fails, the graph has no ``rendering``: the graph data is the
    evidence, the drawing a view of it that a consumer can still request.
    """
    if graph is None or plan is _NO_RENDER:
        return graph
    from .._viz._graph_render import GraphRendererMissing, GraphTooLarge, render_graph

    try:
        graph["rendering"] = render_graph(
            graph,
            state=state,
            claim_type=claim_type,
            renderer=plan.renderer,
            memo=plan.memo,
            max_boxes=plan.max_boxes,
        )
    except GraphRendererMissing as exc:
        logger.debug("evidence graph left undrawn: %s", exc)
    except GraphTooLarge as exc:
        logger.info("evidence graph left undrawn: %s", exc)
    except Exception as exc:  # noqa: BLE001 - the report must not fail on a drawing
        logger.warning("could not render the evidence graph: %s", exc)
    return graph


def _root(project_root: str | Path) -> Path:
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"clew project root is not a directory: {root}")
    return root


def _version() -> str | None:
    from .. import __version__

    return __version__


def _claim_graph(
    claim_id: str,
    root: Path,
    *,
    outcome: str,
    reason: str,
    details: list[str],
    source_file: str | None,
) -> dict:
    from .._chain._prune import build_pruned_graph
    from .._db import get_db

    db = get_db()
    file_ids: dict[str, str] = {}
    graph = pruned_to_graph(
        build_pruned_graph([claim_id], level=PRUNE_LEVEL, db=db),
        claim_id,
        root,
        run_lookup=db.get_run,
        file_ids=file_ids,
    )
    graph = mark_failures(
        graph,
        outcome=outcome,
        reason=reason,
        details=details,
        source_file=source_file,
        root=root,
        file_ids=file_ids,
    )
    for node in graph["nodes"]:
        failure = node.get("failure")
        if failure and failure.get("detail"):
            failure["detail"] = portable_text(failure["detail"], root)
    return graph


def _source_block(record, source_file: str | None, root: Path) -> dict:
    """The contract's ``source``: file, locator and (1.2.0) the value read there.

    ``value`` is what the source holds NOW at the claim's declared locator: a
    scalar for a whole-value locator (``"."``), else ``{field: value}`` for
    the fields that could be read. It is omitted when the claim declares no
    locator or nothing could be read; the reason a read failed is already in
    ``details`` (clew's own value check reports it).
    """
    locator = record.source_keys if record else None
    block: dict[str, Any] = {
        "file": relative_to_root(source_file, root),
        "locator": locator,
    }
    if is_external(source_file, root):
        block["external"] = True
    if not (locator and source_file):
        return block
    from .._claim._locator import WHOLE_VALUE, SourceLocatorError, read_source_value

    found: dict[str, Any] = {}
    for field, spec in locator.items():
        try:
            found[field] = read_source_value(Path(source_file), spec)
        except (SourceLocatorError, OSError, ValueError):
            continue
    if set(found) == {WHOLE_VALUE}:
        block["value"] = found[WHOLE_VALUE]
    elif found:
        block["value"] = found
    return block


def _portable_location(location: str | None, root: Path) -> str | None:
    """``/abs/paper.tex:L10`` -> ``paper.tex:L10`` when the file is in ``root``."""
    if not location:
        return location
    path, sep, line = location.rpartition(":L")
    if not (sep and line.isdigit()):
        path, sep, line = location, "", ""
    return f"{relative_to_root(path, root)}{sep}{line}"


#: The software environment is a replay caveat, not part of the verdict.
#: clew defines ENV_NOT_REPRODUCIBLE as "nothing recorded is false": the
#: values, hashes and recorded lineage still hold; only re-installing the
#: imported distributions by name and version from an index might run other
#: code (an editable or local build, files edited after install). Under
#: ``clew verify --strict`` -- the agent's DONE gate -- it stays an error. A
#: reader's verdict instead says whether the evidence supports the claim, so
#: the report verifies strictly with this pattern at WARNING and states the
#: environment beside the verdict (``environment`` + notes in ``details``).
ENVIRONMENT_AS_NOTE = {"env_not_reproducible": "warning"}
ENVIRONMENT_NOTE = (
    "its software environment cannot be re-installed from a package index as recorded"
)


def _environment_block(row, root: Path) -> dict | None:
    """``{"reproducible_from_index": False, "findings", "notes"}`` or None."""
    findings = list(getattr(row, "environment", None) or [])
    if not findings:
        return None
    portable = [
        {
            "distribution": f.get("distribution"),
            "version": f.get("version"),
            "kind": f.get("kind"),
            "message": text_without_host_paths(str(f.get("message") or ""), root),
        }
        for f in findings
    ]
    notes = [
        f"environment: {f['distribution']}=={f['version']} ({f['kind']}): {f['message']}"
        for f in portable
    ]
    return {"reproducible_from_index": False, "findings": portable, "notes": notes}


def _declared_exception(claim_id: str, records: Mapping, rows: Mapping, root: Path) -> dict | None:
    """The hand-declared steps behind a claim (contract 1.7.0), or None.

    Its own and those of every claim it rests on, however far down: an
    exception does not end where another number is computed from it.

    ``{"reason", "steps"}``: the authors' reasons, each once, and the steps by
    script (its path in the project), or by run id where no script is known.
    """
    found: list[dict] = []
    seen, pending = {claim_id}, [claim_id]
    while pending:
        current = pending.pop(0)
        found += getattr(rows.get(current), "exceptions", None) or []
        for entry in getattr(records.get(current), "supports", None) or []:
            if entry not in seen and not entry.startswith(("cite:", "file:")):
                seen.add(entry)
                pending.append(entry)
    if not found:
        return None
    reasons = dict.fromkeys(str(e["reason"]) for e in found)
    steps = dict.fromkeys(
        portable_text(str(e.get("script_path") or e["session_id"]), root) for e in found
    )
    return {"reason": portable_text("; ".join(reasons), root), "steps": list(steps)}


def _entry(
    row,
    record,
    root: Path,
    with_graph: bool,
    renderer=_NO_RENDER,
    records: Mapping | None = None,
    rows: Mapping | None = None,
    registered: Mapping[str, str] | None = None,
) -> dict:
    details = [str(d) for d in (row.details or [])]
    state, reason, status = classify_outcome(row.outcome, details)
    manuscript = record.file_path if record else None
    line = record.line_number if record else None
    label = None
    if manuscript:
        label = Path(manuscript).name + (f":L{line}" if line else "")
    source_file = (record.source_file if record else None) or row.source_file
    location: dict[str, Any] = {
        "file": relative_to_root(manuscript, root),
        "line": line or None,
        "label": label or _portable_location(row.location, root),
    }
    if is_external(manuscript, root):
        location["external"] = True
    entry: dict[str, Any] = {
        "claim_id": row.claim_id,
        "location": location,
        "claim_type": record.claim_type if record else None,
        "stated_text": (record.claim_value if record else None) or row.claim_value,
        "stated_value": record.checked_value if record else row.claim_value,
        "state": state,
        "reason": portable_text(reason, root),
        "source": _source_block(record, source_file, root),
        "details": [portable_text(d, root) for d in details],
        "provider_status": status,
        # honest verdict + level reached (scitex_clew._levels): additive
        "verification": verdict_of(record, row.outcome),
    }
    linked = relation(record)
    if linked:
        entry["evidence_relation"] = linked
    records = records if records is not None else {row.claim_id: record}
    rows = rows if rows is not None else {row.claim_id: row}
    declared = _declared_exception(row.claim_id, records, rows, root)
    if declared is not None:
        entry["declared_exception"] = declared
        if state == SUPPORTED:  # said here too: an older reader shows only this
            entry["reason"] = with_declared_step(entry["reason"], len(declared["steps"]))
    environment = _environment_block(row, root)
    if environment is not None:
        if state == SUPPORTED:
            entry["reason"] = f"{entry['reason']}; {ENVIRONMENT_NOTE}"
        entry["details"].extend(environment.pop("notes"))
        entry["environment"] = environment
    if not with_graph:
        return entry  # key omitted: the consumer asks evidence_graph on demand
    if not source_file:
        # A claim resting on other claims has a graph of claim nodes (1.6.0).
        entry["graph"] = mark_relation(
            add_support_nodes(None, row.claim_id, records, rows, state=state), linked
        )
        if entry["graph"] is None:
            entry["graph_error"] = (
                "the claim has no source file, so it has no pruned graph"
            )
            return entry
        _attach_rendering(
            entry["graph"], renderer, state=state, claim_type=entry["claim_type"]
        )
        return entry
    try:
        entry["graph"] = add_support_nodes(
            _claim_graph(
                row.claim_id,
                root,
                outcome=row.outcome,
                reason=reason,
                details=details,
                source_file=source_file,
            ),
            row.claim_id,
            records,
            rows,
            state=state,
        )
        mark_relation(entry["graph"], linked)
        mark_registered(entry["graph"], root, registered)
    except Exception as exc:  # noqa: BLE001 - surfaced per claim as graph_error
        entry["graph"] = None
        entry["graph_error"] = portable_text(
            f"clew could not prune the claim: {exc}", root
        )
    _attach_rendering(
        entry["graph"], renderer, state=state, claim_type=entry["claim_type"]
    )
    return entry


def build_evidence_report(
    project_root: str | Path,
    claim_ids: Iterable[str] | None = None,
    options: Mapping[str, Any] | None = None,
) -> dict:
    """The evidence report for the registered claims at ``project_root``.

    Parameters
    ----------
    project_root
        The clew project (the directory its claims were registered in).
    claim_ids
        Only these registered claims; ``None`` means every claim. An id clew
        does not hold is not a registered claim and is not reported.
    options
        ``with_graphs`` (bool, default True): False omits each ``graph`` key,
        so a consumer fetches graphs through :func:`build_evidence_graph`.
        ``shared_graphs`` (bool, default True): the provenance common to
        several claims is stored once in the top-level ``graphs`` map and
        each claim's ``graph`` refers to it (contract 1.5.0, see
        :mod:`._shared`); False keeps every graph inline (the 1.4.0 form).
        ``render_graphs`` (bool, default False): each claim's graph also
        carries a pre-rendered SVG ``rendering`` (contract 1.4.0), for
        offline viewers that cannot draw, drawn by figrecipe when installed
        (or by ``graph_renderer``, a callable). Each distinct graph is drawn
        once per report; sibling files are stacked; a drawing with more
        than ``max_drawn_boxes`` boxes after stacking (default
        :data:`MAX_DRAWN_BOXES`, ``None`` for no limit) is left out and the
        reader lists the graph's nodes.
        Other keys are a consumer's own and are ignored.

    Verification is always strict: ``supported`` requires the source to have
    a recorded computation behind it, which non-strict verify does not check.
    The one exception is the software environment (see
    :data:`ENVIRONMENT_AS_NOTE`): it is reported with the claim, never as
    its verdict.

    ``checked_at`` is the UTC time at which the files were compared with their
    record, so a reader without the files can say "as of" that day.
    """
    from .._claim import list_claims, verify_all_claims
    from .._db._paths import project_root as project_root_cm

    root = _root(project_root)
    with_graphs = bool((options or {}).get("with_graphs", True))
    renderer = _render_option(options)
    wanted = set(claim_ids) if claim_ids is not None else None
    # The start of the comparison: a file changed while it runs is newer than this.
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with project_root_cm(root):
        result = verify_all_claims(strict=True, severity_overrides=ENVIRONMENT_AS_NOTE)
        records = {c.claim_id: c for c in list_claims(limit=_CLAIM_LIMIT)}
        rows = {row.claim_id: row for row in result.claims}
        registered = registered_sources() if with_graphs else {}
        claims = [
            _entry(
                row,
                records.get(row.claim_id),
                root,
                with_graphs,
                renderer,
                records=records,
                rows=rows,
                registered=registered,
            )
            for row in result.claims
            if wanted is None or row.claim_id in wanted
        ]
    report: dict[str, Any] = {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "provider": {"name": PROVIDER_NAME, "version": _version()},
        "project_name": root.name,
        "checked_at": checked_at,
    }
    if with_graphs and (options or {}).get("shared_graphs", True):
        report["graphs"] = share_graphs(claims)
    report["claims"] = claims
    return report


def build_evidence_graph(
    project_root: str | Path,
    claim_id: str,
    options: Mapping[str, Any] | None = None,
) -> dict | None:
    """One claim's evidence graph; ``None`` when it has no source and no supports.

    Raises :class:`KeyError` when ``claim_id`` is not a registered claim.
    *options* takes the report's ``render_graphs`` / ``graph_renderer``; the
    prune level is fixed at 1.
    """
    from .._claim import list_claims, verify_all_claims
    from .._db._paths import project_root as project_root_cm

    root = _root(project_root)
    with project_root_cm(root):
        records = {c.claim_id: c for c in list_claims(limit=_CLAIM_LIMIT)}
        if claim_id not in records:
            raise KeyError(f"{claim_id!r} is not a registered clew claim")
        record = records[claim_id]
        if not (record.source_file or record.supports):
            return None
        # The same strict verdict the report uses, so the failing nodes of an
        # on-demand graph equal the report's (scoped to this claim's file;
        # every claim when it rests on others, whose states the graph shows).
        result = verify_all_claims(
            file_path=None if record.supports else record.file_path,
            strict=True,
            severity_overrides=ENVIRONMENT_AS_NOTE,
        )
        rows = {r.claim_id: r for r in result.claims}
        row = rows[claim_id]
        details = [str(d) for d in (row.details or [])]
        state, reason, _status = classify_outcome(row.outcome, details)
        graph = None
        if record.source_file:
            graph = _claim_graph(
                claim_id,
                root,
                outcome=row.outcome,
                reason=reason,
                details=details,
                source_file=record.source_file or row.source_file,
            )
        graph = add_support_nodes(graph, claim_id, records, rows, state=state)
        mark_relation(graph, relation(record))
        mark_registered(graph, root, registered_sources())
    return _attach_rendering(
        graph, _render_option(options), state=state, claim_type=record.claim_type
    )


# EOF
