"""LDR reads statements, not the text of a line (3.25.0).

The formula and the thresholds are the same; what changed is which lines are empty. Each
group holds what was counted wrongly and, beside it, what must stay as it was.
"""

from __future__ import annotations

import ast

import pytest

from slop_detector.config import Config
from slop_detector.core import SlopDetector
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


@pytest.mark.parametrize("stub", ["pass", "..."])
def test_a_placeholder_is_still_empty(stub):
    assert _counts(f"def f(x):\n    if x:\n        {stub}\n    return x\n") == (4, 1)


def test_a_function_that_only_raises_not_implemented_is_still_empty():
    assert _counts("def f(x):\n    raise NotImplementedError\n") == (2, 1)


# -- L2. a comment beside a placeholder ----------------------------------------------------


@pytest.mark.parametrize("stub", ["pass", "...", "pass;"])
@pytest.mark.parametrize("comment", ["", "  # why", "  # noqa: S110"])
def test_a_comment_does_not_change_the_count(stub, comment):
    code = f"def f(x):\n    if x:\n        {stub}{comment}\n    return x\n"
    assert _counts(code) == (4, 1)


@pytest.mark.parametrize("comment", ["", "  # why", "  # noqa: S110"])
def test_a_comment_beside_the_raise_does_not_either(comment):
    assert _counts(f"def f(x):\n    raise NotImplementedError{comment}\n") == (2, 1)


@pytest.mark.parametrize(
    "line",
    [
        "if x: pass",
        "if x: ...",
        "pass; g(x)",
        'raise NotImplementedError("\uc544\uc9c1\uc544\uc9c1\uc544\uc9c1"); g(x)',
    ],
)
def test_a_placeholder_that_shares_its_line_with_code_is_code(line):
    assert _counts(f"def f(x):\n    {line}\n    return x\n") == (3, 0)


@pytest.mark.parametrize(
    "line",
    [
        "pass; pass",
        "...; ...",
        "pass; ...",
        "...;pass;",
        "pass; pass  # why",
        "pass \\\n",
        "pass; \\\n        ...",
    ],
)
def test_a_line_of_nothing_but_placeholders_is_empty(line):
    rows = 2 if line.endswith("...") and "\\" in line else 1
    assert _counts(f"def f(x):\n    if x:\n        {line}\n    return x\n") == (3 + rows, rows)


@pytest.mark.parametrize("line", ["pass; g(x)", "g(x); pass", "pass; x = ...", "...; g(x); ..."])
def test_a_placeholder_beside_other_code_is_code(line):
    assert _counts(f"def f(x):\n    if x:\n        {line}\n    return x\n") == (4, 0)


@pytest.mark.parametrize("line", ["pass; " * 400 + "pass", "pass; " * 400 + "g(x)"])
def test_a_line_is_read_once_however_many_statements_it_holds(line, monkeypatch):
    """The work grows with the length of the line, not with its square."""
    from slop_detector.metrics import ldr

    read = []
    whole = ldr._no_code
    monkeypatch.setattr(ldr, "_no_code", lambda *a: read.append(1) or whole(*a))
    empty = _counts(line + "\n")[1]
    assert (len(read), empty) == (1, 0 if "g(x)" in line else 1)


@pytest.mark.parametrize(
    "line, empty",
    [
        ("pass; ...; g(x)", 0),
        ("g(x); pass; ...", 0),
        ("pass; x = 1; pass", 0),
        ("pass; \u00e9 = 3", 0),
        ("\u00e9 = 3; pass", 0),
        ("pass; x = 'pass'; ...", 0),
        ("pass; ...; pass  # \u00e9 = 3", 1),
        ("pass;pass;...;", 1),
    ],
)
def test_a_line_is_empty_only_when_every_statement_is(line, empty):
    assert _counts(f"if x:\n    {line}\n") == (2, empty)


def test_a_raise_that_starts_beside_its_def_is_no_line_of_its_own():
    code = "def f(): raise NotImplementedError(\n    'later'\n)\n"
    assert _counts(code)[1] == 0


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
    assert _counts(f"def f(x):\n    {stmt}\n") == (1 + rows, rows)


@pytest.mark.parametrize(
    "before",
    ['"""Doc."""', "pass", 'print("later", x)', 'logger.info("later: %s", x)', "print(len(x))"],
)
def test_a_log_line_in_front_does_not_make_it_code(before):
    """The rule `not_implemented` reads these as placeholders too."""
    code = f"def f(x):\n    {before}\n    raise NotImplementedError(\n        'later'\n    )\n"
    total, empty = _counts(code)
    assert empty == 3 + (before == "pass")


# -- L5. a raise that refuses one case -----------------------------------------------------

MESSAGE = '(\n            "only the native backend"\n        )'


@pytest.mark.parametrize("call", ["", "()", MESSAGE])
@pytest.mark.parametrize(
    "code",
    [
        "def f(x):\n    if x:\n        raise NotImplementedError%s\n    return x\n",
        "def f(x):\n    if x:\n        return x\n    else:\n        raise NotImplementedError%s\n",
        "def f(x):\n    if x:\n        return x\n    raise NotImplementedError%s\n",
        "def f(x):\n    y = g(x)\n    raise NotImplementedError%s\n",
        "def f(x):\n    try:\n        g(x)\n    except E:\n        raise NotImplementedError%s\n",
        "if g():\n    raise NotImplementedError%s\n",
    ],
)
def test_a_raise_that_refuses_one_case_is_code(code, call):
    """The function works; the raise says what it does not support."""
    code = code % call
    assert _counts(code) == (len(code.splitlines()), 0)


@pytest.mark.parametrize("head", ["", '"""Doc."""\n', "# note\n"])
def test_a_module_that_only_raises_is_a_placeholder(head):
    total, empty = _counts(head + "raise NotImplementedError('x')\n")
    assert (total, empty) == (1, 1)
    assert _counts(head + "x = 1\nraise NotImplementedError('x')\n") == (2, 0)


def test_ldr_and_the_rule_agree_on_which_raise_is_a_placeholder(tmp_path):
    stub = "def f(x):\n    raise NotImplementedError\n"
    guard = "def g(x):\n    if x > 1:\n        raise NotImplementedError\n    return x\n"
    for code, found in ((stub, True), (guard, False)):
        result = SlopDetector().analyze_code_string(code, filename="m.py")
        assert ("not_implemented" in {i.pattern_id for i in result.pattern_issues}) is found
        assert (_counts(code)[1] > 0) is found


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


# -- L6. a base name does not excuse an empty body -----------------------------------------


def _class_file(base, body):
    methods = "".join(f"    def m{i}(self, x):\n        {body}\n\n" for i in range(8))
    return f"from abc import ABC\n\nfrom q import Base\n\n\nclass Loader({base}):\n{methods}"


def _scan(tmp_path, code, config=None):
    path = tmp_path / "m.py"
    path.write_text(code, encoding="utf-8")
    settings = None
    if config:
        settings = tmp_path / "c.yaml"
        settings.write_text(config, encoding="utf-8")
    return SlopDetector(config_path=str(settings) if settings else None).analyze_file(str(path))


def test_empty_methods_weigh_the_same_whatever_the_base(tmp_path):
    abc, plain = (_scan(tmp_path, _class_file(base, "pass")) for base in ("ABC", "Base"))
    assert abc.ldr.ldr_score == plain.ldr.ldr_score < 0.3
    assert abc.deficit_breakdown["ldr_penalty"] > 0
    assert any("Logic density" in w for w in abc.warnings)


@pytest.mark.parametrize("body", ["...", "pass", "raise NotImplementedError"])
def test_a_real_interface_still_loses_nothing(tmp_path, body):
    methods = "".join(
        f"    @abstractmethod\n    def m{i}(self, x):\n        {body}\n\n" for i in range(8)
    )
    abc = f"from abc import ABC, abstractmethod\n\n\nclass Loader(ABC):\n{methods}"
    protocol = "from typing import Protocol\n\n\nclass Loader(Protocol):\n" + methods.replace(
        "    @abstractmethod\n", ""
    )
    for code in (abc, protocol):
        result = _scan(tmp_path, code)
        assert result.file_role == "stub"
        assert (result.ldr.ldr_score, result.deficit_breakdown["ldr_penalty"]) == (1.0, 0.0)


def test_an_interface_may_have_empty_hooks_but_must_declare_something(tmp_path):
    hook = "    def on_start(self):\n        pass\n"
    abstract = "    @abstractmethod\n    def load(self, x): ...\n\n"
    head = "from abc import ABC, abstractmethod\n\n\n"
    roles = {}
    for name, body in {
        "declares": f"class A(ABC):\n{abstract}{hook}",
        "only the base": f"class A(ABC):\n{hook}",
        "one of two": f"class A(ABC):\n{abstract}{hook}\n\nclass B(ABC):\n{hook}",
        "no method": "class A(ABC):\n    x = 1\n",
    }.items():
        result = _scan(tmp_path, head + body)
        roles[name] = (result.file_role, result.deficit_breakdown["ldr_penalty"] > 0)
    assert roles == {
        "declares": ("stub", False),
        "only the base": ("source", True),
        "one of two": ("source", True),
        "no method": ("stub", False),
    }


# -- L7. the warning follows the configured thresholds -------------------------------------

HALF_EMPTY = "import a\n\n\ndef g(x):\n    pass\n\n\ndef h(x):\n    return a.b(x)\n"  # LDR 0.6


def _density_warnings(tmp_path, code, config=None):
    return [w.split(":")[0] for w in _scan(tmp_path, code, config).warnings if "density" in w]


@pytest.mark.parametrize(
    "ldr, expected",
    [
        ("{acceptable: 0.95}", ["WARNING"]),
        ("{acceptable: 0.95, critical: 0.8}", ["CRITICAL"]),
        ("{acceptable: 0.6}", []),
        ("{acceptable: 0.61}", ["WARNING"]),
    ],
)
def test_the_density_warning_follows_the_config(tmp_path, ldr, expected):
    assert _density_warnings(tmp_path, HALF_EMPTY, f"thresholds:\n  ldr: {ldr}\n") == expected


def test_the_default_density_warnings_are_unchanged(tmp_path):
    assert _density_warnings(tmp_path, HALF_EMPTY) == []
    assert _density_warnings(tmp_path, HALF_EMPTY + "\n\ndef k(x):\n    pass\n") == ["WARNING"]
    assert _density_warnings(tmp_path, _class_file("Base", "pass")) == ["CRITICAL"]


def test_a_threshold_does_not_change_the_score(tmp_path):
    strict = _scan(tmp_path, HALF_EMPTY, "thresholds:\n  ldr: {acceptable: 0.95}\n")
    assert strict.deficit_score == _scan(tmp_path, HALF_EMPTY).deficit_score


@pytest.mark.parametrize(
    "body, empty",
    [
        ("pass; raise NotImplementedError", 1),
        ("pass; raise NotImplementedError(\n        'x'\n    )", 3),
        ("raise NotImplementedError(\n        'x'\n    ); g()", 0),
        ("print(1); raise NotImplementedError", 0),
        ("raise NotImplementedError; 'text'", 0),
        ("raise NotImplementedError(\n        'x'\n    ); 'text'", 0),
        ("pass; raise NotImplementedError(\n        'x'\n    ); 'text'", 0),
        ("pass; raise NotImplementedError(\n        'x'\n    )  # later", 3),
        ("raise NotImplementedError; pass", 0),  # the raise is not the last statement
        ("raise NotImplementedError(\n        'x'\n    ); pass", 0),
    ],
)
def test_placeholder_order_in_source(body, empty):
    assert _counts("def f():\n    " + body + "\n")[1] == empty
