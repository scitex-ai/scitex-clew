"""A small research project on disk, with one recorded run behind one claim."""

from __future__ import annotations

import os

import pytest
import scitex_clew as clew
from scitex_clew._tracker import SessionTracker

CLEAN = '''"""Count the rows."""

import scitex as stx


@stx.session
def main(
    CONFIG=stx.session.INJECTED,
    COLORS=stx.session.INJECTED,
    logger=stx.session.INJECTED,
    plt=stx.session.INJECTED,
    rngg=stx.session.INJECTED,
):
    return 0


if __name__ == "__main__":
    main()
'''
#: Raw file access: an error in a research project.
ERROR = CLEAN.replace("return 0", 'open("rows.txt").close()\n    return 0')
#: A hard-coded analysis parameter: a warning in a research project.
WARNING = CLEAN.replace("return 0", "threshold = 0.05\n    return 0")


class Project:
    """Writes files, records the run of one script and registers its claim."""

    def __init__(self, root):
        self.root = root
        self.write(".scitex/dev/config.yaml", "project-type: research\n")
        self.write("pyproject.toml", "")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def claim(self, script, claim_id="count", loaded=()):
        """A claim whose value a recorded run of ``script`` wrote.

        ``loaded`` are the project modules that the run imported.
        """
        out = self.write(f"{claim_id}.json", '{"n": 3}')
        with clew.project_root(self.root):
            tracker = SessionTracker(
                f"S-{claim_id}", script_path=str(self.root / script)
            )
            for module in loaded:
                tracker.record_input(module)
            tracker.record_output(out)
            tracker.finalize()
            clew.add_claim(
                file_path=str(self.root / "paper.tex"),
                claim_type="value",
                claim_id=claim_id,
                claim_value="3",
                source_file=str(out),
                source_keys={"pointer": "/n"},
            )

    def lint(self):
        return clew.lint_project(project_root=self.root)


@pytest.fixture
def project(tmp_path):
    previous = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    root = tmp_path / "study"
    root.mkdir()
    yield Project(root)
    if previous is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = previous
