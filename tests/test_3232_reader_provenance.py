"""3.23.2: every report says which reader read each language.

`scan_coverage.analysis_modes` summarized `ast_mode`, and the reports printed a
line only when a fallback left a check unmeasured (JS/TS). A Go file the regex
reader read runs every rule, so nothing said it was a text match: a file with
a syntax error and no findings looked like a clean syntax-tree read, and the
AI outputs carried no reader at all. Now `analysis_modes` counts the files per
reader and the fallback reasons, the human reports print a line whenever a
file was read without the syntax tree, and the AI header and work order carry
the same.
"""

from __future__ import annotations

import io
import json

import pytest
from rich.console import Console

from slop_detector import renderer_glossary
from slop_detector.ai_report import render_ai_report
from slop_detector.ai_report_md import render_ai_report_md
from slop_detector.core import SlopDetector
from slop_detector.languages import go_analyzer, js_analyzer, rust_analyzer
from slop_detector.renderer_html import generate_html_report
from slop_detector.renderer_markdown import generate_markdown_report
from slop_detector.renderer_terminal import print_summary
from slop_detector.renderer_text import generate_text_report
from slop_detector.report_view import build_report_view

CLEAN_GO = "package p\n\nfunc add(a int, b int) int {\n\treturn a + b\n}\n"
# a syntax error and nothing the regex reader reports: zero findings either way
BROKEN_GO = "package p\n\nvar x = \n"

needs_parser = pytest.mark.skipif(
    not go_analyzer._TS_AVAILABLE, reason="needs the [go] extra (tree-sitter-go)"
)


def _scan(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return SlopDetector(read_only=True).analyze_project(str(tmp_path))


def _human_reports(result):
    rich_buf, term_buf = io.StringIO(), io.StringIO()
    from slop_detector.renderer_rich import _render_rich_project

    _render_rich_project(Console(file=rich_buf, width=220, no_color=True), result)
    print_summary(
        build_report_view(result), console=Console(file=term_buf, width=220, no_color=True)
    )
    return {
        "text": generate_text_report(result),
        "markdown": generate_markdown_report(result),
        "rich": rich_buf.getvalue(),
        "html": generate_html_report(result),
        "terminal": term_buf.getvalue(),
    }


def _ai_header(result):
    return json.loads(render_ai_report(result).splitlines()[0])


@needs_parser
def test_syntax_tree_only_counts_files_and_adds_no_reader_line(tmp_path):
    result = _scan(tmp_path, {"a.go": CLEAN_GO, "b.go": CLEAN_GO})

    go = result.scan_coverage["analysis_modes"]["go"]
    assert go["mode"] == "tree_sitter_ast"
    assert go["files"] == {"syntax_tree": 2, "fallback": 0}
    assert go["fallback_reasons"] == {}
    for name, report in _human_reports(result).items():
        assert "read without the syntax tree" not in report, name
    assert _ai_header(result)["analysis_modes"]["go"] == go
    assert "| reader: go | tree_sitter_ast | 2 files; syntax tree 2, without it 0 |" in (
        render_ai_report_md(result)
    )


def test_without_the_parser_every_report_names_the_regex_reader(tmp_path, monkeypatch):
    monkeypatch.setattr(go_analyzer, "_TS_AVAILABLE", False)
    monkeypatch.setattr(renderer_glossary, "_parsers_supported", lambda: True)
    result = _scan(tmp_path, {"a.go": CLEAN_GO, "b.go": CLEAN_GO})

    go = result.scan_coverage["analysis_modes"]["go"]
    assert go["mode"] == "regex"
    assert go["files"] == {"syntax_tree": 0, "fallback": 2}
    assert go["fallback_reasons"] == {"parser_unavailable": 2}
    for name, report in _human_reports(result).items():
        assert "go: regex; 2 of 2 files read without the syntax tree" in report, name
        assert "parser_unavailable 2" in report, name
        assert "ai-slop-detector[go]" in report, name
    assert _ai_header(result)["analysis_modes"]["go"] == go
    md = render_ai_report_md(result)
    assert (
        "| reader: go | regex | 2 files; syntax tree 0, without it 2 (parser_unavailable 2) |" in md
    )


@needs_parser
def test_a_zero_finding_fallback_is_still_named(tmp_path):
    result = _scan(tmp_path, {"a.go": CLEAN_GO, "broken.go": BROKEN_GO})

    broken = [r for r in result.go_file_results if r.file_path.endswith("broken.go")][0]
    assert broken.fallback_reason == "syntax_error" and broken.issues == []
    go = result.scan_coverage["analysis_modes"]["go"]
    assert go["mode"] == "mixed"
    assert go["files"] == {"syntax_tree": 1, "fallback": 1}
    assert go["fallback_reasons"] == {"syntax_error": 1}
    for name, report in _human_reports(result).items():
        assert (
            "go: mixed; 1 of 2 files read without the syntax tree (syntax_error 1)" in report
        ), name
        # the parser is installed: no install hint
        assert "ai-slop-detector[go]" not in report, name
    assert _ai_header(result)["analysis_modes"]["go"] == go
    md = render_ai_report_md(result)
    assert "| reader: go | mixed | 2 files; syntax tree 1, without it 1 (syntax_error 1) |" in md


CLEAN_RS = "fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n"
BROKEN_RS = "fn main( {\n    let x = 1;\n}\n"

needs_rust_parser = pytest.mark.skipif(
    not rust_analyzer._TS_AVAILABLE, reason="needs the [rust] extra (tree-sitter-rust)"
)


@needs_rust_parser
def test_a_rust_syntax_error_is_named_as_one(tmp_path):
    # the Rust reader recorded no reason, so reports printed the internal
    # placeholder `not_recorded` for a file the parser rejected
    result = _scan(tmp_path, {"a.rs": CLEAN_RS, "broken.rs": BROKEN_RS})

    broken = [r for r in result.rust_file_results if r.file_path.endswith("broken.rs")][0]
    assert broken.ast_mode is False and broken.fallback_reason == "syntax_error"
    assert broken.to_dict()["fallback_reason"] == "syntax_error"
    rust = result.scan_coverage["analysis_modes"]["rust"]
    assert rust["files"] == {"syntax_tree": 1, "fallback": 1}
    assert rust["fallback_reasons"] == {"syntax_error": 1}
    for name, report in _human_reports(result).items():
        assert (
            "rust: mixed; 1 of 2 files read without the syntax tree (syntax_error 1)" in report
        ), name
        assert "not_recorded" not in report, name
    assert "not_recorded" not in render_ai_report_md(result)


def test_without_the_rust_parser_the_hint_names_the_extra(tmp_path, monkeypatch):
    monkeypatch.setattr(rust_analyzer, "_TS_AVAILABLE", False)
    monkeypatch.setattr(renderer_glossary, "_parsers_supported", lambda: True)
    result = _scan(tmp_path, {"a.rs": CLEAN_RS})

    assert result.scan_coverage["analysis_modes"]["rust"]["fallback_reasons"] == {
        "parser_unavailable": 1
    }
    for name, report in _human_reports(result).items():
        assert "install ai-slop-detector[rust] for syntax-tree analysis" in report, name
        assert "the language extra" not in report, name


def test_parsers_are_supported_from_python_310():
    assert renderer_glossary._parsers_supported((3, 9, 18)) is False
    assert renderer_glossary._parsers_supported((3, 10, 0)) is True


def test_below_python_310_no_report_says_to_install_an_extra(tmp_path, monkeypatch):
    # the extras install no parser before Python 3.10 ([js] and [go] fail to
    # resolve, [rust] installs nothing), so an install hint there cannot be followed
    for module in (go_analyzer, js_analyzer, rust_analyzer):
        monkeypatch.setattr(module, "_TS_AVAILABLE", False)
    monkeypatch.setattr(renderer_glossary, "_parsers_supported", lambda: False)
    result = _scan(tmp_path, {"a.go": CLEAN_GO, "a.rs": CLEAN_RS, "a.js": "var a = 1;\n"})

    for name, report in _human_reports(result).items():
        assert "install ai-slop-detector[" not in report, name
        assert (
            "go: regex; 1 of 1 files read without the syntax tree (parser_unavailable 1); "
            "every check still runs; syntax-tree analysis needs Python 3.10+" in report
        ), name
        assert "rust: token_scanner; 1 of 1 files" in report, name
        assert "AST analysis needs Python 3.10+)" in report, name


def test_a_single_file_report_has_an_empty_reader_map(tmp_path):
    (tmp_path / "a.py").write_text("def double(x):\n    return x * 2\n", encoding="utf-8")
    result = SlopDetector(read_only=True).analyze_file(str(tmp_path / "a.py"))

    assert _ai_header(result)["analysis_modes"] == {}
