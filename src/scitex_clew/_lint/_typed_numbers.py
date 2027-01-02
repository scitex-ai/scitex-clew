"""STX-C001: no number is typed in a file of the calculation graph.

``clew verify`` follows a value from the source data through the recorded runs
to the claim. A number typed into a script enters that graph without a source:
the run is recorded, every hash fits, and the value was never computed. So where
results are verified, every number stands in ``config/*.yaml`` and is read from
``CONFIG``.

STX-S008 (scitex-session) says the same in daily work, as a warning, and leaves
out what is mostly harmless. This rule is its strict form and leaves out only
what cannot be a value of the study:

- ``0``, ``1``, ``2`` and ``-1`` as an index, a step of a count, an exponent or
  a bound (``x[0]``, ``n - 1``, ``x ** 2``, ``range(1, n)``, ``len(x) > 0``);
- an axis (``axis=1``, ``ddof=1``) and an exit code (``return 0``);
- the start of a counter that the file counts up (``n = 0`` ... ``n += 1``).

All Python files are read, helpers and tests too: a helper that holds the
number is imported in one line.

The rule is OFF until a project gives it a severity::

    [tool.scitex-dev.linter]
    waivers = false          # a comment excuses nothing (scitex-dev >= 0.77.2)

    [tool.scitex-dev.linter.per-rule-severity]
    "STX-C001" = "error"

It reads text and cannot see what a program builds while it runs
(``1 + 1 + 1``, ``len("aaaaaaaaaa")``, ``chr``). It makes the honest way the
easy one; it is no proof that no number was smuggled in.
"""

from __future__ import annotations

import ast
import re

__all__ = ["C001_SPEC", "bind_typed_number_checker", "find_typed_numbers"]

C001_SPEC = dict(
    id="STX-C001",
    severity="error",
    category="structure",
    message="A number is typed in a file of the calculation graph",
    suggestion=(
        "Put it into config/*.yaml and read it from CONFIG:\n"
        "  # config/ANALYSIS.yaml\n"
        "  ALPHA: 0.05\n\n"
        "  # script\n"
        "  alpha = CONFIG.ANALYSIS.ALPHA\n"
        "A result is never typed: it is computed from the registered source data."
    ),
    requires="",
    scope="",
)

_SMALL = (0, 1, 2, -1)
_AXIS = {"axis", "ddof", "dim", "keepdims", "level", "ndmin"}
_COUNTING = {"range", "enumerate", "islice", "expand_dims", "squeeze", "exit", "_exit"}
#: Calls that make a value of a text they are given.
_TEXT_TO_VALUE = {
    "BytesIO",
    "Decimal",
    "Fraction",
    "StringIO",
    "complex",
    "eval",
    "exec",
    "float",
    "float32",
    "float64",
    "fromhex",
    "fromstring",
    "int",
    "int64",
    "literal_eval",
    "loads",
    "safe_load",
    "sympify",
    "to_numeric",
    "write",
    "write_bytes",
    "write_text",
    "writelines",
}
_DIGIT = re.compile(r"\d")
_BARE_NUMBER = re.compile(r"\s*[-+]?(\d[\d_]*\.?\d*|\.\d+)([eE][-+]?\d+)?\s*%?\s*")


def _value(node):
    """``(number,)`` of a typed number with its sign, else ``None``."""
    sign = 1
    while isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        sign = -sign if isinstance(node.op, ast.USub) else sign
        node = node.operand
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float, complex))
        and not isinstance(node.value, bool)
    ):
        return (sign * node.value,)
    return None


def _small(node) -> bool:
    found = _value(node)
    return bool(found) and isinstance(found[0], int) and found[0] in _SMALL


def _called(func) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    return func.id if isinstance(func, ast.Name) else ""


class _Finder(ast.NodeVisitor):
    def __init__(self, tree):
        self.found = []
        self._fine = set()
        self._counted = {
            n.target.id
            for n in ast.walk(tree)
            if isinstance(n, ast.AugAssign)
            and isinstance(n.target, ast.Name)
            and isinstance(n.op, (ast.Add, ast.Sub))
        }

    def _let(self, *nodes) -> None:
        """These places may hold a small whole number."""
        for node in nodes:
            if isinstance(node, (ast.Tuple, ast.List)):
                self._let(*node.elts)
            elif isinstance(node, ast.Slice):
                self._let(node.lower, node.upper, node.step)
            elif node is not None and _small(node):
                self._fine.update(id(part) for part in ast.walk(node))

    def visit_Subscript(self, node):
        self._let(node.slice)
        self._fine.update(
            id(part)
            for part in ast.walk(node.slice)
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
        self.generic_visit(node)

    def visit_BinOp(self, node):
        # Two typed numbers are a sum that makes a third one.
        if _value(node.left) is None or _value(node.right) is None:
            self._let(node.left, node.right)
        self.generic_visit(node)

    def visit_AugAssign(self, node):
        self._let(node.value)
        self.generic_visit(node)

    def visit_Compare(self, node):
        self._let(node.left, *node.comparators)
        self.generic_visit(node)

    def visit_Return(self, node):
        self._let(node.value)
        self.generic_visit(node)

    def visit_Assign(self, node):
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if len(names) == len(node.targets) and set(names) <= self._counted:
            self._let(node.value)
        self.generic_visit(node)

    def visit_Call(self, node):
        name = _called(node.func)
        if name in _COUNTING:
            self._let(*node.args)
        for keyword in node.keywords:
            if keyword.arg in _AXIS or (name in _COUNTING and keyword.arg == "start"):
                self._let(keyword.value)
        if name in _TEXT_TO_VALUE:
            for arg in [*node.args, *(k.value for k in node.keywords)]:
                self._texts(arg)
        self.generic_visit(node)

    def _texts(self, arg) -> None:
        # The fixed parts of an f-string count; what it computes does not.
        for part in ast.walk(arg):
            if isinstance(part, ast.Constant) and isinstance(part.value, (str, bytes)):
                text = part.value
                if isinstance(text, bytes):
                    text = text.decode("latin-1")
                if _DIGIT.search(text) and id(part) not in self._fine:
                    self._fine.add(id(part))
                    self.found.append((part, repr(text)))

    def visit_FormattedValue(self, node):
        self.visit(node.value)  # ``:.3f`` is a form, no value

    def visit_Constant(self, node):
        if id(node) in self._fine:
            return
        if _value(node) is not None:
            self.found.append((node, repr(node.value)))
        elif isinstance(node.value, str) and _BARE_NUMBER.fullmatch(node.value):
            self.found.append((node, repr(node.value)))

    def visit_Dict(self, node):
        # ``"1"`` as a key is a name; its value is what counts.
        for key in node.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                self._fine.add(id(key))
        self.generic_visit(node)


def find_typed_numbers(tree: ast.AST) -> list:
    """``[(node, text), ...]`` of every typed number, one entry a line."""
    finder = _Finder(tree)
    finder.visit(tree)
    lines: dict = {}
    for node, text in sorted(
        finder.found, key=lambda f: (f[0].lineno, f[0].col_offset)
    ):
        first, texts = lines.setdefault(node.lineno, (node, []))
        if text not in texts:
            texts.append(text)
    return [
        (node, ", ".join(texts[:5]) + (", ..." if len(texts) > 5 else ""))
        for node, texts in lines.values()
    ]


def bind_typed_number_checker(C001, spi):
    """The checker class, bound to the rule and to scitex-dev's interface."""
    from dataclasses import replace

    class TypedNumberChecker(ast.NodeVisitor):
        """Emit STX-C001, one finding a line, where a project asks for it."""

        accepts_filepath = True
        category = "structure"

        def __init__(self, source_lines, config, filepath="<stdin>"):
            self.source_lines = source_lines
            self.config = config
            self.filepath = filepath
            self.issues = []

        def visit_Module(self, node):
            if C001.id not in (getattr(self.config, "per_rule_severity", None) or {}):
                return
            for found, text in find_typed_numbers(node):
                shown = text if len(text) <= 80 else text[:77] + "..."
                spi.add_issue(
                    self.issues,
                    replace(C001, message=f"{C001.message}: {shown}"),
                    found.lineno,
                    found.col_offset,
                    self.source_lines[found.lineno - 1].rstrip(),
                    self.config,
                )

    return TypedNumberChecker


# EOF
