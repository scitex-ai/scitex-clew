#!/usr/bin/env python3
"""Assemble a Live Paper bundle from a compiled manuscript and the claim store.

scitex-live-paper renders a *bundle directory* and never imports clew (the
two meet only through published contracts). This module is clew's side of
that boundary: it writes, in one directory,

* ``manuscript.pdf`` (or ``manuscript.tex``) -- a copy of the compiled paper;
* ``claims.json`` -- :func:`export_claims_json` (claims schema 1.7: the
  data claims, plus the citation claims in their own ``citations`` list;
  located source references are omitted);
* ``evidence-report.json`` -- :func:`build_evidence_report`
  (``scitex-live-paper.evidence-report`` 1.7.0): per claim, its verdict and
  minimal evidence graph (claim <- source file <- run <- inputs), the
  provenance common to several claims stored once in ``graphs``; graph
  data only, unless ``with_drawings``;
* ``figz/<figure_id>.<ext>`` -- the source file of every figure claim,
  named by the ``figure_id`` written into ``claims.json`` (one record, so a
  viewer always finds the blob a claim names). The copy is the file the
  claim verifies, not the manuscript's media copy: the two can carry
  different names (scitex-writer renames the figures it embeds), and only
  the source carries the hash the claim is checked against. Only formats a
  reader shows (:data:`FIGURE_SUFFIXES`) are placed; a figure claim whose
  source is in another format is reported in ``figures_missing``;
* ``pdf-anchors.json`` and ``citation-verification.json`` -- scitex-writer's
  sidecars of the compiled PDF (where each claim and figure is printed; the
  per-citation verdicts), copied only when written for exactly that PDF.
  When the bundle carries citation claims, ``citation-verification.json`` is
  instead written from them (:mod:`._live_paper_citations`), so the reader's
  Citations tab and its PDF marks show one verdict per citation;
* ``source-version.json`` -- the git commit the project's sources were at
  (date, short hash, commit / history links), when the project is in a git
  work tree (see :mod:`._live_paper_source_version`);
* ``supplementary.pdf`` with its ``supplementary.pdf-anchors.json`` and
  ``supplementary.pdf-citation-verification.json`` -- the paper's
  supplementary material, when it has one (a scitex-writer project's
  ``02_supplementary/supplementary.pdf``, or one given explicitly; see
  :mod:`._live_paper_supplement`). The claims printed in it are the
  project's registered claims already in ``claims.json``.

The bundle is built in a sibling temporary directory and swapped in at the
end, so a viewer reading the directory never sees half a bundle.

``claims=False`` builds a bundle for a host that has no claim store for the
project: the manuscript plus a ``claims.json`` with no claims that says why
(``claims_store: "unavailable"``), and no evidence report. Nothing touches a
store, so the call cannot fall back to the host's own store.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

__all__ = ["FIGURE_SUFFIXES", "MANUSCRIPT_SUFFIXES", "export_live_paper_bundle"]

#: Manuscript formats a Live Paper bundle carries (``manuscript.<suffix>``).
MANUSCRIPT_SUFFIXES = (".pdf", ".tex")
CLAIMS_FILE = "claims.json"
EVIDENCE_FILE = "evidence-report.json"
FIGURES_DIR = "figz"
#: Figure formats a Live Paper reader shows from ``figz/`` (scitex-live-paper
#: 0.5.23 and later; earlier readers show only ``.svg`` and ``.png``).
FIGURE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg")
#: Claim positions on the PDF pages (scitex-live-paper's bundle sidecar).
PDF_ANCHORS_FILE = "pdf-anchors.json"
#: Per-citation verdicts for the PDF (scitex-live-paper's bundle sidecar).
CITATION_VERIFICATION_FILE = "citation-verification.json"
#: scitex-writer's sidecar suffix (after ``<pdf name>``) -> (bundle file name,
#: the mapping it must carry).
_WRITER_SIDECARS = {
    "-anchors.json": (PDF_ANCHORS_FILE, "anchors"),
    "-citation-verification.json": (CITATION_VERIFICATION_FILE, "citations"),
}

_NO_STORE_NOTE = (
    "No claim store is configured for this project on this host, so this "
    "bundle carries the manuscript without claims."
)


def export_live_paper_bundle(
    out_dir: str | Path,
    *,
    manuscript: str | Path,
    project_root: str | Path | None = None,
    claims: bool = True,
    with_drawings: bool = False,
    supplementary: str | Path | bool | None = None,
    repository_url: str | None = None,
) -> dict:
    """Write a Live Paper bundle for ``manuscript`` into ``out_dir``.

    A figure claim can name its working recipe with
    ``metadata={"recipe_path": "figures/summary.recipe.yaml"}`` at
    registration. The bundle records the recipe path if the file exists
    within the project. A hosted reader can then open it in the workspace.

    Parameters
    ----------
    out_dir
        The bundle directory. Replaced as a whole when it already exists; it
        must not be a symbolic link.
    manuscript
        The compiled manuscript (``.pdf`` preferred, or ``.tex``).
    project_root
        The clew project whose claims the bundle carries. Default: clew's
        project root (the active :func:`project_root` override, else the
        nearest ``.git`` / ``pyproject.toml`` ancestor).
    claims
        False writes a claim-less bundle and touches no store (see module
        docstring).
    with_drawings
        True also puts a pre-rendered SVG of each claim's graph into the
        evidence report (``render_graphs``), for offline viewers that cannot
        draw. Default False: the report carries graph data only.
    supplementary
        The compiled supplementary PDF. ``None`` (default) bundles a
        scitex-writer project's ``02_supplementary/supplementary.pdf`` when
        the manuscript is its ``01_manuscript/*.pdf`` and the file exists;
        a path bundles that PDF; ``False`` bundles none. A ``.tex``
        manuscript gets no supplement.
    repository_url
        Web address for the commit and history links in ``source-version.json``.
        It must match the web address of ``origin``, which is used by default.
        The project must declare a public repository and a locally known
        origin branch must contain the commit.

    Returns
    -------
    dict
        ``path`` (the bundle directory), ``manuscript`` (its file name),
        ``claims`` (how many claims it carries), ``citations`` (how many
        citation claims), ``evidence`` (whether an
        evidence report was written), ``figures`` (``figz/`` file names),
        ``figures_missing`` (ids of figure claims left without a ``figz/``
        blob: source outside the project, a symbolic link, missing, or in a
        format a reader cannot show, see :data:`FIGURE_SUFFIXES`) and
        ``claims_store`` (``"available"`` or ``"unavailable"``),
        ``supplementary`` (``"supplementary.pdf"`` or ``None``) and, with a
        supplement, ``supplementary_anchors`` and
        ``supplementary_citation_verification`` (whether its sidecars were
        carried), ``sidecars_ignored`` (names of position or citation files
        that lie beside a PDF but were left out, usually because they were
        written for another build of it), and ``source_version``: the ``source-version.json``
        record (the commit the sources were at, see
        :mod:`._live_paper_source_version`), None outside git.
    """
    source = Path(manuscript)
    if source.suffix.lower() not in MANUSCRIPT_SUFFIXES:
        raise ValueError(
            f"manuscript must be one of {', '.join(MANUSCRIPT_SUFFIXES)}: {source.name}"
        )
    if not source.is_file():
        raise FileNotFoundError(f"manuscript not found: {source}")
    from ._live_paper_supplement import (
        place_supplementary,
        resolve_supplementary,
        write_supplementary_citations,
    )

    supplement = resolve_supplementary(supplementary, source)
    out = Path(out_dir).absolute()
    if out.is_symlink():
        raise ValueError(f"bundle directory must not be a symbolic link: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)

    staging = Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))
    try:
        name = f"manuscript{source.suffix.lower()}"
        shutil.copyfile(source, staging / name)
        anchors = _place_sidecar(staging, source, "-anchors.json")
        citations = _place_sidecar(staging, source, "-citation-verification.json")
        placed = {"supplementary": None}
        if supplement is not None:
            placed = place_supplementary(staging, supplement)
        if claims:
            summary = _write_claims(staging, _root(project_root), with_drawings)
            # One verdict per citation: the PDF marks follow the citation
            # claims the Citations tab shows (see _live_paper_citations).
            from ._live_paper_citations import write_citation_verification

            citations = write_citation_verification(staging, name) or citations
            if supplement is not None:
                exported = json.loads(
                    (staging / CLAIMS_FILE).read_text(encoding="utf-8")
                )
                write_supplementary_citations(staging, exported.get("citations") or [])
        else:
            summary = _write_no_store_claims(staging)
        version = _write_source_version(
            staging, _root(project_root), claims, repository_url
        )
        from ._live_paper_paths import without_machine_paths

        without_machine_paths(staging, _root(project_root))
        _swap(staging, out)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    carried = {(source, "-anchors.json"): anchors}
    carried[(source, "-citation-verification.json")] = citations
    if supplement is not None:
        carried[(supplement, "-anchors.json")] = placed["supplementary_anchors"]
        carried[(supplement, "-citation-verification.json")] = placed[
            "supplementary_citation_verification"
        ]
    return {
        "path": str(out),
        "manuscript": name,
        "pdf_anchors": anchors,
        "citation_verification": citations,
        **placed,
        "sidecars_ignored": _ignored_sidecars(carried),
        **summary,
        "source_version": version,
    }


def _write_source_version(
    staging: Path, root: Path, claims: bool, repository_url: str | None
) -> dict | None:
    """``source-version.json``: the commit the project's sources were at."""
    from ._live_paper_source_version import write_source_version

    entries = []
    if claims:
        exported = json.loads((staging / CLAIMS_FILE).read_text(encoding="utf-8"))
        entries = exported.get("claims") or []
    return write_source_version(staging, root, entries, repository_url)


def _place_sidecar(staging: Path, source: Path, suffix: str) -> bool:
    """Copy one of the compile's PDF sidecars into the bundle, if it fits.

    scitex-writer writes, beside the compiled PDF, ``<pdf>-anchors.json``
    (where each ``\\vclaim`` and figure sits on the page) and
    ``<pdf>-citation-verification.json`` (the per-citation verdicts).
    scitex-live-paper reads them from the bundle as ``pdf-anchors.json`` and
    ``citation-verification.json``, and ignores them unless their
    ``pdf_sha256`` is the bundled PDF's. Only a sidecar written for exactly
    this PDF is copied: a symbolic link, an unreadable file or a sidecar of
    another compile is left out.
    """
    sidecar = source.with_name(f"{source.name}{suffix}")
    if source.suffix.lower() != ".pdf" or sidecar.is_symlink() or not sidecar.is_file():
        return False
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    name, required = _WRITER_SIDECARS[suffix]
    if not isinstance(payload, dict) or not isinstance(payload.get(required), dict):
        return False
    digest = hashlib.sha256(
        (staging / f"manuscript{source.suffix.lower()}").read_bytes()
    )
    if payload.get("pdf_sha256") != digest.hexdigest():
        return False
    shutil.copyfile(sidecar, staging / name)
    return True


def _ignored_sidecars(carried: dict) -> list:
    """Names of sidecars that exist beside a PDF but did not reach the bundle.

    ``carried`` maps ``(pdf, suffix)`` to whether the bundle has that part.
    The usual cause is a PDF replaced after its sidecar was written: the
    reader would then mark no claim in it, so the caller is told.
    """
    sidecars = {
        pdf.with_name(f"{pdf.name}{suffix}"): done
        for (pdf, suffix), done in carried.items()
        if pdf.suffix.lower() == ".pdf"
    }
    return [
        path.name
        for path, done in sidecars.items()
        if not done and (path.is_file() or path.is_symlink())
    ]


def _root(project_root: str | Path | None) -> Path:
    if project_root is not None:
        return Path(project_root).resolve()
    from .._claim._portable import export_root

    return export_root()


def _write_claims(staging: Path, root: Path, with_drawings: bool = False) -> dict:
    """Evidence first (it verifies, so the exported statuses are current)."""
    from .._claim import export_claims_json
    from .._db._paths import project_root as project_root_cm
    from ._report import build_evidence_report

    report = build_evidence_report(root, None, {"render_graphs": with_drawings})
    (staging / EVIDENCE_FILE).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with project_root_cm(root):
        export_claims_json(
            path=staging / CLAIMS_FILE,
            read_only=False,
            include_source_references=False,
        )
    exported = json.loads((staging / CLAIMS_FILE).read_text(encoding="utf-8"))
    entries = exported.get("claims") or []
    placed = _place_figures(staging, root, entries)
    if any("recipe_path" in entry for entry in entries):
        (staging / CLAIMS_FILE).write_text(
            json.dumps(exported, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return {
        "claims": len(entries),
        "citations": len(exported.get("citations") or []),
        "evidence": True,
        "figures": placed,
        "figures_missing": _figures_missing(entries, placed),
        "claims_store": "available",
    }


def _write_no_store_claims(staging: Path) -> dict:
    payload = {
        "_note": _NO_STORE_NOTE,
        "schema_version": "1.7",
        "claims_store": "unavailable",
        "claims_count": 0,
        "claims": [],
        "citations_count": 0,
        "citations": [],
    }
    (staging / CLAIMS_FILE).write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "claims": 0,
        "citations": 0,
        "evidence": False,
        "figures": [],
        "figures_missing": [],
        "claims_store": "unavailable",
    }


def _place_figures(staging: Path, root: Path, entries: list) -> list[str]:
    """Copy each in-project figure claim's source to ``figz/<figure_id><ext>``.

    A source outside the project, a symbolic link, a missing file or a
    format a reader cannot show is skipped: the claim still carries its
    state, only the image is absent (and ``figures_missing`` names it).
    """
    placed = []
    for entry in entries:
        figure_id = entry.get("figure_id")
        relative = entry.get("figure_path")
        if not figure_id or not relative or entry.get("source_file_external"):
            continue
        figure = root / relative
        if figure.suffix.lower() not in FIGURE_SUFFIXES:
            continue
        if figure.is_symlink() or not figure.is_file():
            continue
        if not figure.resolve().is_relative_to(root):
            continue
        target = staging / FIGURES_DIR / f"{figure_id}{figure.suffix.lower()}"
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(figure, target)
        placed.append(target.name)
        if recipe := _project_recipe(entry.get("metadata"), root):
            entry["recipe_path"] = recipe
    return sorted(placed)


def _project_recipe(metadata: dict | None, root: Path) -> str | None:
    """Read the author's project recipe reference for the working figure."""
    from .._exchange._relpaths import is_portable

    relative = metadata.get("recipe_path") if isinstance(metadata, dict) else None
    if not isinstance(relative, str) or "\x00" in relative or not is_portable(relative):
        return None
    try:
        target = (root / relative).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if target.is_relative_to(root) and target.is_file():
        return Path(relative).as_posix()
    return None


def _figures_missing(entries: list, placed: list[str]) -> list[str]:
    """Claim ids whose ``figure_id`` has no blob among ``placed``."""
    stems = {Path(name).stem for name in placed}
    return sorted(
        entry["claim_id"]
        for entry in entries
        if entry.get("figure_id") and entry["figure_id"] not in stems
    )


def _swap(staging: Path, out: Path) -> None:
    """Replace ``out`` with ``staging`` (the old bundle is removed after)."""
    if not out.exists():
        staging.rename(out)
        return
    retired = Path(tempfile.mkdtemp(prefix=f".{out.name}.old.", dir=out.parent))
    retired.rmdir()
    out.rename(retired)
    staging.rename(out)
    shutil.rmtree(retired, ignore_errors=True)


# EOF
