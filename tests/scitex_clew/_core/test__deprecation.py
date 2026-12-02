#!/usr/bin/env python3
"""The 0.39.0 rename ``slice`` -> ``prune`` keeps every old name working.

Each deprecated name must (a) still resolve to the new object and (b) emit a
DeprecationWarning that names its replacement. No hard break before 1.0.0.

PA-306: no mocks. PA-307: one observable assertion per test.
"""

from __future__ import annotations

import importlib
import sys
import warnings

import pytest
import scitex_clew as clew
from scitex_clew._chain import _prune
from scitex_clew._chain._types import (
    ChainVerification,
    DAGVerification,
    VerificationStatus,
)

CliRunner = pytest.importorskip("click.testing").CliRunner


def _caught(fn):
    """``(result, [DeprecationWarning messages])`` of calling ``fn()``."""
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        result = fn()
    return result, [
        str(w.message) for w in seen if issubclass(w.category, DeprecationWarning)
    ]


# --- package attributes ------------------------------------------------------


def test_clew_slice_resolves_to_prune():
    # Arrange
    # Act
    obj, _ = _caught(lambda: clew.slice)
    # Assert
    assert obj is clew.prune


def test_clew_slice_warns_naming_prune():
    # Arrange
    # Act
    _, msgs = _caught(lambda: clew.slice)
    # Assert
    assert any("scitex_clew.prune" in m for m in msgs)


def test_provenance_slice_resolves_to_pruned_graph():
    # Arrange
    # Act
    obj, _ = _caught(lambda: clew.ProvenanceSlice)
    # Assert
    assert obj is clew.PrunedGraph


def test_provenance_slice_warns_naming_pruned_graph():
    # Arrange
    # Act
    _, msgs = _caught(lambda: clew.ProvenanceSlice)
    # Assert
    assert any("PrunedGraph" in m for m in msgs)


def test_deprecated_names_stay_out_of_all():
    # Arrange
    deprecated = {"slice", "ProvenanceSlice"}
    # Act
    leaked = deprecated & set(clew.__all__)
    # Assert
    assert leaked == set()


def test_prune_is_public():
    # Arrange
    # Act
    # Assert
    assert "prune" in clew.__all__


# --- level constant ----------------------------------------------------------


def test_level_on_path_is_level_one():
    # Arrange
    # Act
    # Assert
    assert _prune.LEVEL_ON_PATH == 1


def test_level_path_pruned_resolves_to_level_on_path():
    # Arrange
    # Act
    value, _ = _caught(lambda: _prune.LEVEL_PATH_PRUNED)
    # Assert
    assert value == _prune.LEVEL_ON_PATH


def test_level_path_pruned_warns_naming_level_on_path():
    # Arrange
    # Act
    _, msgs = _caught(lambda: _prune.LEVEL_PATH_PRUNED)
    # Assert
    assert any("LEVEL_ON_PATH" in m for m in msgs)


def test_unknown_prune_attribute_still_raises():
    # Arrange
    # Act
    call = lambda: _prune.NO_SUCH_NAME
    # Assert
    with pytest.raises(AttributeError):
        call()


# --- old module path ---------------------------------------------------------


def _import_slice_module():
    sys.modules.pop("scitex_clew._chain._slice", None)
    return importlib.import_module("scitex_clew._chain._slice")


def test_slice_module_import_warns_naming_prune_module():
    # Arrange
    # Act
    _, msgs = _caught(_import_slice_module)
    # Assert
    assert any("scitex_clew._chain._prune" in m for m in msgs)


def test_slice_module_maps_old_names_to_new_objects():
    # Arrange
    mod, _ = _caught(_import_slice_module)
    # Act
    pairs = [
        (mod.build_slice, _prune.build_pruned_graph),
        (mod.ProvenanceSlice, _prune.PrunedGraph),
        (mod.SliceEdge, _prune.PrunedEdge),
        (mod.resolve_slice_target, _prune.resolve_prune_target),
    ]
    # Assert
    assert all(old is new for old, new in pairs)


# --- result attribute --------------------------------------------------------


def _chain_result():
    return ChainVerification(
        target_file="t", runs=[], status=VerificationStatus.VERIFIED, pruned="P"
    )


def _dag_result():
    return DAGVerification(
        target_files=[],
        runs=[],
        edges=[],
        status=VerificationStatus.VERIFIED,
        topological_order=[],
        pruned="P",
    )


def test_chain_verification_slice_returns_pruned():
    # Arrange
    result = _chain_result()
    # Act
    value, _ = _caught(lambda: result.slice)
    # Assert
    assert value == "P"


def test_chain_verification_slice_warns():
    # Arrange
    result = _chain_result()
    # Act
    _, msgs = _caught(lambda: result.slice)
    # Assert
    assert any("ChainVerification.pruned" in m for m in msgs)


def test_dag_verification_slice_returns_pruned():
    # Arrange
    result = _dag_result()
    # Act
    value, _ = _caught(lambda: result.slice)
    # Assert
    assert value == "P"


# --- verify_run(slice_files=) -------------------------------------------------


def test_verify_run_rejects_both_file_filters():
    # Arrange
    from scitex_clew._chain import verify_run

    # Act
    call = lambda: verify_run("s", pruned_files={}, slice_files={})
    # Assert
    with pytest.raises(TypeError):
        _caught(call)


# --- CLI ---------------------------------------------------------------------


def test_cli_lists_prune_not_slice():
    # Arrange
    from scitex_clew._cli._main import main

    # Act
    out = CliRunner().invoke(main, ["--help"]).output
    # Assert
    assert ("prune" in out, " slice " in out) == (True, False)


def test_cli_slice_alias_forwards_arguments_to_prune(tmp_path):
    # Arrange
    from scitex_clew._cli._main import main

    target = tmp_path / "result.csv"
    target.write_text("a\n1\n")
    argv = [str(target), "--level", "0", "--json"]
    # Act
    old = CliRunner().invoke(main, ["slice", *argv]).stdout
    new = CliRunner().invoke(main, ["prune", *argv]).stdout
    # Assert
    assert (old == new, '"level": 0' in new) == (True, True)


def test_cli_dag_payload_has_new_and_deprecated_keys():
    # Arrange
    from scitex_clew._cli._verification_dag import _pruned_payload

    graph = _prune.PrunedGraph(
        targets=[],
        level=1,
        runs=[],
        run_inputs={},
        run_outputs={},
        file_hashes={},
        parents={},
    )
    # Act
    payload = _pruned_payload(graph)
    # Assert
    assert payload["pruned"] == payload["slice"]


# EOF
