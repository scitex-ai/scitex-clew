#!/usr/bin/env python3
"""What a project told the linter to ignore: ``# stx-allow`` and configuration.

The linter does not say which findings a comment hid. It is asked twice
instead, the second time over the same text with the marker blotted out: what
only the second answer holds was hidden. So its own reading of the comments
decides, for a line, a whole file, or a comment that names no rule.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

__all__ = ["configuration_waivers", "hidden_findings"]

_MARKER = "stx-allow"
_BLOT = "stx-......"[: len(_MARKER)]  # same length: lines and columns stay
#: The marker and the rule ids after it; what follows is the author's reason.
_MARKER_AND_IDS = re.compile(
    r"^.*?#\s*stx-allow\b\s*:?\s*(?:[A-Z][A-Z0-9]*-[A-Z0-9-]+[\s,]*)*"
)


class _Blotted:
    """A file as the linter would see it without the markers."""

    def __init__(self, path: Path):
        self._path = path

    def __str__(self) -> str:
        return str(self._path)

    def read_text(self, encoding: str = "utf-8") -> str:
        return self._path.read_text(encoding=encoding).replace(_MARKER, _BLOT)


def hidden_findings(path: Path, issues: list, config) -> list[dict]:
    """The comments in ``path`` that hide a finding; ``issues`` are the visible ones.

    One entry per comment and rule: ``line``, ``rule``, ``severity``,
    ``findings`` (how many it hides), ``whole_file`` and ``reason`` (``None``
    when the comment gives none).
    """
    from scitex_dev.linter._exemptions import file_exemptions
    from scitex_dev.linter._ipynb import lint_ipynb
    from scitex_dev.linter.checker import lint_source

    if _MARKER not in path.read_text(encoding="utf-8"):
        return []
    blotted = _Blotted(path)
    if path.suffix.lower() == ".ipynb":
        found = lint_ipynb(blotted, config=config)
    else:
        found = lint_source(blotted.read_text(), filepath=str(path), config=config)
    visible = Counter(_key(issue) for issue in issues)
    whole_file = {
        rule: exemption
        for exemption in file_exemptions(path)
        for rule in exemption.rule_ids
    }
    entries: dict[tuple, dict] = {}
    for issue in found:
        if visible[_key(issue)]:
            visible[_key(issue)] -= 1
            continue
        rule = issue.rule.id
        exemption = whole_file.get(rule)
        line = exemption.line if exemption else issue.line
        code = issue.source_line.replace(_BLOT, _MARKER)
        entry = entries.setdefault(
            (line, rule, "" if exemption else code),
            {
                "line": line,
                "rule": rule,
                "severity": issue.rule.severity,
                "findings": 0,
                "whole_file": exemption is not None,
                "reason": exemption.reason if exemption else _reason(code),
            },
        )
        entry["findings"] += 1
    return sorted(entries.values(), key=lambda e: (e["line"], e["rule"]))


def _key(issue) -> tuple:
    code = issue.source_line.replace(_MARKER, _BLOT).rstrip()
    return issue.rule.id, issue.line, issue.col, code


def _reason(code: str) -> str | None:
    """The author's words after the rule ids: ``(reason: WHY)`` or plain text."""
    match = _MARKER_AND_IDS.match(code)
    if match is None:
        return None
    text = code[match.end() :].strip().strip("()").strip(" -—:")
    return re.sub(r"^reason\s*:\s*", "", text) or None


def configuration_waivers(config) -> dict:
    """Rules switched off or lowered, and paths taken out, by the configuration."""
    from scitex_dev.linter import list_rules
    from scitex_dev.linter.config import LinterConfig
    from scitex_dev.linter.rules import SEVERITY_ORDER

    default = LinterConfig()
    rules = list_rules()
    lowered = []
    for rule in rules:
        floor = config.category_severity_override.get(rule.category, rule.severity)
        used = config.per_rule_severity.get(rule.id, floor)
        expected = max(floor, rule.severity, key=SEVERITY_ORDER.__getitem__)
        if SEVERITY_ORDER[used] < SEVERITY_ORDER[expected]:
            lowered.append(rule.id)
    off = {rule.id for rule in rules} & set(config.disable)
    return {
        "rules_off": sorted(off),
        "rules_lowered": sorted(set(lowered) - off),
        "excluded": sorted(set(config.exclude_dirs) - set(default.exclude_dirs)),
        "not_scripts": sorted(
            {*config.library_dirs, *config.library_patterns}
            - {*default.library_dirs, *default.library_patterns}
        ),
    }


# EOF
