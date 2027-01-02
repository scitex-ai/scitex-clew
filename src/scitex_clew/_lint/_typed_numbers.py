"""STX-C001: no number is typed in a file of the calculation graph.

``clew verify`` follows a value from the source data through the recorded runs
to the claim. A number typed into a script enters that graph without a source:
the run is recorded, every hash fits, and the value was never computed. So where
results are verified, every number stands in ``config/*.yaml`` and is read from
``CONFIG``.

STX-S008 (scitex-session) says the same in daily work, as a warning, and leaves
out what is mostly harmless. This rule is its strict form. Only a small whole
number (``0``, ``1``, ``2``, ``-1``) passes, and only where it is structure:

- an index, a slice, a step or a bound (``x[0]``, ``n - 1``, ``range(1, n)``,
  ``len(x) > 0``), an exponent or a factor (``x ** 2``, ``1 / n``);
- an axis or a shape (``axis=1``, ``x.sum(0)``, ``x.reshape(-1)``,
  ``np.zeros((n, 2))``);
- a counter that starts at 0 (``n = 0`` ... ``n += 1``, ``d.get(key, 0)``);
- the exit code of ``main`` (``return 0``).

Numbers in texts count as well: ``"mean\\n10.9\\n"`` is a table in one line, and
``"p = 0.03"`` in a figure is a typed result. A form (``{x:.3f}``, ``%d``), a
version (``1.2.3``, ``v1.0``), a DOI, a file name such as ``fig_01.png`` and a
docstring are none.

All Python files are read, helpers and tests too: a helper that holds the
number is imported in one line.

The rule is OFF until a project gives it a severity::

    [tool.scitex-dev.linter]
    waivers = false          # a comment excuses nothing (scitex-dev >= 0.77.2)

    [tool.scitex-dev.linter.per-rule-severity]
    "STX-C001" = "error"

A whole number inside a sentence passes (``"found 42 genes"``): most are names
or steps. The rule reads text and cannot see what a program builds while it runs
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
_STEPS = {
    ast.Add: (1,),
    ast.Sub: (1, 2),
    ast.Mult: (1, 2, -1),
    ast.Div: (1, 2, -1),
    ast.FloorDiv: (2,),
    ast.Mod: (2,),
    ast.Pow: (1, 2, -1),
}
#: Keywords that say where or how, not how much.
_PLACES = {
    *("axis", "ddof", "dim", "level", "ndmin", "shape", "start", "stacklevel"),
    *("header", "indent", "index_col", "maxsplit", "skiprows", "nrows", "ncols"),
}
#: Calls whose positional small numbers are bounds, axes, shapes or places.
_PLACE_CALLS = {
    *("range", "arange", "enumerate", "islice", "exit", "_exit", "group"),
    *("expand_dims", "squeeze", "reshape", "view", "flatten", "transpose"),
    *("permute", "swapaxes", "moveaxis", "subplots", "clip"),
    *("add_subplot", "add_gridspec", "GridSpec"),
}
_SHAPE_CALLS = {"zeros", "ones", "empty"}  # their first argument
_LAST_IS_AXIS = {"concatenate", "stack", "diff", "sort", "argsort", "flip", "take"}
_LAST_IS_PLACE = {"round", "split", "rsplit"}
_REDUCERS = {
    *("sum", "mean", "std", "var", "min", "max", "median", "any", "all", "prod"),
    *("argmin", "argmax", "cumsum", "nansum", "nanmean", "nanstd", "nanvar"),
    *("nanmin", "nanmax", "nanmedian"),
}
_OR_ZERO = {"get", "setdefault", "pop", "next", "getattr"}
#: Calls that make a value of a text they are given.
_TEXT_TO_VALUE = {
    *("Decimal", "Fraction", "complex", "eval", "exec", "float", "float32"),
    *("float64", "fromhex", "fromstring", "int", "int64", "literal_eval"),
    *("loads", "safe_load", "sympify", "to_numeric", "StringIO", "BytesIO"),
}
_WRITES = {"write", "write_bytes", "write_text", "writelines"}

_FORM = re.compile(
    r"(?<![\d ])%(\(\w+\))?[-+ #0]*\d*(\.\d+)?[a-zA-Z%]"
    r"|\{[\w.\[\]]*(![rsa])?:([^{}]?[<>=^])?[-+ ]?#?0?\d*[,_]?(\.\d+)?[bcdeEfFgGnosxX%]\}"
    r"|(?<=[\])dDwWsS])\{\d*,?\d*\}"  # how often, in a regular expression
)
_DOI = re.compile(r"\b10\.\d{4,9}/\S+")
_TYPED = re.compile(
    r"(?<![\d.vV])(\d+\.\d+|(?<!\w)\.\d+)(?!\d|\.\d)"  # 10.9  .05
    r"|(?<![\w.])\d+[eE][-+]?\d+(?!\w)"  # 1e-5
    r"|(?<![\w.])\d+ ?%"  # 45 %
    r"|(?:^|[,\n\t;:|\[=])[ ]*[-+]?\d+[ ]*(?=$|[,\n\t;|\]}])"  # a cell: a,11
    r"|= ?[-+]?\d+(?!\w)"  # n = 42 cells
)
_ONLY_NUMBERS = re.compile(r"(?=.*\d)[\s\d.,;:+\-eE/%±<>=~]*", re.DOTALL)
_LINE_END = re.compile(r"\s\d+[ \t]*(?=\n|$)")
_WORD = re.compile(r"(?<!\w)\d+(?!\w)")
_BARE_INTEGER = re.compile(r"\d+")


def _typed_in(text: str) -> bool:
    """Whether a text holds a number that somebody typed as a value."""
    if not any(c.isdigit() for c in text):
        return False
    text = _DOI.sub("", _FORM.sub("", text))
    return bool(
        _TYPED.search(text)
        or _ONLY_NUMBERS.fullmatch(text)
        or ("\n" in text and len(_LINE_END.findall(text)) > 1)
    )


def _text_of(node):
    """The fixed text of a string node; what an f-string computes is ``\\0``."""
    if isinstance(node, ast.JoinedStr):
        return "".join(_text_of(part) or "\0" for part in node.values)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bytes):
            return node.value.decode("latin-1")
        if isinstance(node.value, str):
            return node.value
    return None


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


def _is_one_of(node, allowed=_SMALL) -> bool:
    found = _value(node) if node is not None else None
    return bool(found) and not isinstance(found[0], complex) and found[0] in allowed


def _called(func) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    return func.id if isinstance(func, ast.Name) else ""


def _name_of(target):
    """``n``, ``self.n`` or ``n[key]``, the names a counter can have; else ``None``."""
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
        return f"{target.value.id}.{target.attr}"
    if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
        return ast.unparse(target)
    return None


class _Finder(ast.NodeVisitor):
    def __init__(self, tree):
        self.found = []
        self._fine = set()
        self._inside = [""]
        self._modules = set()
        self._counted = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self._modules.update(
                    (a.asname or a.name).split(".")[0] for a in node.names
                )
            elif isinstance(node, ast.AugAssign) and isinstance(
                node.op, (ast.Add, ast.Sub)
            ):
                self._counted.add(_name_of(node.target))
        self._counted.discard(None)

    # --- what may stand ------------------------------------------------------

    def _let(self, *nodes, allowed=_SMALL) -> None:
        """These places may hold a small whole number."""
        for node in nodes:
            if isinstance(node, (ast.Tuple, ast.List)):
                self._let(*node.elts, allowed=allowed)
            elif isinstance(node, ast.Slice):
                self._let(node.lower, node.upper, node.step, allowed=allowed)
            elif _is_one_of(node, allowed):
                self._fine.update(id(part) for part in ast.walk(node))

    def _let_name(self, node) -> None:
        """``"1"`` as a key is a name; its value is what counts."""
        text = _text_of(node) if isinstance(node, ast.Constant) else None
        if text is not None and _BARE_INTEGER.fullmatch(text):
            self._fine.add(id(node))

    def visit_Subscript(self, node):
        if _called(node.value) not in ("r_", "c_"):  # np.r_[1, 2] makes an array
            self._let(node.slice)
        self._let_name(node.slice)
        self.generic_visit(node)

    def visit_Dict(self, node):
        for key in node.keys:
            self._let_name(key)
        self.generic_visit(node)

    def visit_DictComp(self, node):
        self._let(node.value, allowed=(0,))
        self.generic_visit(node)

    def visit_BinOp(self, node):
        # Two typed numbers are a sum that makes a third one.
        if _value(node.left) is None or _value(node.right) is None:
            allowed = _STEPS.get(type(node.op), ())
            self._let_one(node.left, allowed)
            self._let_one(node.right, allowed)
            if isinstance(node.op, ast.Mult):  # [0] * n
                for side in (node.left, node.right):
                    if isinstance(side, ast.List) and len(side.elts) == 1:
                        self._let(side, allowed=(0,))
        self.generic_visit(node)

    def _let_one(self, node, allowed) -> None:
        if not isinstance(node, (ast.Tuple, ast.List)):
            self._let(node, allowed=allowed)

    def visit_AugAssign(self, node):
        self._let_one(node.value, _STEPS.get(type(node.op), ()))
        self.generic_visit(node)

    def visit_Compare(self, node):
        self._let(node.left, *node.comparators)
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        given = [*node.args.posonlyargs, *node.args.args]
        pairs = [
            *zip(given[len(given) - len(node.args.defaults) :], node.args.defaults),
            *zip(node.args.kwonlyargs, node.args.kw_defaults),
        ]
        for arg, default in pairs:
            if arg.arg in _PLACES:
                self._let(default)
        self._inside.append(node.name)
        self.generic_visit(node)
        self._inside.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Return(self, node):
        if self._inside[-1] == "main":
            self._let_one(node.value, (0, 1))
        self.generic_visit(node)

    def visit_Assign(self, node):
        names = [_name_of(t) for t in node.targets]
        if names == ["__version__"]:
            return
        if set(names) <= self._counted:
            self._let_one(node.value, (0,))
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if _name_of(node.target) in self._counted:
            self._let_one(node.value, (0,))
        self.generic_visit(node)

    def visit_Call(self, node):
        name, args = _called(node.func), node.args
        method = isinstance(node.func, ast.Attribute)
        if name in _PLACE_CALLS:
            self._let(*args)
        elif name in _SHAPE_CALLS:
            self._let(*args[:1])
        elif name in _LAST_IS_AXIS or name in _LAST_IS_PLACE:
            self._let(*args[1:])
        elif name in _OR_ZERO:
            self._let(*args[1:], allowed=(0,))
            if name == "pop":
                self._let(*args[:1])  # the first or the last of a list
        elif method and name in _REDUCERS:
            # np.sum(2) is a number; x.sum(0) and np.sum(x, 0) name an axis.
            of_module = (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id in self._modules
            )
            self._let(*args[1 if of_module else 0 :][:1])
        elif name == "sum" and args and isinstance(args[0], ast.GeneratorExp):
            self._let(args[0].elt, allowed=(1,))  # a count
        for keyword in node.keywords:
            if keyword.arg in _PLACES:
                self._let(keyword.value)
        if name in _TEXT_TO_VALUE:
            self._own_texts([*args, *(k.value for k in node.keywords)], str.isdigit)
        elif name in _WRITES:
            self._own_texts(args, None)
        self.generic_visit(node)

    # --- numbers in texts ------------------------------------------------------

    def _own_texts(self, nodes, digit) -> None:
        """Any digit in the texts a call is given itself, not in what it computes.

        ``float(d["c3"])`` and ``loads(p.read_text(encoding="utf-8"))`` are
        given a computed value.
        """
        for node in nodes:
            if isinstance(node, ast.BinOp):
                self._own_texts([node.left, node.right], digit)
            elif isinstance(node, (ast.List, ast.Tuple)):
                self._own_texts(node.elts, digit)
            elif isinstance(node, (ast.Constant, ast.JoinedStr)):
                text = _text_of(node)
                if text is None:
                    continue
                text = _FORM.sub("", text)
                if any(map(digit, text)) if digit else _WORD.search(text):
                    self._add_text(node)

    def _add_text(self, node) -> None:
        if id(node) not in self._fine:
            self._fine.add(id(node))
            self.found.append((node, repr(_text_of(node).replace("\0", "{}"))))

    def visit_Expr(self, node):
        if not (isinstance(node.value, ast.Constant) and _text_of(node.value)):
            self.generic_visit(node)  # else: a docstring

    def visit_JoinedStr(self, node):
        if _typed_in(_text_of(node)):
            self._add_text(node)
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                self.visit(part)

    def visit_FormattedValue(self, node):
        self.visit(node.value)  # ``:.3f`` is a form, no value

    def visit_Constant(self, node):
        if id(node) in self._fine:
            return
        text = _text_of(node)
        if text is not None:
            if _typed_in(text):
                self._add_text(node)
        elif _value(node) is not None:
            self.found.append((node, repr(node.value)))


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
