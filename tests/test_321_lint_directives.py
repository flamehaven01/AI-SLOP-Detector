"""lint_escape directive boundaries, checked against what the tools do (2026-12-03:
flake8 7.5.0, ruff 0.17.6, mypy 2.4.1 on Python 3.14; probes in
.internal/h3_3/p320/live/LIVE004.md).

- flake8 and ruff treat `# noqa` followed by text (`# noqa because ...`,
  `# noqa  # type: ignore`) as a bare noqa: everything on the line is
  suppressed. lint_escape misses it (3.19.0 and 3.20.0 alike).
- mypy honours `# type: ignore` only at the start of a comment and only as a
  whole word: `# type: ignored`, a sentence that mentions `# type: ignore`, and
  `# noqa  # type: ignore` suppress nothing. lint_escape reports them (3.19.0 on
  lines without a string; 3.20.0 on every line, since C1 reads comment tokens).

The xfail(strict) cases are the RED controls of the fix; each flips to a pass
when the directive rule matches the tool, and strict makes that flip visible.
The plain tests guard what is already right.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from slop_detector.patterns.python_lint import LintEscapePattern


def _escapes(source: str):
    issues = LintEscapePattern().check(ast.parse(source), Path("m.py"), source)
    return {(i.line, i.severity.value) for i in issues}


# What is already right (flake8 / ruff / mypy honour these).
@pytest.mark.parametrize(
    "line, severity",
    [
        ('x = "s"  # noqa', "high"),
        ('x = "s"  # noqa: E501', "low"),
        ('x: int = "s"  # type: ignore', "medium"),
        ('x: int = "s"  # type: ignore[assignment]  # why', "medium"),
        ('x: int = "s"  # type:ignore', "medium"),
        ("x = 1  # pylint: disable=invalid-name", "medium"),
    ],
)
def test_live004_a_directive_the_tool_honours_is_reported(line, severity):
    assert _escapes(line + "\n") == {(1, severity)}


# RED: a bare noqa followed by text suppresses everything (flake8, ruff).
@pytest.mark.xfail(strict=True, reason="LIVE-004 A: noqa followed by text is missed")
@pytest.mark.parametrize(
    "line",
    [
        "import os  # noqa because it is re-exported",
        'import os  # noqa - "os" is re-exported',
        "import os  # noqa  # type: ignore",
    ],
)
def test_live004_a_noqa_followed_by_text_is_a_bare_noqa(line):
    assert (1, "high") in _escapes(line + "\n")


# RED: these suppress nothing for mypy, so they are not suppressions.
@pytest.mark.xfail(strict=True, reason="LIVE-004 B/C/D: not a type: ignore for mypy")
@pytest.mark.parametrize(
    "line",
    [
        "x: int = 1.5  # type: ignored",
        'x: int = "s"  # type: ignored',
        "x: int = 1.5  # see the note about # type: ignore in the docs",
        'x: int = "s"  # see the note about # type: ignore in the docs',
    ],
)
def test_live004_text_that_is_not_a_type_ignore_is_not_reported(line):
    assert _escapes(line + "\n") == set()


@pytest.mark.xfail(strict=True, reason="LIVE-004 D: mypy ignores a type: ignore after a comment")
def test_live004_a_type_ignore_after_another_comment_is_only_the_noqa():
    # `# noqa  # type: ignore`: flake8/ruff see a bare noqa (HIGH); mypy suppresses nothing.
    assert _escapes("x: int = 1.5  # noqa  # type: ignore\n") == {(1, "high")}
