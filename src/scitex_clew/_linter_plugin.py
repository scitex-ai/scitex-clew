"""Lint rules of scitex-clew, found through the entry point
``scitex_dev.linter.plugins``.

- ``STX-C001``: no number is typed in a file of the calculation graph, the
  strict form of ``STX-S008`` (``_lint/_typed_numbers.py``). Off until a project
  gives it a severity.
"""


def get_plugin():
    """Return the rules of scitex-clew and their checkers."""
    from scitex_dev.linter import spi

    from ._lint._typed_numbers import C001_SPEC, bind_typed_number_checker

    C001 = spi.Rule(**C001_SPEC)
    return {
        "rules": [C001],
        "call_rules": {},
        "axes_hints": {},
        "checkers": [bind_typed_number_checker(C001, spi)],
    }


# EOF
