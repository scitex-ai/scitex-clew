#!/usr/bin/env python3
"""``source-version.json``: which version of the sources a Live Paper shows.

A SciTeX Hub project is a git repository, so the version of the sources an
article was built from is a commit. When the project is in a git work tree,
the bundle carries one small JSON file a reader can show as

    この記事は 2026-12-17 版（コミット abc1234、2026-12-17 01:38）の資料から作成

with a link to that commit and to the history before it, when the
repository has a web address (the ``origin`` remote, or the
``repository_url`` the host passes). The file is absent outside git; the
rest of the bundle never depends on it.

Fields (``scitex-clew.source-version`` 1.0.0): ``vcs``, ``commit``,
``short``, ``committed_at``, ``branch``, ``dirty`` (a tracked file differed
from the commit when the bundle was built), ``uncommitted_sources`` (claim
source files, relative to the project, that differed from the commit or
were never committed), ``repository_url`` / ``commit_url`` /
``history_url`` (None without a web address) and ``summary`` (``ja`` /
``en`` sentences ready to show; they tell a changed claim source from a
change to any other tracked file, such as a recompiled PDF).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

__all__ = ["SOURCE_VERSION_FILE", "SOURCE_VERSION_SCHEMA", "write_source_version"]

SOURCE_VERSION_FILE = "source-version.json"
SOURCE_VERSION_SCHEMA = "scitex-clew.source-version"
SOURCE_VERSION_VERSION = "1.0.0"


def _when(committed_at: str | None) -> tuple[str | None, str | None]:
    """``(date, "date HH:MM")`` in the commit's own time zone."""
    if not committed_at:
        return None, None
    try:
        moment = datetime.fromisoformat(committed_at)
    except ValueError:
        return None, None
    return moment.strftime("%Y-%m-%d"), moment.strftime("%Y-%m-%d %H:%M")


def _summary(version: dict) -> dict:
    date, stamp = _when(version.get("committed_at"))
    short = version["short"]
    if date:
        ja = f"この記事は {date} 版（コミット {short}、{stamp}）の資料から作成"
        en = (
            f"This article was built from the {date} version of the sources "
            f"(commit {short}, {stamp})"
        )
    else:
        ja = f"この記事はコミット {short} の資料から作成"
        en = f"This article was built from the sources at commit {short}"
    if version.get("uncommitted_sources"):
        ja += "（未コミットの変更を含む）"
        en += ", including uncommitted changes"
    elif version.get("dirty"):
        # Only the claims' source files are compared one by one, so this says
        # nothing about what the other changed files are.
        ja += "（数値の元資料はコミットのまま。ほかのファイルに未コミットの変更あり）"
        en += (
            "; the source files of the claims are as committed, "
            "other files have uncommitted changes"
        )
    return {"ja": ja, "en": en + "."}


def _uncommitted(root: Path, repo_root: str, entries: list) -> list[str]:
    from .._git._probe import file_states

    sources = []
    for entry in entries:
        relative = entry.get("source_file")
        if relative and not entry.get("source_file_external"):
            sources.append(str(root / relative))
    states = file_states(sources, repo_root)
    base = Path(repo_root)
    out = []
    for rel, state in states.items():
        if state["state"] != "clean":
            try:
                out.append((base / rel).relative_to(root).as_posix())
            except ValueError:
                out.append(rel)
    return sorted(out)


def source_version(root: Path, entries: list, repository_url: str | None = None) -> dict | None:
    """The source-version record for a project, or None outside git."""
    from .._git._links import web_links
    from .._git._probe import repo_state
    from .._git._record import describe

    state = repo_state(root)
    version = describe(state)
    if version is None:
        return None
    if repository_url:
        version.update(web_links(repository_url, version["commit"], start=root))
    version["uncommitted_sources"] = _uncommitted(root, state["root"], entries)
    version["summary"] = _summary(version)
    return {
        "schema": SOURCE_VERSION_SCHEMA,
        "schema_version": SOURCE_VERSION_VERSION,
        **version,
    }


def write_source_version(
    staging: Path, root: Path, entries: list, repository_url: str | None = None
) -> dict | None:
    """Write ``source-version.json`` into a Live Paper bundle directory.

    Records which commit of the project's sources the article was built
    from. :func:`scitex_clew.export_live_paper_bundle` calls this itself;
    call it directly when an app assembles its own bundle. Never raises:
    a version note must not break a bundle, so any failure (no git, an
    unreadable repository) returns None and writes nothing.

    Parameters
    ----------
    staging : Path
        The bundle directory being written (must exist).
        ``source-version.json`` is written directly inside it.
    root : Path
        The project root. It must be inside a git work tree for a file to
        be written.
    entries : list of dict
        The claim entries the bundle shows (``claims.json``'s ``claims``).
        Each entry's ``source_file`` (relative to ``root``) is checked
        against the commit; entries with ``source_file_external`` set or
        no ``source_file`` are skipped. Pass ``[]`` for no claims.
    repository_url : str, optional
        The repository's web address (e.g. a Hub/Gitea, GitHub or GitLab
        URL). With it, ``commit_url`` / ``history_url`` are filled; without
        it they come from the ``origin`` remote when that is a web-shaped
        URL, else None.

    Returns
    -------
    dict or None
        The record written (``scitex-clew.source-version`` 1.0.0):
        ``schema``, ``schema_version``, ``vcs``, ``commit``, ``short``,
        ``committed_at``, ``branch``, ``dirty``, ``uncommitted_sources``,
        ``repository_url``, ``commit_url``, ``history_url`` and
        ``summary`` (``{"ja", "en"}`` sentences ready to show). None when
        nothing was written (outside git, or the probe failed).

    Examples
    --------
    >>> import scitex_clew as clew
    >>> v = clew.write_source_version(bundle_dir, project_root, entries)
    >>> v["summary"]["en"] if v else "not in git"  # doctest: +SKIP
    """
    try:
        version = source_version(root, entries, repository_url)
    except Exception:  # noqa: BLE001 - a version note never breaks a bundle
        return None
    if version is None:
        return None
    (staging / SOURCE_VERSION_FILE).write_text(
        json.dumps(version, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return version


# EOF
