"""3.24.1: what the 3.24 metric rules exempt, and what a project value is made of."""

from __future__ import annotations

import ast
import json
import textwrap
from pathlib import Path

import pytest

from slop_detector.analysis_cache import SessionAnalysisCache, session_cache_scope
from slop_detector.cli import main
from slop_detector.core import SlopDetector, UnsupportedLanguageError
from slop_detector.core_scoring import calculate_pattern_penalty
from slop_detector.metrics.ldr import declared_line_numbers
from slop_detector.patterns.base import Axis, Issue, Severity


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)


def _declares(source):
    return bool(declared_line_numbers(ast.parse(textwrap.dedent(source))))


METHOD = "    @abstractmethod\n    def f(self):\n        pass\n"
HEAD = "from abc import ABC, ABCMeta, abstractmethod\nimport abc\n"


@pytest.mark.parametrize(
    "before, bases",
    [
        ("", "ABC"),
        ("", "abc.ABC"),
        ("", "metaclass=ABCMeta"),
        ("", "metaclass=abc.ABCMeta"),
        ("class Base(ABC):\n    x = 1\n", "Base"),
        ("class Meta(ABCMeta):\n    pass\n", "metaclass=Meta"),
        ("from readers import Base\n", "Base"),  # its class is not in this file
        ("import readers\n", "readers.Base"),
        ("", "make_base()"),
    ],
)
def test_an_abstract_method_that_can_have_effect_declares(before, bases):
    assert _declares(f"{HEAD}{before}class A({bases}):\n{METHOD}")


@pytest.mark.parametrize(
    "before, bases",
    [
        ("", "object"),
        ("", "Exception"),
        ("", "flag=True"),
        ("class Plain:\n    x = 1\n", "Plain"),
        ("class Plain(object):\n    x = 1\n", "Plain"),
        ("class Meta(type):\n    pass\n", "metaclass=Meta"),
        ("from typing import Generic, TypeVar\nT = TypeVar('T')\n", "Generic[T]"),
        ("class A(A):\n    x = 1\n", "A"),  # refers to itself: must end
    ],
)
def test_an_abstract_method_without_effect_is_an_empty_function(before, bases):
    assert not _declares(f"{HEAD}{before}class A({bases}):\n{METHOD}")


SHADOWED = {
    "abstractmethod redefined": HEAD
    + "def abstractmethod(f):\n    return f\nclass A(ABC):\n"
    + METHOD,
    "overload redefined": """
        from typing import overload
        def overload(f):
            return f
        @overload
        def g(x): ...
    """,
    "Protocol assigned": """
        from typing import Protocol
        Protocol = object
        class P(Protocol):
            def f(self): ...
    """,
    "Protocol is another class": """
        from typing import Protocol
        class Protocol:
            pass
        class P(Protocol):
            def f(self): ...
    """,
    "imported over": """
        from typing import overload
        from mylib import overload
        @overload
        def g(x): ...
    """,
    "imported in another function only": """
        def other():
            from typing import overload
            return overload
        @overload
        def g(x): ...
    """,
}


@pytest.mark.parametrize("name", SHADOWED)
def test_a_name_that_is_something_else_exempts_nothing(name):
    assert not _declares(SHADOWED[name])


@pytest.mark.parametrize(
    "source",
    [
        """
        try:
            from typing import Protocol
        except ImportError:
            from typing_extensions import Protocol
        class P(Protocol):
            def f(self): ...
        """,
        """
        try:
            from typing import Protocol
        except ImportError:
            Protocol = object
        class P(Protocol):
            def f(self): ...
        """,
        """
        import sys
        if sys.version_info >= (3, 11):
            from typing import overload
        else:
            from typing_extensions import overload
        @overload
        def g(x): ...
        """,
        """
        import typing as t
        class C:
            @t.overload
            def g(self, x): ...
        """,
    ],
)
def test_the_usual_ways_to_import_the_names_still_declare(source):
    assert _declares(source)


# --- project DDC ---------------------------------------------------------------------


def _hub(root: Path, role_file: str) -> Path:
    """Ten modules that use their one import, and one file that only re-exports them."""
    root.mkdir()
    names = [f"m{i}" for i in range(10)]
    for name in names:
        text = f"import os\n\n\ndef {name}(path):\n    return os.path.join(path, '{name}')\n"
        (root / f"{name}.py").write_text(text, encoding="utf-8")
    (root / role_file).write_text("".join(f"import {n}\n" for n in names), encoding="utf-8")
    return root


@pytest.mark.parametrize("role_file", ["api.py", "__init__.py"])
def test_a_file_whose_score_skips_ddc_is_not_in_the_project_ddc(tmp_path, role_file):
    root = _hub(tmp_path / "hub", role_file)
    config = tmp_path / "all.yaml"  # the default leaves __init__.py out of a scan
    config.write_text("ignore: []\n", encoding="utf-8")
    result = SlopDetector(config_path=str(config), read_only=True).analyze_project(str(root))
    (hub,) = [f for f in result.file_results if f.file_path.endswith(role_file)]
    assert "ddc" in hub.skipped_metrics
    assert result.avg_ddc == 1.0


def test_an_unused_import_is_still_in_the_project_ddc(tmp_path):
    root = _hub(tmp_path / "hub", "api.py")
    (root / "m0.py").write_text("import os\n\n\ndef m0(x):\n    return x + 1\n", encoding="utf-8")
    result = SlopDetector(read_only=True).analyze_project(str(root))
    assert result.avg_ddc == pytest.approx(0.9)


def test_patterns_only_keeps_the_measured_project_ddc(tmp_path):
    root = _hub(tmp_path / "hub", "api.py")
    config = root / ".slopconfig.yaml"
    config.write_text("advanced:\n  patterns_only: true\n", encoding="utf-8")
    detector = SlopDetector(config_path=str(config), read_only=True)
    assert detector.config.patterns_only()
    assert detector.analyze_project(str(root)).avg_ddc == 1.0


# --- one cause, one charge -------------------------------------------------------------


def _finding(severity, line):
    issue = Issue(
        pattern_id="undeclared_dependency",
        severity=severity,
        axis=Axis.QUALITY,
        file=Path("a.py"),
        line=line,
        column=0,
        message="m",
    )
    issue.evidence = {"import_name": "yaml"}
    return issue


def test_one_cause_costs_its_most_severe_finding_in_any_order():
    high, medium = _finding(Severity.HIGH, 1), _finding(Severity.MEDIUM, 2)
    assert calculate_pattern_penalty([high, medium]) == 5.0
    assert calculate_pattern_penalty([medium, high]) == 5.0


# --- the gate and the display of the scored DDC -----------------------------------------


@pytest.fixture
def one_unused(tmp_path):
    path = tmp_path / "one.py"
    path.write_text("import os\n\n\ndef f(x):\n    return x + 1\n", encoding="utf-8")
    return path


def test_the_file_gate_reads_the_scored_ddc(one_unused):
    from slop_detector.gate.slop_gate import SlopGate

    result = SlopDetector(read_only=True).analyze_file(str(one_unused))
    assert (result.ddc.usage_ratio, result.ddc.scored_usage_ratio) == (0.0, 0.5)
    decision = SlopGate().evaluate_from_file_analysis(result)
    assert decision.allowed, decision


@pytest.mark.parametrize("form", ["text", "md", "html"])
def test_a_file_report_says_what_ddc_the_score_used(
    one_unused, tmp_path, capsys, monkeypatch, form
):
    monkeypatch.setenv("COLUMNS", "220")  # one table row on one line
    out = tmp_path / f"r.{form}"
    argv = [str(one_unused), "--no-history"]
    main(argv + (["-o", str(out)] if form != "text" else ["--details"]))
    text = out.read_text(encoding="utf-8") if form != "text" else capsys.readouterr().out
    flat = " ".join(text.replace("|", " ").split())
    assert "0.00% (scored as 50.00%)" in flat


def test_a_partly_used_file_says_it_once(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "220")
    path = tmp_path / "two.py"
    path.write_text(
        "import os\nimport re\n\n\ndef f(x):\n    return os.sep + x\n", encoding="utf-8"
    )
    main([str(path), "--no-history", "--details"])
    shown = capsys.readouterr().out
    assert "50.00%" in shown and "scored as" not in shown


# --- a script the detector reads ---------------------------------------------------------


@pytest.mark.parametrize(
    "first", ["#!/usr/bin/env python3", "#!/usr/bin/python", "#! /usr/bin/env -S python3 -u"]
)
def test_a_python_script_with_another_extension_is_read(tmp_path, first):
    path = tmp_path / "deploy.cgi"
    path.write_text(first + "\nimport os\n\n\ndef f(x):\n    return os.sep + x\n", encoding="utf-8")
    assert SlopDetector(read_only=True).analyze_file(str(path)).ddc.imported == ["os"]


@pytest.mark.parametrize(
    "first", ["#!/bin/sh", "x = 1", "", "# python", "#!/usr/bin/env pythonista"]
)
def test_any_other_file_with_such_an_extension_is_refused(tmp_path, first):
    path = tmp_path / "deploy.cgi"
    path.write_text(first + "\n", encoding="utf-8")
    with pytest.raises(UnsupportedLanguageError):
        SlopDetector(read_only=True).analyze_file(str(path))


# --- an installed library that changes in place --------------------------------------------


@pytest.fixture
def library(tmp_path, monkeypatch):
    site = tmp_path / "site"
    package = site / "extlib3241"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("bar = 1\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(site))
    source = tmp_path / "proj" / "a.py"
    source.parent.mkdir()
    source.write_text(
        "from extlib3241 import foo\nimport extlib3241.sub\n\n\ndef f():\n    return foo\n",
        encoding="utf-8",
    )
    return package, source


def _members(source):
    result = SlopDetector(read_only=True).analyze_file(str(source))
    return sorted(i.subject for i in result.pattern_issues if i.pattern_id == "phantom_member")


def test_a_library_changed_in_place_is_read_again_in_one_session(library):
    package, source = library
    with session_cache_scope(SessionAnalysisCache()):
        assert _members(source) == ["extlib3241.foo", "extlib3241.sub"]
        (package / "__init__.py").write_text("bar = 1\nfoo = 2\n", encoding="utf-8")
        assert _members(source) == ["extlib3241.sub"]
        (package / "sub.py").write_text("x = 1\n", encoding="utf-8")
        assert _members(source) == []
        (package / "__init__.py").write_text("bar = 1\n", encoding="utf-8")
        assert _members(source) == ["extlib3241.foo"]


def test_an_unchanged_library_is_not_read_again(library, monkeypatch):
    _, source = library
    calls = []
    build = SlopDetector._build_file_analysis
    monkeypatch.setattr(
        SlopDetector,
        "_build_file_analysis",
        lambda self, *a, **k: calls.append(1) or build(self, *a, **k),
    )
    with session_cache_scope(SessionAnalysisCache()):
        assert _members(source) == _members(source)
    assert calls == [1]


# --- a file that does not parse ----------------------------------------------------------


@pytest.fixture
def broken(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "ok.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    (root / "broken.py").write_text("def f(:\n", encoding="utf-8")
    return root


def test_the_ai_report_names_the_files_that_do_not_parse(broken, tmp_path):
    out = tmp_path / "r.jsonl"
    main([str(broken), "--project", "--format", "ai", "-o", str(out), "--no-history"])
    header = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
    assert header["not_parsed"] == ["broken.py"]
    # not PARTIAL: that holds the items of every file (ai_report_md), also the parsed ones
    assert header["measurement"]["pattern"] == "COMPLETE"


def test_the_work_order_names_the_files_that_do_not_parse(broken, tmp_path):
    out = tmp_path / "r.md"
    main([str(broken), "--project", "--format", "ai-md", "-o", str(out), "--no-history"])
    assert "not parsed (nothing in them was checked): broken.py" in out.read_text(encoding="utf-8")


def test_a_project_that_parses_names_none(broken, tmp_path):
    (broken / "broken.py").unlink()
    out = tmp_path / "r.jsonl"
    main([str(broken), "--project", "--format", "ai", "-o", str(out), "--no-history"])
    header = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
    assert (header["not_parsed"], header["measurement"]["pattern"]) == ([], "COMPLETE")
