"""Line numbers and comments are those of the syntax tree (3.25.0).

`str.splitlines()` also breaks at a form feed and other separators Python does not end a
line at, and a line of a string that starts with `#` is text. Each group holds what was
read wrongly and, beside it, what must stay as it was.
"""

from __future__ import annotations

import ast

import pytest

from slop_detector.config import Config
from slop_detector.core import SlopDetector
from slop_detector.metrics.inflation import InflationCalculator
from slop_detector.metrics.ldr import LDRCalculator

# Characters str.splitlines() breaks at and Python does not.
SEPARATORS = ["\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]
IDS = [f"{ord(c):04x}" for c in SEPARATORS]


def _scan(code):
    return SlopDetector().analyze_code_string(code, filename="m.py")


def _found(code):
    return [(i.pattern_id, i.line) for i in _scan(code).pattern_issues]


def _head(char):
    return f"import os\n# a{char}b{char}c{char}d\n"


# -- N1. a character that ends no line -----------------------------------------------------

BARE = "\n\ndef f(x):\n    try:\n        return os.stat(x)\n{}    except:\n        return None\n"
ELIF = "\n\ndef f(a):\n    if a == 0:\n        return os\n" + "".join(
    f"    elif a == {i}:\n        return {i}\n" for i in range(1, 9)
)


@pytest.mark.parametrize("char", SEPARATORS, ids=IDS)
def test_a_suppression_still_covers_the_next_line(char):
    directive = "    # slop-disable-next-line bare_except\n"
    assert _found(_head("") + BARE.format(directive)) == []
    assert _found(_head(char) + BARE.format(directive)) == []


@pytest.mark.parametrize("char", SEPARATORS, ids=IDS)
def test_a_finding_keeps_the_text_of_its_line(char):
    plain, other = (_scan(_head(c) + BARE.format("")).pattern_issues for c in ("", char))
    assert [i.pattern_id for i in plain] == [i.pattern_id for i in other] == ["bare_except"]
    assert plain[0].fingerprint == other[0].fingerprint is not None


@pytest.mark.parametrize("char", SEPARATORS, ids=IDS)
def test_a_claim_after_it_is_still_read(char):
    code = _head(char) + '\n\ndef g():\n    log("a robust engine")\n'
    result = InflationCalculator(Config()).calculate("m.py", code, ast.parse(code))
    assert [(d["word"], d["line"]) for d in result.jargon_details] == [("robust", 6)]


@pytest.mark.parametrize("char", SEPARATORS, ids=IDS)
def test_an_elif_after_it_is_still_no_nesting(char):
    assert _found(_head(char) + ELIF) == _found(_head("") + ELIF)


@pytest.mark.parametrize("char", SEPARATORS, ids=IDS)
def test_a_comment_that_explains_an_empty_body_is_still_read(char):
    code = "\n\nclass A:\n    @os.register\n    def f(self, x):\n        # nothing to do\n        pass\n"
    assert _found(_head("") + code) == _found(_head(char) + code) == []
    assert _found(_head("") + code.replace("# nothing to do", "# x")) != []


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_every_line_end_of_python_is_one(end):
    code = (_head("") + BARE.format("")).replace("\n", end)
    result = LDRCalculator(Config()).calculate("m.py", code, ast.parse(code))
    assert (result.total_lines, result.empty_lines) == (6, 0)


# -- N2. a line of a string that starts with a hash ----------------------------------------

TEXT = 'T = """\nselect 1\n# heading\n# more\n"""\n'


def _lines(code):
    return LDRCalculator(Config()).calculate("m.py", code, ast.parse(code)).total_lines


def test_a_hash_line_of_a_string_is_a_line_of_the_string():
    assert _lines(TEXT) == 5
    assert _lines(TEXT.replace("# ", "- ")) == 5
    assert _lines("x = 1\n" + TEXT.replace('"""\ns', 'f"""\n{x} s')) == 6


def test_the_last_line_of_a_string_is_one_too():
    assert _lines('T = """\nselect 1\n# end"""\n') == 3
    assert _lines('x = 1\nT = f"""{x}\n# end"""\n') == 3


def test_a_comment_is_still_no_line():
    assert _lines("# a\nx = 1\n    # b\ny = 2\n") == 2
    assert _lines('x = (\n    "a"\n    # between two parts of one string\n    "b"\n)\n') == 4
    assert _lines('x = [\n    """a\n# text\n""",\n    # comment\n]\n') == 5


def test_the_same_lines_weigh_a_claim():
    pad = "".join(f"y{i} = {i}\n" for i in range(20))
    text = 'T = """\n' + "# x\n" * 20 + '"""\n'
    words = 'log("a robust engine")\n'
    scores = [
        InflationCalculator(Config()).calculate("m.py", code, ast.parse(code)).inflation_score
        for code in (words + pad + text, words + pad + text.replace("# x", "- x"))
    ]
    assert scores[0] == scores[1]


def test_a_directive_quoted_in_a_string_is_not_one():
    doc = '"""Usage.\n\n    # slop-disable bare_except\n"""\nimport os\n'
    assert [p for p, _ in _found(doc + BARE.format(""))] == ["bare_except"]
    real = "# slop-disable bare_except\nimport os\n"
    assert _found(real + BARE.format("")) == []


# -- N3. what raising NotImplementedError looks like ---------------------------------------


@pytest.mark.parametrize(
    "stmt, stub",
    [
        ("raise NotImplementedError", True),
        ('raise NotImplementedError("later")', True),
        ("raise NotImplementedError from None", True),
        ('raise ValueError("NotImplementedError")', False),
        ("raise NotImplementedErrors", False),
        ("raise", False),
    ],
)
def test_every_reader_agrees_on_the_statement(stmt, stub):
    from slop_detector.claims import _is_stub
    from slop_detector.operations_cleanup import _is_stub_function
    from slop_detector.patterns.ignored_parameter import _is_stub_body
    from slop_detector.semantic import _left_to_subclasses

    code = f"def f(a):\n    {stmt}\n"
    readers = (_is_stub, _is_stub_function, _is_stub_body, _left_to_subclasses)
    assert [bool(read(ast.parse(code).body[0])) for read in readers] == [stub] * 4
    assert ("not_implemented" in [p for p, _ in _found(code)]) is stub
    empty = LDRCalculator(Config()).calculate("m.py", code, ast.parse(code)).empty_lines
    assert empty == (1 if stub else 0)


# -- N4. the other languages count lines the same way --------------------------------------

OTHERS = {
    "go": 'package a\n// x{}y\n\nfunc F() {{\n\t// TODO: finish\n\tpanic("not implemented")\n}}\n',
    "js": "const a = 1;\n// x{}y\nfunction f() {{\n  // TODO: finish\n  console.log(a);\n}}\n",
    "rs": "// x{}y\nfn f() {{\n    // TODO: finish\n    todo!();\n}}\n",
}


@pytest.mark.parametrize("char", SEPARATORS, ids=IDS)
@pytest.mark.parametrize("ext", sorted(OTHERS))
def test_other_languages_keep_the_line_and_its_text(ext, char, tmp_path):
    from slop_detector.languages.go_analyzer import GoAnalyzer
    from slop_detector.languages.js_analyzer import JSAnalyzer
    from slop_detector.languages.rust_analyzer import RustAnalyzer

    analyzer = {"go": GoAnalyzer, "js": JSAnalyzer, "rs": RustAnalyzer}[ext]
    seen = []
    for name, between in (("plain", ""), ("other", char)):
        path = tmp_path / f"{name}.{ext}"
        path.write_bytes(OTHERS[ext].format(between).encode("utf-8"))
        found = analyzer().analyze(str(path)).issues
        seen.append([(i.pattern_id, i.line, i.fingerprint) for i in found])
    assert seen[0] == seen[1] != []
