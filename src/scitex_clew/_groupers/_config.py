"""The clew config the renderers read the ``grouper`` from.

Layered like every other clew key (:mod:`scitex_clew._core._config`): the user
scope, then the project, then the nearest ``.scitex/clew`` above the working
directory. The later one wins; a ``grouper`` is taken whole, never mixed from
two files.

Schema::

    grouper:
      type: compose
      steps:
        - {type: pattern, regex: 'P\\d{2}'}
        - {type: auto}
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .._core._config import _deep_merge, _load_scope, _project_root, _user_root

CONFIG_FILENAMES = ("config.yaml", "config.yml", "config.json")


def _find_config_dir(start: Path | None = None) -> Path | None:
    cur = (start or Path.cwd()).resolve()
    for parent in [cur, *cur.parents]:
        probe = parent / ".scitex" / "clew"
        if probe.is_dir():
            for name in CONFIG_FILENAMES:
                if (probe / name).is_file():
                    return probe
    return None


def _load_dir(cfg_dir: Path) -> dict[str, Any]:
    """One scope's config; ``config.json`` counts where there is no YAML file."""
    json_path = cfg_dir / "config.json"
    has_yaml = any((cfg_dir / name).is_file() for name in CONFIG_FILENAMES[:2])
    base: dict[str, Any] = {}
    if json_path.is_file() and not has_yaml:
        text = json_path.read_text()
        base = json.loads(text) if text.strip() else {}
    return _deep_merge(base, _load_scope(cfg_dir))


def load_project_config(start: Path | None = None) -> dict[str, Any]:
    """Return the layered config dict, or ``{}`` if none found."""
    from .._db._paths import project_root_info

    if start is None:
        info = project_root_info()
        if info["via"] == "argument":  # a project named by the caller
            start = Path(info["project_root"])

    config: dict[str, Any] = {}
    seen: set[Path] = set()
    for cfg_dir in (_user_root(), _project_root(start), _find_config_dir(start)):
        if cfg_dir is None or cfg_dir.resolve() in seen:
            continue
        seen.add(cfg_dir.resolve())
        layer = _load_dir(cfg_dir)
        config = _deep_merge(config, layer)
        if "grouper" in layer:
            config["grouper"] = layer["grouper"]
    return config
