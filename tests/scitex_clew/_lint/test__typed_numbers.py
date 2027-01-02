"""STX-C001: every typed number of a script, and only what is structure passes."""

import ast

import pytest
from scitex_clew._lint._typed_numbers import find_typed_numbers

TYPED = [
    "x = 10.9",
    "ALPHA = 0.05",
    "_x = 10.9",
    "x = 0",
    "x = 1.0",
    "x = -3",
    "x = 2 + 1",
    'd = {"mean": [10.9]}',
    'd = {"n": 0}',
    'd = {"mean": 1}',
    "m, s = 10.9, 1.2",
    "x = 10.9 if ok else None",
    "x = [10.9] * n",
    "rows.append([10.9, 11.2])",
    'df["mean"] = 10.9',
    "df.loc[0] = [10.9, 3.3]",
    "stx.io.save([10.9], path)",
    "{KEY: 10.9}",
    "{k: 10.9 for k in ks}",
    "rng.normal(10.9, 1.2, n)",
    "np.full(n, 10.9)",
    "np.zeros((n, 3))",
    "round(x, 3)",
    "x * 1000",
    "if p < 0.05: pass",
    "if len(x) > 10: pass",
    "def f():\n    return 10.9",
    "def f(alpha=0.05): pass",
    "f(seed=0)",
    "f(alpha=1)",
    "x[7]",
    "x[:10]",
    "ax.plot(x, lw=0.5)",
    'float("10.9")',
    'x = "10.9"',
    'pd.read_csv(io.StringIO("mean\\n10.9"))',
    'json.loads(\'{"mean": 10.9}\')',
    'f.write(f"mean,10.9,{x}")',
    "x = 3j",
    "x = 10.9  # stx-allow",
]
STRUCTURE = [
    "x[0]",
    "x[-1]",
    "x[1:]",
    "x[:, 0]",
    "x ** 2",
    "n - 1",
    "1 / n",
    "range(1, n)",
    "enumerate(x, start=1)",
    "x.mean(axis=1)",
    "x.std(ddof=1)",
    "if len(x) > 0: pass",
    "def f():\n    return 0",
    "n = 0\nfor _ in x:\n    n += 1",
    'x = CONFIG.ANALYSIS.ALPHA',
    'print(f"{x:.3f}")',
    'name = "fig_01.png"',
    'x = d["1"]',
    "x = True",
    "x = None",
]


@pytest.mark.parametrize("text", TYPED)
def test_a_typed_number_is_found(text):
    # Arrange
    tree = ast.parse(text)
    # Act
    found = find_typed_numbers(tree)
    # Assert
    assert len(found) == 1


@pytest.mark.parametrize("text", STRUCTURE)
def test_structure_is_no_typed_number(text):
    # Arrange
    tree = ast.parse(text)
    # Act
    found = find_typed_numbers(tree)
    # Assert
    assert found == []


@pytest.fixture
def lint(tmp_path):
    """Lint ``x = 10.9`` in a project with the given linter settings."""
    linter = pytest.importorskip("scitex_dev.linter.checker")
    config = pytest.importorskip("scitex_dev.linter.config")

    def run(settings, name="scripts/a.py", text="x = 10.9\n"):
        (tmp_path / "pyproject.toml").write_text(settings)
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        issues = linter.lint_source(
            text, filepath=str(path), config=config.load_config(start_path=str(path))
        )
        return [i.rule.severity for i in issues if i.rule.id == "STX-C001"]

    return run


ON = '[tool.scitex-dev.linter.per-rule-severity]\n"STX-C001" = "error"\n'


def test_the_rule_is_off_by_itself(lint):
    # Arrange
    settings = "[tool.scitex-dev.linter]\n"
    # Act
    found = lint(settings)
    # Assert
    assert found == []


@pytest.mark.parametrize("name", ["scripts/a.py", "src/b.py", "tests/test_c.py"])
def test_a_project_switches_it_on_for_all_its_files(lint, name):
    # Arrange
    settings = ON
    # Act
    found = lint(settings, name=name)
    # Assert
    assert found == ["error"]


# EOF
