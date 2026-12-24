"""An author who names a wrong source is told which mistake it is."""

import pytest
import scitex_clew as clew
from scitex_clew._db import get_db


@pytest.fixture
def recorded(tmp_path):
    """One run that saved age.json beside its script."""
    out = tmp_path / "scripts" / "age_out" / "age.json"
    out.parent.mkdir(parents=True)
    out.write_text('{"mean": 47.5}')
    db = get_db()
    db.add_run("sess-age", str(tmp_path / "scripts" / "age.py"))
    db.add_file_hash("sess-age", str(out), "deadbeef", role="output")
    return out


def _warning(tmp_path, source):
    with pytest.warns(RuntimeWarning) as caught:
        clew.add_claim(
            file_path=str(tmp_path / "paper.tex"),
            claim_type="value",
            claim_value="47.5",
            source_file=str(source),
        )
    return " ".join(str(w.message) for w in caught)


def test_a_missing_file_is_called_missing(recorded, tmp_path):
    # Arrange
    wrong = tmp_path / "results" / "age.json"
    # Act
    said = _warning(tmp_path, wrong)
    # Assert
    assert "does not exist" in said


def test_the_recorded_file_of_that_name_is_offered(recorded, tmp_path):
    # Arrange
    wrong = tmp_path / "results" / "age.json"
    # Act
    said = _warning(tmp_path, wrong)
    # Assert
    assert str(recorded) in said


def test_no_file_is_offered_when_none_has_that_name(recorded, tmp_path):
    # Arrange
    wrong = tmp_path / "results" / "height.json"
    # Act
    said = _warning(tmp_path, wrong)
    # Assert
    assert "Recorded files" not in said


def test_a_file_written_by_hand_is_not_called_missing(tmp_path):
    # Arrange
    typed = tmp_path / "typed.json"
    typed.write_text('{"mean": 47.5}')
    # Act
    said = _warning(tmp_path, typed)
    # Assert
    assert "does not exist" not in said
