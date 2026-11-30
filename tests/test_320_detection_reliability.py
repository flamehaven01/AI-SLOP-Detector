"""3.20 detection reliability: observed false negatives and false positives.

C1. lint_escape skipped every line that held a string literal, so a real
suppression comment after a string on the same line was never reported
(`with open(path, newline="") as handle:  # type: ignore`, seen on a real
repository). Only comment tokens are matched now; text inside a string is still
not a comment, and a line that is only a comment is still not reported.
"""

from __future__ import annotations

import ast
from pathlib import Path

from slop_detector.patterns.python_lint import LintEscapePattern


def _escapes(source: str):
    issues = LintEscapePattern().check(ast.parse(source), Path("m.py"), source)
    return [(i.line, i.column, i.message) for i in issues]


def test_c1_a_suppression_after_a_string_is_reported():
    source = 'def read(path):\n    with open(path, newline="") as handle:  # type: ignore\n        return handle.read()\n'
    found = _escapes(source)
    assert [(line, msg) for line, _, msg in found] == [
        (2, "Type error suppressed with '# type: ignore'")
    ], found
    assert found[0][1] == source.splitlines()[1].index("# type")


def test_c1_bare_noqa_after_a_string_is_reported():
    found = _escapes('MESSAGE = "text"  # noqa\n')
    assert [m for _, _, m in found] == ["Bare '# noqa' suppresses ALL linter warnings on this line"]


def test_c1_the_column_is_the_comment_not_a_hash_in_the_string():
    source = 'SEP = "#"; WIDTH = 1  # pylint: disable=invalid-name\n'
    found = _escapes(source)
    assert [(c, m) for _, c, m in found] == [
        (source.index("# pylint"), "Pylint check disabled inline")
    ], found


def test_c1_text_inside_a_string_is_not_a_comment():
    source = (
        'HINT = "add # noqa to silence it"\n'
        'MARK = "# type: ignore"  # the marker text, not a suppression\n'
        "def f():\n"
        '    """Example:\n\n        x = 1  # type: ignore\n    """\n'
        "    return HINT\n"
    )
    assert _escapes(source) == []


def test_c1_a_line_that_is_only_a_comment_is_still_not_reported():
    assert _escapes("# type: ignore\nVALUE = 1\n") == []
