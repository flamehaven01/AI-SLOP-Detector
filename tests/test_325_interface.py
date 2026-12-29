"""Naming `ABC` declares nothing; declaring a method does (3.25.0).

Python lets a class name `ABC` and leave every method empty: nothing asks a subclass to
supply them. Such a class was exempt from the placeholder rules, so the advice "use ABC"
hid the finding it was given for. Each group holds what is reported and what stays clean.
"""

from __future__ import annotations

import ast

import pytest

from slop_detector.core import SlopDetector
from slop_detector.file_role import classify_file

HEAD = "from abc import ABC, ABCMeta, abstractmethod\nfrom typing import Protocol\n\n\n"
RULES = {
    "pass_placeholder",
    "ellipsis_placeholder",
    "return_none_placeholder",
    "not_implemented",
    "return_constant_stub",
    "interface_only_class",
}
EMPTY = {
    "pass": "pass_placeholder",
    "...": "ellipsis_placeholder",
    "return None": "return_none_placeholder",
}
CODE = "    def load(self, x):\n        return open(x)\n\n"
OTHER = "".join(f"\n\ndef f{i}(a):\n    b = a + {i}\n    return b * 2\n" for i in range(14))


def _method(name, body, doc="", deco=""):
    doc = f'        """{doc}"""\n' if doc else ""
    return f"{deco}    def {name}(self):\n{doc}        {body}\n\n"


def _found(code):
    result = SlopDetector().analyze_code_string(HEAD + code, filename="m.py")
    return sorted({i.pattern_id for i in result.pattern_issues} & RULES)


# -- F1. a borrowed base hides nothing -----------------------------------------------------


@pytest.mark.parametrize("base", ["(ABC)", "(metaclass=ABCMeta)"])
@pytest.mark.parametrize("body", sorted(EMPTY))
@pytest.mark.parametrize("rest", ["", OTHER], ids=["alone", "beside code"])
def test_a_class_of_empty_methods_is_reported_like_one_without_the_base(base, body, rest):
    methods = _method("send", body) + _method("receive", body)
    plain = _found(f"class Port:\n{methods}{rest}")
    assert _found(f"class Port{base}:\n{methods}{rest}") == plain
    assert plain == sorted([EMPTY[body], "interface_only_class"])


def test_a_docstring_does_not_declare_a_class_without_code():
    methods = _method("send", "pass", "Send it.") + _method("receive", "pass", "Receive it.")
    assert _found(f"class Port(ABC):\n{methods}") == ["interface_only_class", "pass_placeholder"]


def test_a_constructor_is_no_code_of_the_interface():
    init = "    def __init__(self, x):\n        self.x = x\n\n"
    methods = _method("send", "pass") + _method("receive", "pass") + _method("close", "pass")
    assert _found(f"class Port(ABC):\n{init}{methods}") == [
        "interface_only_class",
        "pass_placeholder",
    ]


def test_the_advice_does_not_ask_for_the_base_alone():
    code = HEAD + "class Port:\n" + _method("send", "pass") + _method("receive", "pass")
    issues = SlopDetector().analyze_code_string(code, filename="m.py").pattern_issues
    advice = [i.suggestion for i in issues if i.pattern_id == "interface_only_class"]
    assert len(advice) == 1 and "@abstractmethod" in advice[0]


# -- F2. what is declared, or explained, stays clean ---------------------------------------

ABSTRACT = "    @abstractmethod\n"
HOOK = _method("on_start", "pass")


@pytest.mark.parametrize(
    "declared",
    [
        _method("save", "...", deco=ABSTRACT),
        _method("save", "return 0", deco=ABSTRACT),
        _method("save", 'raise FileNotFoundError("x")', deco=ABSTRACT),
        _method("save", "pass", deco="    @property\n" + ABSTRACT),
        _method("save", "raise NotImplementedError"),
        _method("save", 'raise NotImplementedError("later")', "Save it."),
    ],
)
def test_an_empty_hook_beside_a_declared_method_is_clean(declared):
    code = HEAD + "class Store(ABC):\n" + declared + HOOK
    assert _found(code) == []
    result = SlopDetector().analyze_code_string(code, filename="m.py")
    assert (result.file_role, result.deficit_score) == ("stub", 0.0)


def test_every_method_of_a_protocol_is_declared():
    assert _found("class Port(Protocol):\n" + _method("send", "pass")) == []


@pytest.mark.parametrize("body", sorted(EMPTY))
def test_an_empty_method_beside_code_may_be_a_hook(body):
    # A known limit: an optional hook (setup, teardown) and a forgotten method read the same.
    assert _found(f"class Node(ABC):\n{CODE}{_method('setup', body)}") == []


def test_an_overload_signature_is_not_an_empty_method():
    sign = "    @overload\n    def get(self, x: int) -> int: ...\n\n"
    code = (
        "from typing import overload\n\n\nclass Box(ABC):\n"
        + sign * 2
        + CODE.replace("load", "get")
    )
    assert _found(code) == [] == _found(code.replace("(ABC)", ""))


@pytest.mark.parametrize(
    "hook",
    [
        _method("save", "# nothing to do by default\n        pass"),
        _method("save", "pass", "Optional hook, does nothing by default."),
    ],
    ids=["comment", "docstring"],
)
def test_a_hook_that_says_it_does_nothing_is_clean(hook):
    assert _found(f"class Sink(ABC):\n{hook}") == []


def test_a_method_a_subclass_supplies_is_clean():
    code = "class Port(ABC):\n" + HOOK + "\nclass Disk(Port):\n" + _method("on_start", "print(1)")
    assert _found(code) == []


def test_an_answer_is_not_an_empty_body():
    assert _found("class Port(ABC):\n" + _method("supports_seek", "return False")) == []


def test_a_class_without_methods_is_a_stub():
    code = HEAD + "class Kind(ABC):\n    name = 'x'\n"
    assert classify_file("m.py", code, ast.parse(code)).value == "stub"


# -- F3. an overload signature, whatever typing is called -----------------------------------


@pytest.mark.parametrize(
    "imported, mark",
    [
        ("import typing as t", "t.overload"),
        ("import typing_extensions as te", "te.overload"),
        ("from typing import overload as sig", "sig"),
        ("import typing", "typing.overload"),
        ("from .compat import overload", "overload"),
    ],
)
def test_an_overload_signature_is_no_placeholder(imported, mark):
    sign = f"@{mark}\ndef get(x: int) -> int: ...\n\n\n"
    code = f"{imported}\n\n\n{sign}{sign}def get(x):\n    return x + 1\n"
    assert _found(code) == []


def test_another_mark_is_no_overload():
    code = "import typing as t\n\n\n@t.final\nclass A:\n    def get(self): ...\n"
    assert "ellipsis_placeholder" in _found(code)
    code = "import mylib as t\n\n\nclass A:\n    @t.overload\n    def get(self): ...\n"
    assert "ellipsis_placeholder" in _found(code)


# -- F5. the old marks of `abc` ------------------------------------------------------------


@pytest.mark.parametrize("body", sorted(EMPTY))
@pytest.mark.parametrize(
    "mark", ["abstractproperty", "abstractclassmethod", "abstractstaticmethod"]
)
def test_a_method_with_an_old_mark_is_a_declaration(mark, body):
    code = (
        "import abc\n\n\nclass R(ABC):\n" + _method("read", body, deco=f"    @abc.{mark}\n") + CODE
    )
    assert _found(code) == []
