#!/usr/bin/env python3
"""``lint_project``: run the SciTeX linter over the project, claims in view.

Clew says that a number came from this script and this data. The linter says
whether the script follows the rules that make such a record possible. Files,
rules, severities and exclusions are the linter's own (``scitex_dev.linter``);
this module adds one thing: which file stands behind which claim.

A result that covers nothing must not read as a clean one, so whatever was not
checked is part of the report. The linter returns no finding for a file that
does not parse, and none for a notebook cell with IPython syntax.
"""

from __future__ import annotations

import ast
import json
import warnings
from pathlib import Path

from .._claim._store import with_shared_claims_store
from .._db._paths import _find_project_root, with_project_root
from ._waivers import configuration_waivers, hidden_findings

__all__ = ["lint_project"]

_CODE_SUFFIXES = (".py", ".ipynb")


@with_project_root
@with_shared_claims_store
def lint_project() -> dict:
    """Lint the project (``project_root=``, default: the one clew uses here).

    Returns
    -------
    dict
        ``ok`` is True only when the check ran, every file could be read and no
        file behind a claim has an error. ``status`` is ``checked``,
        ``incomplete`` or ``not_checked``, with the ``reason`` of the last two.
        ``behind_claims`` and ``other_files`` count ``files``, ``errors`` and
        ``warnings``; ``errors`` lists the errors behind claims with the
        ``claims`` that depend on the file. ``unreadable``, ``left_out``,
        ``claims_without_script`` and ``skipped_rules`` name what was not
        checked, and ``waived`` what the project told the linter to ignore:
        the ``# stx-allow`` comments that hide a finding (listed behind
        claims, counted elsewhere) and its configuration. A waiver is no
        error. Paths are relative to ``project_root``; ``command`` lists the
        findings of all files.
    """
    root = _find_project_root().resolve()
    report: dict = {
        "ok": False,
        "status": "not_checked",
        "reason": None,
        "project_root": str(root),
        "command": f"scitex-dev linter validate-files {root}",
        "scitex_dev": None,
        "rule_packages": {},
        **_empty_findings(),
        "unreadable": [],
        "left_out": [],
        "claims_without_script": [],
        "skipped_rules": [],
    }
    try:
        _check(root, report)
    except Exception as exc:  # noqa: BLE001 - reported as "not checked", never clean
        report.update(_empty_findings(), reason=f"{type(exc).__name__}: {_line(exc)}")
    report["ok"] = (
        report["status"] == "checked" and not report["behind_claims"]["errors"]
    )
    return report


def _empty_findings() -> dict:
    return {
        "behind_claims": {"files": 0, "errors": 0, "warnings": 0},
        "other_files": {"files": 0, "errors": 0, "warnings": 0},
        "errors": [],
        "waived": {"behind_claims": [], "other_files": 0, "configuration": {}},
    }


def _check(root: Path, report: dict) -> None:
    """Fill ``report``; anything raised here means that nothing was checked."""
    from scitex_dev.linter import __version__
    from scitex_dev.linter._collect import collect_files
    from scitex_dev.linter._health import skipped_categories
    from scitex_dev.linter.checker import lint_file
    from scitex_dev.linter.config import load_config

    report["scitex_dev"] = __version__
    report["rule_packages"] = _rule_packages()
    # The loader can warn and fall back to other settings. A clean report
    # must reflect the project's requested configuration.
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        config = load_config(start_path=str(root))
    waived = report["waived"]
    waived["configuration"] = configuration_waivers(config)
    files = collect_files(root, config=config)
    if not files:
        report["reason"] = f"no Python file or notebook to check in {root}"
        return
    behind, without_script = _files_behind_claims()
    report["claims_without_script"] = without_script

    for file in files:
        claims = behind.pop(str(file.resolve()), [])
        group = report["behind_claims" if claims else "other_files"]
        shown = _shown(file, root)
        reason, some_cells_only = _unreadable(file)
        if reason:
            report["unreadable"].append(
                {
                    "file": shown,
                    "reason": reason,
                    "some_cells_only": some_cells_only,
                    "claims": claims,
                }
            )
            if not some_cells_only:
                continue
        group["files"] += 1
        issues = lint_file(str(file), config=config)
        hidden = hidden_findings(file, issues, config)
        if claims:
            waived["behind_claims"] += [
                {"file": shown, **entry, "claims": claims} for entry in hidden
            ]
        else:
            waived["other_files"] += len(hidden)
        for issue in issues:
            if issue.rule.severity == "warning":
                group["warnings"] += 1
            elif issue.rule.severity == "error":
                group["errors"] += 1
                if claims:
                    report["errors"].append(
                        {
                            "file": shown,
                            "line": issue.line,
                            "rule": issue.rule.id,
                            "message": _line(issue.rule.message),
                            "source_line": issue.source_line.strip(),
                            "claims": claims,
                        }
                    )
    report["left_out"] = [
        {
            "file": _shown(Path(path), root),
            "reason": _why_left_out(Path(path), root),
            "claims": claims,
        }
        for path, claims in sorted(behind.items())
    ]
    report["skipped_rules"] = skipped_categories()

    # Skipped cells of a notebook that no claim rests on are listed, no more.
    unread = [
        u for u in report["unreadable"] if u["claims"] or not u["some_cells_only"]
    ]
    nothing_behind = not report["behind_claims"]["files"]
    if unread:
        report.update(
            status="incomplete", reason=f"{len(unread)} file(s) could not be read"
        )
    elif nothing_behind and (report["left_out"] or without_script):
        report.update(status="incomplete", reason="no file behind a claim was checked")
    else:
        report["status"] = "checked"


def _files_behind_claims() -> tuple[dict[str, list[str]], list[str]]:
    """``({file: [claim ids]}, [claims with no recorded script])``.

    The files are the scripts of the runs in a claim's graph (the one ``clew
    verify`` checks) and the project modules those runs loaded.
    """
    from .._chain._prune import build_pruned_graph
    from .._chain._prune_targets import _claim_lookup, _claim_seeds
    from .._claim import list_claims
    from .._db import get_db

    db = get_db()
    lookup = _claim_lookup(preload=True)
    by_seed: dict[tuple, set[str]] = {}
    behind: dict[str, list[str]] = {}
    without_script: list[str] = []
    for claim in list_claims(limit=10_000):
        try:
            seeds = _claim_seeds(claim, set(), lookup)
        except ValueError:  # rests on a claim that is not registered
            without_script.append(claim.claim_id)
            continue
        files: set[str] = set()
        for seed in seeds:
            if seed not in by_seed:
                by_seed[seed] = _code_files(build_pruned_graph([], seeds=[seed], db=db))
            files |= by_seed[seed]
        if seeds and not files:
            without_script.append(claim.claim_id)
        for file in files:
            behind.setdefault(file, []).append(claim.claim_id)
    return behind, without_script


def _code_files(graph) -> set[str]:
    scripts = {script["path"] for script in graph.scripts.values()}
    modules = {f for f in graph.files if f.lower().endswith(_CODE_SUFFIXES)}
    return {str(Path(f).resolve()) for f in scripts | modules}


def _why_left_out(path: Path, root: Path) -> str:
    if not path.is_file():
        return "no longer there"
    if path.suffix.lower() not in _CODE_SUFFIXES:
        return "not Python"
    if not path.is_relative_to(root):
        return "outside the project"
    return "excluded by the configuration of the linter"


def _unreadable(path: Path) -> tuple[str | None, bool]:
    """``(why the linter would silently skip this, only some cells of it)``."""
    try:
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() != ".ipynb":
            _parse(text, path.name)
            return None, False
        cells = [_code_of(cell) for cell in json.loads(text)["cells"]]
    except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
        return f"{type(exc).__name__}: {_line(exc)}", False
    skipped = [str(n) for n, code in enumerate(cells) if not _cell_is_read(code)]
    if skipped:
        return f"not plain Python in cell {', '.join(skipped)}", True
    return None, False


def _code_of(cell: dict) -> str:
    source = cell.get("source", "") if cell["cell_type"] == "code" else ""
    return "".join(source)


def _cell_is_read(code: str) -> bool:
    """False when a cell holds code that the linter skips.

    A cell of nothing but ``%matplotlib inline`` or ``!pip list`` has no Python
    to check; one that mixes such a line with Python is skipped as a whole.
    """
    try:
        _parse(code)
    except (SyntaxError, ValueError):
        lines = [line.strip() for line in code.splitlines()]
        return all(x[:1] in ("", "#", "!", "%") for x in lines) and "%%" not in code
    return True


def _parse(source: str, name: str = "cell") -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ast.parse(source, filename=name)


def _rule_packages() -> dict[str, str]:
    from importlib.metadata import entry_points

    points = entry_points(group="scitex_dev.linter.plugins")
    found = {p.dist.name: p.dist.version for p in points if p.dist is not None}
    return dict(sorted(found.items()))


def _shown(path: Path, root: Path) -> str:
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def _line(text) -> str:
    return " ".join(str(text).split())


# EOF
