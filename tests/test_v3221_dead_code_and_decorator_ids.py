"""3.22.1: two defects that made the AI report and the snapshot refuse a project.

D-1: a statement after `raise` / `return` in an except handler was reported
twice as dead_code (the handler body was collected by the generic block walk
and again through its `try`), so the score counted it twice and the two
findings shared one id.

D-2: a finding on a decorator line of a method or function had no locator: a
decorator sits above its def, outside the def's span and outside every
statement of the enclosing scope. Two decorators with the same text in one
scope (`@computed_field  # type: ignore` on two methods) got one id. A
decorator line is now addressed by its decorated definition's path in the
enclosing scope and its index in `decorator_list`.

The duplicate-id refusal stays: it is what found both.
"""

import ast
import sys
from pathlib import Path

import pytest

from slop_detector.ai_report import build_records, render_ai_report
from slop_detector.core import SlopDetector
from slop_detector.patterns.python_complexity import DeadCodePattern
from slop_detector.report_view import build_report_view
from slop_detector.service.prove import take_snapshot


def _dead_lines(source):
    issues = DeadCodePattern().check(ast.parse(source), Path("m.py"), source)
    return sorted(i.line for i in issues)


def _project(tmp_path, text, name="m.py"):
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    path = tmp_path / "pkg" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _records(tmp_path):
    result = SlopDetector(read_only=True).analyze_project(str(tmp_path))
    return build_records(build_report_view(result))[1:]


def _rule(records, rule):
    return [r for r in records if r["rule"] == rule]


# ---------------------------------------------------------------- D-1 dead_code


def test_code_after_raise_in_an_except_handler_is_one_finding():
    src = "def f():\n    try:\n        g()\n    except Exception as e:\n        raise e\n        print(e)\n"
    assert _dead_lines(src) == [6]


def test_code_after_return_in_an_except_handler_is_one_finding():
    src = "def f():\n    try:\n        g()\n    except ValueError:\n        return 1\n        h()\n"
    assert _dead_lines(src) == [6]


def test_each_of_several_handlers_reports_its_own_dead_code_once():
    src = (
        "def f():\n"
        "    try:\n"
        "        g()\n"
        "    except ValueError:\n"
        "        return 1\n"
        "        a()\n"
        "    except KeyError:\n"
        "        raise\n"
        "        b()\n"
        "    except Exception:\n"
        "        return 2\n"
        "        c()\n"
    )
    assert _dead_lines(src) == [6, 9, 12]


def test_nested_handlers_keep_every_dead_statement_once():
    src = (
        "def f():\n"
        "    try:\n"
        "        g()\n"
        "    except Exception:\n"
        "        try:\n"
        "            h()\n"
        "        except KeyError:\n"
        "            raise\n"
        "            inner()\n"
        "        return 0\n"
        "        outer()\n"
    )
    assert _dead_lines(src) == [9, 11]


def test_try_body_else_and_finally_are_still_detected_once():
    src = (
        "def f():\n"
        "    try:\n"
        "        return 1\n"
        "        a()\n"
        "    except Exception:\n"
        "        pass\n"
        "    else:\n"
        "        return 2\n"
        "        b()\n"
        "    finally:\n"
        "        return 3\n"
        "        c()\n"
    )
    assert _dead_lines(src) == [4, 9, 12]


@pytest.mark.skipif(sys.version_info < (3, 11), reason="except* needs Python 3.11")
def test_code_after_raise_in_an_except_star_handler_is_one_finding():
    src = "def f():\n    try:\n        g()\n    except* ValueError:\n        raise\n        h()\n"
    assert _dead_lines(src) == [6]


def test_a_project_with_dead_code_in_a_handler_has_a_report_and_a_snapshot(tmp_path):
    _project(
        tmp_path,
        "def f():\n    try:\n        g()\n    except Exception as e:\n        raise e\n        print(e)\n",
    )
    assert len(_rule(_records(tmp_path), "dead_code")) == 1
    render_ai_report(SlopDetector(read_only=True).analyze_project(str(tmp_path)))
    snap = take_snapshot(tmp_path)
    assert len(_rule(snap["items"], "dead_code")) == 1


# ---------------------------------------------------- D-2 decorator identity

TWO_METHODS = """
class Scores:
    @property  # type: ignore
    def first(self):
        return 1

    @property  # type: ignore
    def second(self):
        return 2
"""


def _escape_ids(tmp_path):
    return [(r["line"], r["locator"], r["id"]) for r in _rule(_records(tmp_path), "lint_escape")]


def test_the_same_decorator_on_two_methods_gives_two_ids(tmp_path):
    _project(tmp_path, TWO_METHODS)
    found = _escape_ids(tmp_path)
    assert [line for line, _loc, _id in found] == [3, 7]
    assert len({i for _l, _loc, i in found}) == 2
    assert all(loc.endswith("/decorator_list[0]") for _l, loc, _i in found)
    render_ai_report(SlopDetector(read_only=True).analyze_project(str(tmp_path)))
    take_snapshot(tmp_path)


def test_two_identical_decorators_on_one_function_get_two_locators(tmp_path):
    _project(
        tmp_path,
        "@wrap  # type: ignore\n@wrap  # type: ignore\ndef f():\n    return 1\n",
    )
    found = _escape_ids(tmp_path)
    assert [loc for _l, loc, _i in found] == [
        "body[0]/decorator_list[0]",
        "body[0]/decorator_list[1]",
    ]
    assert len({i for _l, _loc, i in found}) == 2


def test_module_functions_with_the_same_decorator_get_two_ids(tmp_path):
    _project(
        tmp_path,
        "@wrap  # type: ignore\ndef f():\n    return 1\n\n\n@wrap  # type: ignore\ndef g():\n    return 2\n",
    )
    assert len({i for _l, _loc, i in _escape_ids(tmp_path)}) == 2


def test_class_decorators_with_the_same_text_get_two_ids(tmp_path):
    _project(
        tmp_path,
        "@wrap  # type: ignore\nclass A:\n    x = 1\n\n\n@wrap  # type: ignore\nclass B:\n    x = 2\n",
    )
    assert len({i for _l, _loc, i in _escape_ids(tmp_path)}) == 2


def test_a_line_inside_a_multiline_decorator_is_bound_to_that_decorator(tmp_path):
    _project(
        tmp_path,
        "class R:\n"
        "    @register(\n"
        "        'x',  # type: ignore\n"
        "    )\n"
        "    def a(self):\n"
        "        return 1\n"
        "\n"
        "    @register(\n"
        "        'x',  # type: ignore\n"
        "    )\n"
        "    def b(self):\n"
        "        return 2\n",
    )
    found = _escape_ids(tmp_path)
    assert [loc for _l, loc, _i in found] == [
        "body[0]/decorator_list[0]",
        "body[1]/decorator_list[0]",
    ]


def test_redeclared_names_with_the_same_decorator_get_two_ids(tmp_path):
    _project(
        tmp_path,
        "from typing import overload\n\n\n"
        "@overload  # type: ignore\ndef f(x: int) -> int: ...\n\n\n"
        "@overload  # type: ignore\ndef f(x: str) -> str: ...\n\n\n"
        "def f(x):\n    return x\n",
    )
    assert len({i for _l, _loc, i in _escape_ids(tmp_path)}) == 2


def test_blank_lines_and_comments_elsewhere_leave_decorator_ids_unchanged(tmp_path):
    _project(tmp_path, TWO_METHODS)
    before = [(loc, i) for _l, loc, i in _escape_ids(tmp_path)]
    shifted = TWO_METHODS.replace("class Scores:\n", "# a note\n\n\nclass Scores:\n    # about\n\n")
    _project(tmp_path, shifted)
    after = [(loc, i) for _l, loc, i in _escape_ids(tmp_path)]
    assert after == before
    assert _escape_ids(tmp_path) == _escape_ids(tmp_path)


def test_a_finding_on_a_statement_line_keeps_its_statement_locator(tmp_path):
    _project(
        tmp_path,
        "class S:\n    x = cast(1)  # type: ignore\n\n    @property  # type: ignore\n    def a(self):\n        return 1\n",
    )
    found = _escape_ids(tmp_path)
    assert [(line, loc) for line, loc, _i in found] == [
        (2, "body[0]"),
        (4, "body[1]/decorator_list[0]"),
    ]
