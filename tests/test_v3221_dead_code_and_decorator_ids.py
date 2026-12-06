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

D-2R: equal findings on different lines with the same text inside one
statement or decorator shared its address and so one id; they now carry their
order inside it (`#1`, `#2`), and only they do.

The duplicate-id refusal stays: it is what found them.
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


# ------------------------------- D-2R equal lines inside one statement or decorator

REPEATED_IN_DECORATOR = (
    "def register(*a):\n    return lambda f: f\n\n\n"
    "@register(\n"
    '    "x",  # type: ignore\n'
    '    "x",  # type: ignore\n'
    ")\n"
    "def example():\n    return 1\n"
)
REPEATED_IN_STATEMENT = (
    "def f(*a):\n    return a\n\n\n"
    "value = f(\n"
    '    "x",  # type: ignore\n'
    '    "x",  # type: ignore\n'
    ")\n"
)


@pytest.mark.parametrize(
    "source, locators",
    [
        (REPEATED_IN_DECORATOR, ["body[1]/decorator_list[0]#1", "body[1]/decorator_list[0]#2"]),
        (REPEATED_IN_STATEMENT, ["body[1]#1", "body[1]#2"]),
    ],
)
def test_equal_lines_inside_one_decorator_or_statement_get_their_order(tmp_path, source, locators):
    _project(tmp_path, source)
    found = _escape_ids(tmp_path)
    assert [loc for _l, loc, _i in found] == locators
    assert len({i for _l, _loc, i in found}) == 2
    render_ai_report(SlopDetector(read_only=True).analyze_project(str(tmp_path)))
    take_snapshot(tmp_path)


def test_order_is_added_only_where_findings_would_share_an_id():
    from slop_detector.finding_identity import _tell_apart_lines

    class F:
        def __init__(self, line, locator, fingerprint="t", pattern_id="lint_escape"):
            self.line, self.locator, self.fingerprint = line, locator, fingerprint
            self.pattern_id, self.symbol, self.subject = pattern_id, "<module>", None

    alone = F(3, "body[0]")
    other_text = F(4, "body[0]", fingerprint="u")
    other_rule = F(5, "body[0]", pattern_id="dead_code")
    same_line = [F(9, "body[2]"), F(9, "body[2]")]
    findings = [alone, other_text, other_rule] + same_line
    _tell_apart_lines(findings)
    assert [f.locator for f in findings] == ["body[0]", "body[0]", "body[0]", "body[2]", "body[2]"]


def test_semantic_findings_are_told_apart_by_their_own_fields():
    from slop_detector.finding_identity import _tell_apart_lines
    from slop_detector.semantic import SemanticFinding

    def finding(line, inputs):
        return SemanticFinding(
            function="f",
            kind="ignored_input",
            line=line,
            inputs=inputs,
            fingerprint="t",
            locator="body[0]",
        )

    equal = [finding(4, ["a"]), finding(5, ["a"])]
    other_input = [finding(7, ["a"]), finding(8, ["b"])]
    _tell_apart_lines(equal)
    _tell_apart_lines(other_input)
    assert [f.locator for f in equal] == ["body[0]#1", "body[0]#2"]
    assert [f.locator for f in other_input] == ["body[0]", "body[0]"]


def test_a_module_with_semantic_findings_is_analyzed():
    root = Path(__file__).resolve().parents[1] / "examples" / "demo_project" / "orders" / "store.py"
    result = SlopDetector(read_only=True).analyze_file(str(root))
    assert result.semantic_findings
    assert not result.pattern_errors


# ------------------------- prove when copies are told apart only by their order

THREE_EQUAL = (
    "def f(*a):\n    return a\n\n\n"
    "value = f(\n"
    '    "x",  # type: ignore\n'
    '    "x",  # type: ignore\n'
    '    "x",  # type: ignore\n'
    ")\n"
)


def _prove_states(tmp_path, after_text):
    from slop_detector.service.prove import prove

    path = _project(tmp_path, THREE_EQUAL)
    before = tmp_path / "before.json"
    before.write_text(__import__("json").dumps(take_snapshot(tmp_path)), encoding="utf-8")
    path.write_text(after_text, encoding="utf-8")
    receipt = prove(tmp_path, before)
    return sorted(i["state"] for i in receipt["items"] if i["rule"] == "lint_escape")


@pytest.mark.parametrize("removed", [0, 1, 2])
def test_one_of_three_equal_copies_removed_is_never_a_fix_of_a_named_copy(tmp_path, removed):
    lines = THREE_EQUAL.splitlines(keepends=True)
    lines[5 + removed] = '    "x",\n'
    states = _prove_states(tmp_path, "".join(lines))
    assert "FIXED_CANDIDATE" not in states
    assert "HOLD" in states


def test_every_equal_copy_removed_is_a_fix_candidate(tmp_path):
    states = _prove_states(tmp_path, THREE_EQUAL.replace("  # type: ignore", ""))
    assert states == ["FIXED_CANDIDATE"] * 3
