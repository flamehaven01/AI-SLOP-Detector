"""LDR reads statements, not the text of a line (3.25.0).

The formula and the thresholds are the same; what changed is which lines are empty. Each
group holds what was counted wrongly and, beside it, what must stay as it was.
"""

from __future__ import annotations

import ast

import pytest

from slop_detector.config import Config
from slop_detector.metrics.ldr import LDRCalculator, is_empty_function


def _counts(code, name="m.py"):
    result = LDRCalculator(Config()).calculate(name, code, ast.parse(code))
    return result.total_lines, result.empty_lines


def _empty(code):
    return is_empty_function(ast.parse(code).body[0])


# -- L1. text that looks like a placeholder ------------------------------------------------


@pytest.mark.parametrize(
    "code, lines",
    [
        ('TEXT = """\npass\n...\nraise NotImplementedError\n"""\n', 5),
        ("from typing import Tuple\n\nT = Tuple[\n    int,\n    ...\n]\n", 5),
        ("raise NotImplementedErrors\n", 1),  # another name
    ],
)
def test_a_line_that_only_looks_like_a_placeholder_is_code(code, lines):
    assert _counts(code) == (lines, 0)


@pytest.mark.parametrize("stub", ["pass", "...", "raise NotImplementedError"])
def test_a_placeholder_is_still_empty(stub):
    assert _counts(f"def f(x):\n    if x:\n        {stub}\n    return x\n") == (4, 1)


# -- L2. a comment beside a placeholder ----------------------------------------------------


@pytest.mark.parametrize("stub", ["pass", "...", "raise NotImplementedError", "pass;"])
@pytest.mark.parametrize("comment", ["", "  # why", "  # noqa: S110"])
def test_a_comment_does_not_change_the_count(stub, comment):
    code = f"def f(x):\n    if x:\n        {stub}{comment}\n    return x\n"
    assert _counts(code) == (4, 1)


@pytest.mark.parametrize(
    "line",
    [
        "if x: pass",
        "if x: ...",
        "if x: raise NotImplementedError",
        "pass; g(x)",
        'raise NotImplementedError("\uc544\uc9c1\uc544\uc9c1\uc544\uc9c1"); g(x)',
    ],
)
def test_a_placeholder_that_shares_its_line_with_code_is_code(line):
    assert _counts(f"def f(x):\n    {line}\n    return x\n") == (3, 0)


# -- L3. a raise over several lines --------------------------------------------------------


@pytest.mark.parametrize(
    "stmt, rows",
    [
        ('raise NotImplementedError(\n            "later"\n        )', 3),
        ('raise NotImplementedError(\n            "later"\n        )  # why', 3),
        ('raise NotImplementedError("\uc544\uc9c1")', 1),
        ('raise NotImplementedError("x") from None', 1),
    ],
)
def test_the_whole_raise_is_empty(stmt, rows):
    code = f"def f(x):\n    if x:\n        {stmt}\n    return x\n"
    assert _counts(code) == (3 + rows, rows)


@pytest.mark.parametrize("name", ["ValueError", "errors.NotImplementedError", "NotImplemented"])
def test_another_raise_is_code(name):
    code = (
        f'def f(x):\n    if x:\n        raise {name}(\n            "no"\n        )\n    return x\n'
    )
    assert _counts(code) == (6, 0)


# -- L4. None by way of a name -------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "x = None\n    return x",
        "x: int = None\n    return x",
        '"""Doc."""\n    x = None\n    return x',
    ],
)
def test_returning_a_name_that_was_just_set_to_none_is_empty(body):
    assert _empty(f"def f():\n    {body}\n")


@pytest.mark.parametrize(
    "body",
    [
        "x = None\n    y = 1\n    return x",
        "x = None\n    return y",
        "x = 0\n    return x",
        "x = y = None\n    return x",
        "x.a = None\n    return x",
        "x = None",
        "x: int\n    return x",
        "x = None\n    return g(x)",
        "global x\n    x = None\n    return x",
    ],
)
def test_any_other_body_is_not(body):
    assert not _empty(f"def f():\n    {body}\n")
