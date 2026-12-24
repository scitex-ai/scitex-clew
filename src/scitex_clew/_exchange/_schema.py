#!/usr/bin/env python3
"""The exchange-format JSON Schemas (draft 2020-12), shipped in the wheel.

* ``evidence-bundle.schema.1.1.0.json`` —
  ``$id`` https://scitex.ai/schemas/scitex-clew/evidence-bundle/1.1.0 (current;
  ``evidence-bundle.schema.1.0.0.json`` stays shipped for 1.0.0 bundles, and
  :func:`bundle_schema_name` picks the one a bundle declares)
* ``rerun-report.schema.1.3.0.json`` —
  ``$id`` https://scitex.ai/schemas/scitex-clew/rerun-report/1.3.0 (current;
  the 1.0.0, 1.1.0 and 1.2.0 schemas stay shipped for older reports)

Validation needs ``jsonschema`` (the ``[sign]`` extra installs it with
``cryptography``); clew core stays stdlib-only, so it is imported lazily and
its absence fails loudly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = [
    "BUNDLE_SCHEMA_ID",
    "BUNDLE_SCHEMA_PATH",
    "RERUN_SCHEMA_ID",
    "RERUN_SCHEMA_PATH",
    "SchemaValidatorMissing",
    "bundle_schema_name",
    "load_schema",
    "schema_errors",
]

_HERE = Path(__file__).resolve().parent
BUNDLE_SCHEMA_PATH = _HERE / "evidence-bundle.schema.1.1.0.json"
BUNDLE_SCHEMA_1_0_PATH = _HERE / "evidence-bundle.schema.1.0.0.json"
RERUN_SCHEMA_PATH = _HERE / "rerun-report.schema.1.3.0.json"
RERUN_SCHEMA_1_2_PATH = _HERE / "rerun-report.schema.1.2.0.json"
RERUN_SCHEMA_1_1_PATH = _HERE / "rerun-report.schema.1.1.0.json"
RERUN_SCHEMA_1_0_PATH = _HERE / "rerun-report.schema.1.0.0.json"
BUNDLE_SCHEMA_ID = "https://scitex.ai/schemas/scitex-clew/evidence-bundle/1.1.0"
RERUN_SCHEMA_ID = "https://scitex.ai/schemas/scitex-clew/rerun-report/1.3.0"

_PATHS = {
    "evidence-bundle": BUNDLE_SCHEMA_PATH,
    "evidence-bundle-1.0.0": BUNDLE_SCHEMA_1_0_PATH,
    "rerun-report": RERUN_SCHEMA_PATH,
    "rerun-report-1.2.0": RERUN_SCHEMA_1_2_PATH,
    "rerun-report-1.1.0": RERUN_SCHEMA_1_1_PATH,
    "rerun-report-1.0.0": RERUN_SCHEMA_1_0_PATH,
}

VALIDATOR_HINT = (
    "validating an evidence bundle needs the 'jsonschema' package: install it "
    "with `pip install 'scitex-clew[sign]'`."
)


class SchemaValidatorMissing(RuntimeError):
    """``jsonschema`` is not installed."""


def load_schema(name: str = "evidence-bundle") -> dict:
    """A shipped schema: ``evidence-bundle`` / ``rerun-report`` (current), or
    an older one by version (``evidence-bundle-1.0.0``, ``rerun-report-1.2.0``, ``rerun-report-1.1.0``,
    ``rerun-report-1.0.0``)."""
    return json.loads(_PATHS[name].read_text(encoding="utf-8"))


def bundle_schema_name(document: Any) -> str:
    """The shipped schema a bundle declares: ``evidence-bundle-<version>`` for
    an older shipped version, else the current ``evidence-bundle``."""
    version = document.get("schema_version") if isinstance(document, dict) else None
    name = f"evidence-bundle-{version}"
    return name if name in _PATHS else "evidence-bundle"


def schema_errors(document: Any, name: str = "evidence-bundle") -> list[str]:
    """Every violation of schema ``name`` by ``document`` (``[]`` = valid)."""
    try:
        import jsonschema
    except ImportError as exc:
        raise SchemaValidatorMissing(VALIDATOR_HINT) from exc
    validator = jsonschema.Draft202012Validator(load_schema(name))
    return sorted(
        f"{'/'.join(str(p) for p in err.absolute_path) or '<root>'}: {err.message}"
        for err in validator.iter_errors(document)
    )


# EOF
