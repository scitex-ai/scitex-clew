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
    # a number in a text
    'CSV = "mean\\n10.9\\n"',
    "T = '{\"mean\": 10.9}'",
    "T = '{\"n\": 11}'",
    'x = "10.9 11.2".split()',
    'rows = ["A,10.9", "B,11"]',
    'rows = "A 10\\nB 11\\n"',
    'stx.io.save("mean,10.9\\n", "a.csv")',
    'yaml.load("a: 10.9", L)',
    'ax.text(x, y, "p = 0.03")',
    'ax.set_title("r = .87")',
    'print("mean = 10.9")',
    'print(f"n = {n}, mean = 10.9")',
    'x = "<0.001"',
    'x = "0.5±0.1"',
    'x = "1e-5"',
    'x = "45 %"',
    'x = "1/3"',
    'print("Accuracy 45% correct")',
    'print(f"45% in {g}")',
    'print("n = 42 cells")',
    'd = {"10.9": name}',
    'h.write("patients: 11 of them")',
    'int("0x1f")',
    "x = b'10.9'",
    # small numbers that are values
    "def f():\n    return 2",
    "def f():\n    return 0",
    "def main():\n    return [1, 0, 2, 1, 1]",
    "n = 2\nn += x",
    "y = x * 0",
    "y = x + 2",
    "import numpy as np\nnp.sum(2)",
    "np.r_[1, 2]",
    "np.append(x, 1)",
    "np.full(n, 2)",
    "d.get(key, 1)",
    "x = [0, 1]",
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
    "def main():\n    return 0",
    "n = 0\nfor _ in x:\n    n += 1",
    'x = CONFIG.ANALYSIS.ALPHA',
    'print(f"{x:.3f}")',
    'name = "fig_01.png"',
    'x = d["1"]',
    "x = True",
    "x = None",
    # computed values, read and written
    'json.loads(p.read_text(encoding="utf-8"))',
    'h.write(x.encode("utf-8"))',
    'float(d["c3"])',
    'float(row.get("v1"))',
    'int(s.replace("sub-01", ""))',
    'h.write(f"{x:.3f}\\n")',
    'x = "%.3f" % y',
    'x = "{:.2f}".format(y)',
    # axes, shapes, places
    "x.reshape(-1)",
    "plt.subplots(nrows=1, ncols=2)",
    "fig.add_subplot(1, 2, 1)",
    "xs.pop(0)",
    "counts[k] = 0\ncounts[k] += 1",
    "re.compile(r'sub-\\d{1,2}')",
    "fig, axes = plt.subplots(1, 2)",
    "np.zeros((n, 2))",
    "x.sum(0)",
    "import numpy as np\nnp.sum(x, 0)",
    "np.concatenate([a, b], 0)",
    "def g(x, axis=0): pass",
    "m.group(1)",
    "pd.read_csv(p, index_col=0)",
    "np.arange(1, n)",
    "1.0 - p",
    # counters
    "self.n = 0\nself.n += 1",
    "total = 0.0\ntotal += v",
    "n: int = 0\nn += 1",
    "{k: 0 for k in ks}",
    "d.get(k, 0)",
    "sum(1 for x in xs if x)",
    "[0] * n",
    # texts that hold no value
    '__version__ = "1.0"',
    '"""The mean was 10.9 in the paper."""',
    'x = "scitex 1.2.3"',
    'x = "https://doi.org/10.1038/s41586-021-1"',
    'logger.info("step 1 of the analysis")',
    'x = "%Y-%m-%d %H:%M"',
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
