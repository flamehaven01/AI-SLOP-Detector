"""3.23.2 Go L1: the tree-sitter-go reader and the regex fallback.

The parser path reads declarations, assignments and calls from the syntax tree;
the regex reader stays, unchanged, for a file the parser cannot read (no [go]
extra, Python 3.8/3.9, a syntax error). Syntax alone does not say whether a
discarded value is an error or whether an empty method implements an
interface: those stay as they were (findings, not verdicts).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from slop_detector.languages import go_analyzer
from slop_detector.languages.go_analyzer import GOD_FUNCTION_LINES, GoAnalyzer

FIXTURE = Path(__file__).parent / "fixtures" / "go_l1" / "controls.go"
needs_parser = pytest.mark.skipif(
    not go_analyzer._TS_AVAILABLE, reason="tree-sitter-go ([go] extra, Python 3.10+)"
)

# controls.go as the 3.23.1 regex reader read it (rule, severity, line), and the
# rest of its result: the fallback must give exactly this.
REGEX_3231_ISSUES = [
    ("go_todo_comment", "low", 8),
    ("go_empty_func", "high", 9),
    ("go_empty_func", "high", 11),
    ("go_empty_func", "high", 22),
    ("go_empty_func", "high", 24),
    ("go_ignored_error", "high", 26),
    ("go_ignored_error", "high", 27),
    ("go_ignored_error", "high", 28),
    ("go_ignored_error", "high", 34),
    ("go_fmt_print", "medium", 39),
    ("go_fmt_print", "medium", 40),
    ("go_fmt_print", "medium", 41),
    ("go_fmt_print", "medium", 42),
    ("go_fmt_print", "medium", 43),
    ("go_panic", "medium", 43),
    ("go_fmt_print", "medium", 48),
    ("go_panic", "medium", 52),
    ("go_panic", "critical", 54),
]
REGEX_3231_REST = {
    "ast_mode": False,
    "blank_lines": 11,
    "code_lines": 42,
    "comment_lines": 2,
    "empty_func_count": 4,
    "fmt_print_count": 6,
    "god_function_count": 0,
    "ignored_error_count": 4,
    "ldr_equivalent": 0.7636,
    "max_function_lines": 7,
    "panic_count": 3,
    "slop_score": 100.0,
    "status": "critical_deficit",
    "total_lines": 55,
}
_NOT_COMPARED = ("issues", "file_path", "source_sha256", "content_origin", "fallback_reason")

# controls.go read by the parser
AST_ISSUES = [
    ("go_todo_comment", "low", 8),
    ("go_empty_func", "high", 13),  # Multi: empty over two lines
    ("go_empty_func", "high", 16),  # CommentOnly: a comment is not a statement
    ("go_empty_func", "high", 22),  # an empty method stays a finding (interfaces need types)
    ("go_ignored_error", "high", 25),  # v, _ := load()
    ("go_ignored_error", "high", 26),  # w, _ = load()
    ("go_ignored_error", "high", 27),  # _ = save()
    ("go_ignored_error", "high", 34),  # var _ = save()
    ("go_fmt_print", "medium", 39),  # fmt.Println
    ("go_fmt_print", "medium", 40),  # fmt.Fprintf(os.Stdout, ...)
    ("go_fmt_print", "medium", 43),  # one finding per rule and line
    ("go_panic", "medium", 43),
    ("go_panic", "medium", 52),
    ("go_panic", "critical", 54),  # the third panic line of the file, as before
]


def _issues(result):
    return [(i.pattern_id, i.severity, i.line) for i in result.issues]


def _write(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _func(name: str, body_lines: int, signature: str = "()") -> str:
    body = "".join(f"\tcall({k})\n" for k in range(body_lines))
    return f"func {name}{signature} {{\n{body}}}\n"


@pytest.fixture
def no_parser(monkeypatch):
    monkeypatch.setattr(go_analyzer, "_TS_AVAILABLE", False)


# --- reader selection ---------------------------------------------------------


def test_fallback_without_parser_is_the_3231_regex_result(no_parser):
    result = GoAnalyzer().analyze(str(FIXTURE))
    assert _issues(result) == REGEX_3231_ISSUES
    rest = {k: v for k, v in result.to_dict().items() if k not in _NOT_COMPARED}
    assert rest == REGEX_3231_REST
    assert result.fallback_reason == "parser_unavailable"


@needs_parser
def test_parser_reads_a_real_file():
    result = GoAnalyzer().analyze(str(FIXTURE))
    assert result.ast_mode is True
    assert result.fallback_reason is None
    assert _issues(result) == AST_ISSUES


@needs_parser
def test_syntax_error_falls_back_to_the_regex_reader(tmp_path):
    text = FIXTURE.read_text(encoding="utf-8") + "\nfunc Broken( {\n"
    path = _write(tmp_path, "broken.go", text)
    result = GoAnalyzer().analyze(path)
    assert result.ast_mode is False
    assert result.fallback_reason == "syntax_error"
    assert _issues(result) == REGEX_3231_ISSUES


@needs_parser
def test_counters_and_lines_come_from_the_reader_that_ran():
    result = GoAnalyzer().analyze(str(FIXTURE))
    assert result.empty_func_count == 3
    assert result.ignored_error_count == 4
    assert result.fmt_print_count == 3
    assert result.panic_count == 3
    # line classes do not depend on the reader
    for key in ("total_lines", "code_lines", "comment_lines", "blank_lines"):
        assert getattr(result, key) == REGEX_3231_REST[key]


@needs_parser
def test_project_with_a_broken_file_is_mixed(tmp_path):
    from slop_detector.core import SlopDetector

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "g"\n', encoding="utf-8")
    _write(tmp_path, "ok.go", "package main\n\nfunc main() {\n\tcall()\n}\n")
    _write(tmp_path, "broken.go", "package main\n\nfunc main( {\n")
    result = SlopDetector(read_only=True).analyze_project(str(tmp_path))
    modes = result.scan_coverage["analysis_modes"]["go"]
    assert modes["mode"] == "mixed"
    assert modes["ast_available"] is True
    by_name = {Path(r.file_path).name: r for r in result.go_file_results}
    assert by_name["ok.go"].ast_mode is True
    assert by_name["broken.go"].fallback_reason == "syntax_error"


@needs_parser
def test_clean_project_says_tree_sitter(tmp_path):
    from slop_detector.core import SlopDetector

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "g"\n', encoding="utf-8")
    _write(tmp_path, "ok.go", "package main\n\nfunc main() {\n\tcall()\n}\n")
    result = SlopDetector(read_only=True).analyze_project(str(tmp_path))
    assert result.scan_coverage["analysis_modes"]["go"] == {
        "mode": "tree_sitter_ast",
        "ast_available": True,
        "not_measured": [],
        "files": {"syntax_tree": 1, "fallback": 0},
        "fallback_reasons": {},
    }


def test_project_without_parser_says_regex(tmp_path, no_parser, monkeypatch):
    from slop_detector import language_registry
    from slop_detector.core import SlopDetector

    monkeypatch.setattr(language_registry, "_go_ast", lambda: False)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "g"\n', encoding="utf-8")
    _write(tmp_path, "ok.go", "package main\n\nfunc main() {\n\tcall()\n}\n")
    result = SlopDetector(read_only=True).analyze_project(str(tmp_path))
    assert result.scan_coverage["analysis_modes"]["go"]["mode"] == "regex"
    assert result.go_file_results[0].fallback_reason == "parser_unavailable"


@needs_parser
def test_an_error_inside_the_parser_path_is_not_hidden(tmp_path, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("ast reader failed")

    monkeypatch.setattr(go_analyzer, "ast_rules", boom)
    path = _write(tmp_path, "ok.go", "package main\n\nfunc main() {\n\tcall()\n}\n")
    with pytest.raises(RuntimeError):
        GoAnalyzer().analyze(path)


def test_fallback_reason_is_in_the_result_dict(no_parser, tmp_path):
    path = _write(tmp_path, "m.go", "package main\n\nfunc main() {\n\tcall()\n}\n")
    assert GoAnalyzer().analyze(path).to_dict()["fallback_reason"] == "parser_unavailable"


# --- go_ignored_error ----------------------------------------------------------


@needs_parser
def test_the_message_does_not_claim_the_value_is_an_error():
    result = GoAnalyzer().analyze(str(FIXTURE))
    messages = {i.message for i in result.issues if i.pattern_id == "go_ignored_error"}
    assert messages and all("silently" not in m for m in messages)
    assert all("not established" in m for m in messages)


@needs_parser
@pytest.mark.parametrize(
    "stmt, found",
    [
        ("v, _ := load()", True),
        ("v, _ = load()", True),
        ("_ = load()", True),
        ("_, _ = load()", True),
        ("_ = v", False),
        ("_, err := load()", False),
        ('k, _ := m["a"]', False),
        ("s, _ := x.(string)", False),
        ("r, _ := <-ch", False),
        ("_, _ = Unwrap[Target](v)", True),  # a generic call (a conversion has one value)
        ("_ = (*Store)(nil)", False),  # (T)(x) is a conversion
    ],
)
def test_blank_assignment_forms(tmp_path, stmt, found):
    text = f"package p\n\nfunc f(m map[string]int, x any, ch chan int, v int) {{\n\t{stmt}\n}}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "b.go", text))
    assert (("go_ignored_error", "high", 4) in _issues(result)) is found


@needs_parser
@pytest.mark.parametrize(
    "decl, found",
    [
        ("var _ = load()", True),
        ("var _ Saver = (*Store)(nil)", False),
        ("var _ Saver = newStore()", False),  # a typed blank var is a type check
        ("var _ = name", False),
        ("var _ = (fs.Node)((*Node)(nil))", False),  # an interface check written as a conversion
    ],
)
def test_blank_var_forms(tmp_path, decl, found):
    result = GoAnalyzer().analyze(_write(tmp_path, "v.go", f"package p\n\n{decl}\n"))
    assert (("go_ignored_error", "high", 3) in _issues(result)) is found


# --- go_fmt_print ----------------------------------------------------------------


@needs_parser
@pytest.mark.parametrize(
    "imports, call, found",
    [
        ('"fmt"', 'fmt.Print("x")', True),
        ('f "fmt"', 'f.Println("x")', True),
        ('"fmt"\n\t"os"', 'fmt.Fprintln(os.Stdout, "x")', True),
        ('"fmt"\n\tsys "os"', 'fmt.Fprint(sys.Stdout, "x")', True),
        ('"fmt"\n\t"os"', 'fmt.Fprintln(/* out */ os.Stdout, "x")', True),
        ('"fmt"\n\t"os"', 'fmt.Fprintln(os.Stderr, "x")', False),
        ('"fmt"\n\t"io"', 'fmt.Fprintf(w, "x")', False),
        ('"log"', 'fmt.Println("x")', False),  # no fmt import: another fmt
        ('f "fmt"', 'fmt.Println("x")', False),  # fmt is imported as f
        ('"fmt"', 'fmt.Sprintf("x")', False),
    ],
)
def test_fmt_output_forms(tmp_path, imports, call, found):
    text = f"package p\n\nimport (\n\t{imports}\n)\n\nfunc f(w io.Writer) {{\n\t{call}\n}}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "f.go", text))
    line = text.splitlines().index(f"\t{call}") + 1
    assert (("go_fmt_print", "medium", line) in _issues(result)) is found


@needs_parser
def test_a_local_named_fmt_is_not_the_package(tmp_path):
    text = (
        'package p\n\nimport "fmt"\n\nfunc f(fmt printer) {\n\tfmt.Println("x")\n}\n\n'
        'func g() {\n\tfmt := printer{}\n\tfmt.Println("x")\n}\n\n'
        'func h() {\n\tfmt.Println("x")\n}\n'
    )
    result = GoAnalyzer().analyze(_write(tmp_path, "s.go", text))
    assert [i.line for i in result.issues if i.pattern_id == "go_fmt_print"] == [15]


@needs_parser
def test_package_main_stdout_stays_a_finding(tmp_path):
    text = 'package main\n\nimport "fmt"\n\nfunc main() {\n\tfmt.Println("hello")\n}\n'
    assert ("go_fmt_print", "medium", 6) in _issues(
        GoAnalyzer().analyze(_write(tmp_path, "m.go", text))
    )


# --- go_empty_func ---------------------------------------------------------------


@needs_parser
@pytest.mark.parametrize(
    "decl, found",
    [
        ("func f(s map[string]struct{}) int { return len(s) }", False),
        ("func f(v interface{}) error { return nil }", False),
        ("func f(ch chan struct{}) {\n\tclose(ch)\n}", False),
        ("func f() {}", True),
        ("func f() {\n}", True),
        ("func f() {\n\t// nothing yet\n}", True),
        ("func f() { /* nothing */ }", True),
        ("func (r *T) f() {}", True),
        ("func f()", False),
        ("func f[T any](x T) {}", True),
    ],
)
def test_empty_function_forms(tmp_path, decl, found):
    result = GoAnalyzer().analyze(_write(tmp_path, "e.go", f"package p\n\n{decl}\n"))
    assert (("go_empty_func", "high", 3) in _issues(result)) is found


@needs_parser
def test_an_empty_func_literal_is_not_an_empty_function(tmp_path):
    text = "package p\n\nfunc f() {\n\tgo func() {}()\n}\n"
    assert not [i for i in GoAnalyzer().analyze(_write(tmp_path, "l.go", text)).issues]


# --- go_god_function --------------------------------------------------------------


@needs_parser
@pytest.mark.parametrize(
    "span, found", [(GOD_FUNCTION_LINES, False), (GOD_FUNCTION_LINES + 1, True)]
)
def test_function_size_boundary(tmp_path, span, found):
    # span = lines from `func` to the closing brace
    text = "package p\n\n" + _func("f", span - 2)
    result = GoAnalyzer().analyze(_write(tmp_path, "g.go", text))
    assert (("go_god_function", "high", 3) in _issues(result)) is found
    assert result.max_function_lines == span


@needs_parser
def test_a_signature_over_several_lines_is_measured(tmp_path):
    text = "package p\n\n" + _func("f", GOD_FUNCTION_LINES, "(\n\ta int,\n\tb int,\n)")
    result = GoAnalyzer().analyze(_write(tmp_path, "s.go", text))
    assert ("go_god_function", "high", 3) in _issues(result)


@needs_parser
def test_a_generic_function_is_measured(tmp_path):
    text = "package p\n\n" + _func("f[T any]", GOD_FUNCTION_LINES, "(x T)")
    assert ("go_god_function", "high", 3) in _issues(
        GoAnalyzer().analyze(_write(tmp_path, "t.go", text))
    )


@needs_parser
def test_a_long_func_literal_is_not_reported_on_its_own(tmp_path):
    inner = "".join(f"\t\tcall({k})\n" for k in range(GOD_FUNCTION_LINES + 5))
    text = f"package p\n\nvar handler = func() {{\n{inner}}}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "h.go", text))
    assert not [i for i in result.issues if i.pattern_id == "go_god_function"]


# --- go_panic -------------------------------------------------------------------


@needs_parser
def test_panic_text_in_a_string_or_comment_is_not_a_call(tmp_path):
    text = 'package p\n\nfunc f() {\n\ts := "panic(1)"\n\t// panic(2)\n\tuse(s)\n}\n'
    assert not GoAnalyzer().analyze(_write(tmp_path, "p.go", text)).issues


@needs_parser
def test_panic_severity_keeps_the_file_order(tmp_path):
    text = "package p\n\nfunc f() {\n" + "".join(f"\tpanic({k})\n" for k in range(4)) + "}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "o.go", text))
    assert [i.severity for i in result.issues if i.pattern_id == "go_panic"] == [
        "medium",
        "medium",
        "critical",
        "critical",
    ]


# --- registry and the measurement ------------------------------------------------


def test_registry_says_whether_the_parser_is_installed():
    from slop_detector import language_registry

    assert language_registry.spec("go").ast_available() is go_analyzer._TS_AVAILABLE


def test_the_snapshot_environment_names_the_go_parser():
    from slop_detector.service import prove

    assert "tree_sitter_go" in prove._PARSERS


def test_fixture_is_unchanged():
    # the goldens above were written for these bytes
    import hashlib

    digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert digest == "1ea766c0ea56c551fd85bf1418b8e5117821d4d23388af8638d110fae0a1cf6e"


# --- review corrections (GO-F01..F04) -----------------------------------------

_TEXT_ONLY = (
    "package p\n\n"
    "func Take(s struct{}) int { return 1 }\n\n"
    "func r(w io.Writer) {\n"
    "\t_ = x\n"
    '\tfmt.Fprintf(w, "m")\n'
    "\tpanic := func(m string) {}\n"
    '\tpanic("m")\n'
    "}\n"
)


def test_regex_messages_claim_only_a_text_match(no_parser, tmp_path):
    # GO-F01: the regex reader reports these lines, but none is what the syntax tree
    # messages say (not an empty body, not a call, not stdout, not the built-in)
    result = GoAnalyzer().analyze(_write(tmp_path, "m.go", _TEXT_ONLY))
    by_rule = {i.pattern_id: i.message for i in result.issues}
    assert set(by_rule) == {"go_empty_func", "go_ignored_error", "go_fmt_print", "go_panic"}
    for message in by_rule.values():
        assert message.startswith("Text match (no syntax tree)") and "not established" in message
    assert "call result is explicitly discarded" not in by_rule["go_ignored_error"]
    assert "Print to standard output" not in by_rule["go_fmt_print"]
    assert "Empty function body" not in by_rule["go_empty_func"]


@needs_parser
def test_syntax_tree_messages_name_what_the_tree_established():
    result = GoAnalyzer().analyze(str(FIXTURE))
    for issue in result.issues:
        assert not issue.message.startswith("Text match")
    by_rule = {i.pattern_id: i.message for i in result.issues}
    assert "call result" in by_rule["go_ignored_error"]
    assert "standard output" in by_rule["go_fmt_print"]


def test_both_readers_share_rule_ids_and_severities(tmp_path):
    path = _write(tmp_path, "m.go", "package p\n\nfunc main() {\n\tpanic(1)\n}\n")
    regex = GoAnalyzer()._analyze_regex(path, Path(path).read_text(encoding="utf-8"))
    assert [(i.pattern_id, i.severity, i.line) for i in regex.issues] == [("go_panic", "medium", 4)]


@needs_parser
@pytest.mark.parametrize(
    "body, found",
    [
        ('\tpanic("x")', True),
        ('\tpanic := func(m string) {}\n\tpanic("x")', False),
        ('\tvar panic func(string)\n\tpanic("x")', False),
    ],
)
def test_a_local_named_panic_is_not_the_builtin(tmp_path, body, found):
    # GO-F02
    text = f"package p\n\nfunc run() {{\n{body}\n}}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "m.go", text))
    assert any(i.pattern_id == "go_panic" for i in result.issues) is found


@needs_parser
def test_a_parameter_named_panic_is_not_the_builtin(tmp_path):
    text = 'package p\n\nfunc run(panic func(string)) {\n\tpanic("x")\n}\n'
    assert not GoAnalyzer().analyze(_write(tmp_path, "m.go", text)).issues


@needs_parser
def test_a_package_level_panic_name_is_not_resolved(tmp_path):
    # documented L1 limit: only names declared in an enclosing function are checked
    text = 'package p\n\nvar panic = func(string) {}\n\nfunc run() {\n\tpanic("x")\n}\n'
    result = GoAnalyzer().analyze(_write(tmp_path, "m.go", text))
    assert [(i.pattern_id, i.line) for i in result.issues] == [("go_panic", 6)]


_OS_HEAD = 'package p\n\nimport (\n\t"fmt"\n\t"io"\n\tsys "os"\n)\n\n'


@needs_parser
@pytest.mark.parametrize(
    "body, found",
    [
        ('\tfmt.Fprintf(sys.Stdout, "m")', True),
        ('\tsys := struct{ Stdout io.Writer }{w}\n\tfmt.Fprintf(sys.Stdout, "m")', False),
    ],
)
def test_a_local_named_like_the_os_import_is_not_the_package(tmp_path, body, found):
    # GO-F03
    text = _OS_HEAD + f"func run(w io.Writer) {{\n{body}\n}}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "m.go", text))
    assert any(i.pattern_id == "go_fmt_print" for i in result.issues) is found


@needs_parser
@pytest.mark.parametrize(
    "body",
    [
        # a block-local fmt hides the package's fmt in the whole function
        '\tfmt.Println("real")\n\t{\n\t\tfmt := printer{}\n\t\tfmt.Println("custom")\n\t}',
        # a later declaration hides the earlier package use too
        '\tfmt.Println("real")\n\tfmt := printer{}\n\tfmt.Println("custom")',
    ],
)
def test_a_local_name_hides_the_package_in_the_whole_function(tmp_path, body):
    # documented L1 limit (GO-F03): names are collected per function, not per block
    # or position; the error is a missed finding, never an extra one
    text = 'package p\n\nimport "fmt"\n\n' + f"func run() {{\n{body}\n}}\n"
    assert not GoAnalyzer().analyze(_write(tmp_path, "m.go", text)).issues


_CLEAN = 'package p\n\nimport "fmt"\n\n// note bad\nfunc caf\u00e9() {\n\tfmt.Println("x")\n}\n'


@pytest.mark.parametrize("parser", [True, False])
def test_bom_crlf_invalid_bytes_and_unicode_give_the_clean_files_findings(
    tmp_path, monkeypatch, parser
):
    # GO-F04: the digest is of the raw bytes; the findings are of the read_source text
    if parser and not go_analyzer._TS_AVAILABLE:
        pytest.skip("needs tree-sitter-go")
    monkeypatch.setattr(go_analyzer, "_TS_AVAILABLE", parser)
    raw = b"\xef\xbb\xbf" + _CLEAN.encode("utf-8").replace(b"bad", b"\xffbad")
    raw = raw.replace(b"\n", b"\r\n")
    messy, clean = tmp_path / "messy.go", tmp_path / "clean.go"
    messy.write_bytes(raw)
    clean.write_bytes(_CLEAN.encode("utf-8"))
    a, b = GoAnalyzer().analyze(str(messy)), GoAnalyzer().analyze(str(clean))
    assert a.ast_mode is b.ast_mode is parser
    key = [(i.pattern_id, i.severity, i.line, i.message) for i in a.issues]
    assert key == [(i.pattern_id, i.severity, i.line, i.message) for i in b.issues]
    assert key and key[0][:3] == ("go_fmt_print", "medium", 7)
    assert a.source_sha256 == hashlib.sha256(raw).hexdigest() != b.source_sha256


@pytest.mark.parametrize("parser", [True, False])
def test_a_dropped_invalid_byte_can_join_tokens(tmp_path, monkeypatch, parser):
    # GO-F04: read_source drops invalid UTF-8, so `pa<0xff>nic(...)` is analyzed as
    # panic(...): the finding is of the normalized text, not of the raw bytes
    if parser and not go_analyzer._TS_AVAILABLE:
        pytest.skip("needs tree-sitter-go")
    monkeypatch.setattr(go_analyzer, "_TS_AVAILABLE", parser)
    path = tmp_path / "m.go"
    path.write_bytes(b'package p\n\nfunc run() {\n\tpa\xffnic("x")\n}\n')
    result = GoAnalyzer().analyze(str(path))
    assert result.ast_mode is parser
    assert [(i.pattern_id, i.line) for i in result.issues] == [("go_panic", 4)]


@needs_parser
def test_the_score_is_computed_from_the_syntax_tree_counts(tmp_path):
    # the fixture's score is capped at 100, so a file under the cap: one discarded
    # call result in otherwise plain code
    body = "".join(f"\tcall({k})\n" for k in range(30))
    text = f"package p\n\nfunc run() {{\n{body}\tv, _ := load()\n\tuse(v)\n}}\n"
    result = GoAnalyzer().analyze(_write(tmp_path, "m.go", text))
    assert result.ast_mode and result.ignored_error_count == 1
    counts = (
        result.ldr_equivalent,
        result.empty_func_count,
        result.panic_count,
        result.fmt_print_count,
        result.ignored_error_count,
        result.god_function_count,
        result.total_lines,
    )
    score = GoAnalyzer()._calc_slop_score(*counts)
    assert 0 < score < 100 and result.slop_score == score
    without = counts[:4] + (0,) + counts[5:]
    assert GoAnalyzer()._calc_slop_score(*without) != score
