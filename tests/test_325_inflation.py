"""Inflation counts what a sentence claims (3.25.0).

The formula and the word list are the same; what changed is which hits are claims. Each
group holds what was counted wrongly and, beside it, what must stay as it was.
"""

from __future__ import annotations

import ast

import pytest

from slop_detector.config import Config
from slop_detector.metrics.inflation import InflationCalculator


def _words(code):
    return InflationCalculator(Config()).calculate("m.py", code, ast.parse(code)).jargon_found


# -- I1. a negated word is not a claim -----------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "This is not robust",
        "This isn't robust",
        "There is no robust way to tell them apart",
        "Works without a robust parser",
        "This is not 100% robust for nested names",
        "It is fast, but not robust",
        "Use the fallback instead of the robust parser",
        "NOT ROBUST",
    ],
)
@pytest.mark.parametrize("form", ["# {}\nx = 1\n", 'x = g("{}")\n', '"""Title.\n\n{}\n"""\n'])
def test_a_negated_word_is_not_a_claim(text, form):
    assert _words(form.format(text)) == []


def test_a_negation_covers_its_whole_clause():
    assert _words("# not robust or scalable\nx = 1\n") == []


@pytest.mark.parametrize(
    "text",
    [
        "Robust parser",
        "Not only robust",
        "It is not just robust",
        "Not merely a robust parser",
        "No dependencies, robust",
        "Does not block. Robust",
        "Never fails: robust",
        "Not the fastest but robust",
        "Robust, not fast",
        "A notable robust parser",
    ],
)
def test_any_other_sentence_still_claims(text):
    assert _words(f"# {text}\nx = 1\n") == ["robust"]


def test_not_in_the_code_beside_a_string_is_no_negation():
    assert _words('ok = "a" not in w and g("a robust parser")\n') == ["robust"]


def test_a_negation_is_read_in_the_string_that_holds_the_word():
    assert _words('ok = w not in "robust parser"\n') == ["robust"]
    assert _words('x = g("not robust", "b")\n') == []


def test_only_the_negated_word_is_left_out():
    assert _words("# not robust, but scalable\nx = 1\n") == ["scalable"]


@pytest.mark.parametrize(
    "code",
    [
        'x = g("this mode is not fully "\n      "optimized yet")\n',
        'x = g(f"{a.b} mode is not fully "\n      f"optimized yet")\n',
        'x = g("this is not "\n      "in any way "\n      "robust")\n',
        '"""Title.\n\nThis parser is not\nrobust to nesting.\n"""\n',
        'def f():\n    """Title.\n\n    This parser is not\n    robust to nesting.\n    """\n',
        "# This parser is not\n# robust to nesting.\nx = 1\n",
        "def f():\n    # This parser is not\n    # really robust to nesting.\n    return 1\n",
        'x = g(f"not {name.first} robust")\n',
    ],
)
def test_a_negation_reaches_over_a_line_break(code):
    assert _words(code) == []


@pytest.mark.parametrize(
    "code",
    [
        'x = g("this is not. "\n      "robust parser")\n',  # the clause ended
        'x = g("this is not", "robust parser")\n',  # another string
        'x = g("this is not",\n      "robust parser")\n',
        'x = g("not here\\n"\n      "robust parser")\n',  # its reader sees two lines
        '"""Does not block\n\nrobust parser\n"""\n',  # another paragraph
        '"""It does not\nblock, a robust parser\n"""\n',  # the clause ended on this line
        '"""Title.\n\n- does not block\n- robust parser\n"""\n',  # another list item
        '"""Title.\n\n1. does not block\n2. robust parser\n"""\n',
        '"""Does not block\nRobust parser\n"""\n',  # a new sentence
        "# does not block\n\n# robust parser\nx = 1\n",
        "x = 1  # does not block\n# robust parser\n",  # a remark on the line it stands on
        "# does not block\nx = 1  # robust parser\n",
        "# not here\nx = g('robust parser')\n",
        "# not only\n# robust\nx = 1\n",
    ],
)
def test_a_negation_of_something_else_does_not(code):
    assert _words(code) == ["robust"]


# -- I7. a name is not a claim -------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        'x = g("robust/tools/build.py")\n',  # a string without a space is a value
        'x = g("team/model-3-robust")\n',
        'mode = "robust"\n',
        'if mode == "sh-robust":\n    pass\n',
        'x = f"{root}/robust/{name}"\n',
        'x = g("Build it with robust/tools/build.py first")\n',
        'x = g("They land in robust/models/ here")\n',
        'x = g("see https://robust.example.org/a now")\n',
        'x = g("cd /srv/robust now")\n',
        "# same as robust/tools/build.py, here\nx = 1\n",
        '"""Copied from ``robust/tools`` and `robust`."""\n',
    ],
)
def test_a_name_that_holds_the_word_is_not_a_claim(code):
    assert _words(code) == []


@pytest.mark.parametrize(
    "code",
    [
        '"""Robust."""\n',  # a docstring is prose, also with one word
        "# Robust\nx = 1\n",
        'x = g("a fast/robust parser")\n',
        'x = g("a fast/robust/small parser")\n',
        'x = g("a robust parser for a/b.py")\n',
        'x = g("the parser is robust.")\n',
        '"""A robust parser of `a` and `b`."""\n',
        '"""`a` robust `b`"""\n',
        'x = g("memory-robust parser")\n',
        'x = g("a "\n      "robust "\n      "parser")\n',  # one string, with spaces
        'x = g("a "\n      "robust")\n',
    ],
)
def test_a_word_beside_a_name_still_claims(code):
    assert _words(code) == ["robust"]


@pytest.mark.parametrize(
    "text",
    [
        "run optimized/tools/build.py\\nand wait",
        "run it:\\n\\toptimized/tools/build.py\\n",
        "It is\\nnot robust at all",
        "Done.\\n\\tIt is not robust",
        "wrong with mode='sh-optimized' set",
        "wrong with mode=optimized set",
        "run it with --mode=optimized please",
    ],
)
@pytest.mark.parametrize("form", ['raise E("{}")\n', 'raise E(f"{}")\n', 'def f():\n    "{}"\n'])
def test_a_line_break_written_in_a_string_and_a_value_leave_a_name_a_name(form, text):
    assert _words(form.format(text)) == []


@pytest.mark.parametrize(
    "text",
    [
        "Header\\nRobust and fast",
        "Header\\n\\trobust and fast",
        "Not cached\\nA robust service",
        "It does not fail\\nrobust service",
        "see tools/build.py\\nfor a robust one",
        "x = 'a robust one'",
        "robust = 'yes, it is'",
        "note=[robust and fast]",
    ],
)
@pytest.mark.parametrize("form", ['raise E("{}")\n', 'raise E(f"{}")\n', 'def f():\n    "{}"\n'])
def test_a_claim_after_a_written_line_break_is_a_claim(form, text):
    assert _words(form.format(text)) == ["robust"]


def test_a_keyword_argument_without_spaces_still_claims():
    assert _words('f(d="Robust service here")\n') == ["robust"]


def test_several_words_in_braces_are_no_value():
    assert _words('raise E("note={robust service}")\n') == ["robust"]


def test_a_written_line_break_moves_no_column():
    entry = "a" + "\\n" * 12
    assert _words(f'f(["{entry}"], "robust service")\n') == ["robust"]


SPACES = {"tab": ("\\t", "\t"), "two tabs": ("\\t\\t", "\t\t")}


@pytest.mark.parametrize("prefix", ["", "f"])
@pytest.mark.parametrize("name", ["tab", "two tabs"])
@pytest.mark.parametrize(
    "text",
    ["The parser is not{}robust.", "This is{}robust.", "Not only{}robust.", "It ends.{}robust one"],
)
def test_a_written_tab_reads_like_a_real_one(text, name, prefix):
    written, real = SPACES[name]
    code = 'x = {}"""{}"""\n'
    assert _words(code.format(prefix, text.format(written))) == _words(
        code.format(prefix, text.format(real))
    )


@pytest.mark.parametrize("before", ["is not", "isn't", "is not a", "It does not have the"])
@pytest.mark.parametrize("gap", ["\\n", "\\r\\n", "\\n  ", " \\n\\t", "\\t\\n"])
def test_a_sentence_that_asks_for_a_word_goes_on_after_a_written_line_break(before, gap):
    assert _words(f'raise E("This {before}{gap}robust one")\n') == []


@pytest.mark.parametrize(
    "path",
    [
        r"C:\temp\optimized\tools",
        r"C:\temp\new\robust.py",
        r"d:\robust",
        "C:/robust/tools",
        r"tools\robust.py",
        r"..\tools\optimized\notes.txt",
    ],
)
def test_a_windows_path_is_a_name(path):
    assert _words(f"# see {path} for it\nx = 1\n") == []
    assert _words(f'raise E(r"see {path}, please")\n') == []
    assert _words(f'raise E("see " "the " {("see " + path + " now")!r})\n') == []


@pytest.mark.parametrize(
    "text", [r"a \robust one", r"fast\robust one", "note:robust one", r"ab:\robust"]
)
def test_a_backslash_alone_makes_no_path(text):
    assert _words(f"# {text}\nx = 1\n") == ["robust"]


def test_a_name_beside_a_string_is_code():
    assert _words('x = robust + "a\\n" + robust\n') == []


def test_an_empty_line_written_in_a_string_ends_the_sentence():
    assert _words('raise E("It is not\\n\\nrobust one")\n') == ["robust"]


@pytest.mark.parametrize(
    "code",
    [
        "# regex \\toptimized\nx = 1\n",
        "# split at \\nrobust\nx = 1\n",
        'x = r"""Header\\nRobust one"""\n',
        'x = rf"""Header\\nRobust one"""\n',
        'x = Rb"""Header\\nRobust one"""\n',
        'x = bR"""Header\\nRobust one"""\n',
        'x = fr"""Header\\nRobust one"""\n',
        'x = [r"Header\\nRobust one", "a\\n"]\n',
        'x = ["a\\n", r"Header\\nRobust one"]\n',
    ],
)
def test_a_comment_and_a_raw_string_hold_no_line_break(code):
    assert _words(code) == []


def test_a_raw_string_inside_a_field_leaves_the_string_around_it_as_it_is():
    assert _words("x = f\"{re.sub(r'x', '', y)}\\nRobust one\"\n") == ["robust"]
    assert _words("x = f\"{rf'{y}'}\\nRobust one\"\n") == ["robust"]
    assert _words('x = rf"{y}\\nRobust one"\n') == []


@pytest.mark.parametrize(
    "text",
    [
        "Our engine is 100%=robust, even under load.",
        "speed==robust parser",
        "a =robust one",
        "100=robust",
    ],
)
def test_only_a_name_has_a_value(text):
    assert _words(f'"""{text}"""\n') == ["robust"]


@pytest.mark.parametrize("text", ["set mode='optimized' now", "set cfg.mode=optimized now"])
def test_the_value_of_a_name_is_still_no_claim(text):
    assert _words(f'"""{text}"""\n') == []


def test_an_escaped_backslash_is_no_line_break():
    assert _words('raise E("not a \\\\ robust service")\n') == []
    assert _words('raise E("a \\\\robust service")\n') == ["robust"]
    assert _words('raise E("not with \\\\ or \\" robust service")\n') == []


# -- I2. a docstring on one line -----------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        '"""A robust parser."""\n',
        "'''A robust parser.'''\n",
        'def f():\n    """A robust parser."""\n    return 1\n',
        'class C:\n    "A robust parser."\n',
        'def f():\n    """\n    A robust parser.\n    """\n    return 1\n',
        'x = 1\n"A robust value."\n',  # one that documents an attribute
        'x = 1\n"""\nA robust value.\n"""\n',
    ],
)
def test_a_docstring_counts_however_many_lines_it_takes(code):
    assert _words(code) == ["robust"]


@pytest.mark.parametrize(
    "code",
    [
        'WORDS = [\n    "robust",\n    "scalable",\n]\n',
        "WORDS = (\n    'robust',\n    'scalable'\n)\n",
    ],
)
def test_a_word_table_is_still_not_a_claim(code):
    assert _words(code) == []


# -- I4. the layout of a string does not decide what it claims ------------------------------


@pytest.mark.parametrize(
    "one_line, wrapped",
    [
        ('log("a robust engine")\n', 'log(\n    "a robust engine"\n)\n'),
        ('log("a robust engine", x)\n', 'log(\n    "a robust engine",\n    x,\n)\n'),
        ('t = "a robust engine"\n', 't = (\n    "a robust engine"\n)\n'),
        ('f(help_text="a robust engine")\n', 'f(\n    help_text=\n    "a robust engine"\n)\n'),
    ],
    ids=["call", "call-more", "assigned", "keyword"],
)
def test_a_wrapped_claim_is_the_same_claim(one_line, wrapped):
    assert _words(one_line) == _words(wrapped) == ["robust"]


@pytest.mark.parametrize("quote", ["[{}]", "({})", "{{{}}}"], ids=["list", "tuple", "set"])
def test_an_entry_of_a_word_table_is_data_in_either_layout(quote):
    assert _words("w = " + quote.format('"robust", "scalable"') + "\n") == []
    assert _words("w = " + quote.format('\n    "robust",\n    "scalable",\n') + "\n") == []


def test_only_the_entry_itself_is_data():
    assert _words('w = [f("a robust parser"), "x"]\n') == ["robust"]
    assert _words('w = ["x"]  # robust\n') == ["robust"]


def test_an_entry_written_in_parts_is_one_entry():
    assert _words('w = [\n    "robust "\n    "and scalable",\n    f"optimized {x}",\n]\n') == []


# -- I5. a library supports only what its use shows -----------------------------------------


def _unsupported(code):
    result = InflationCalculator(Config()).calculate("m.py", code, ast.parse(code))
    return [d["word"] for d in result.jargon_details if not d["justified"]]


ASYNC = "import asyncio\n\n\nasync def f(x):\n    # {}\n    await asyncio.gather(*x)\n"
CACHED = "from functools import lru_cache\n\n\n@lru_cache\ndef f(x):\n    # {}\n    return x\n"


@pytest.mark.parametrize(
    "code, word", [(ASYNC, "scalable"), (CACHED, "optimized"), (CACHED, "performant")]
)
def test_concurrency_and_caching_support_a_claim_of_speed(code, word):
    assert _unsupported(code.format(word)) == []


@pytest.mark.parametrize(
    "code, word",
    [
        (code, word)
        for code, category in ((ASYNC, "architecture"), (CACHED, "quality"))
        for word in InflationCalculator.JARGON[category]
        if word not in ("scalable", "optimized", "performant")
    ],
)
def test_they_support_no_other_claim(code, word):
    assert _unsupported(code.format(word)) == [word]


def test_the_entries_of_a_dict_are_data_in_either_layout():
    assert _words('d = {"robust": 1, "x": 2}\n') == []
    assert _words('d = {"text": "a comprehensive library"}\n') == []
    assert _words('d = {\n    "text": "a comprehensive library",\n}\n') == []
    assert _words('d = {"a": f("a robust parser")}  # scalable\n') == ["scalable", "robust"]


# -- I6. an option name is not a claim ------------------------------------------------------


@pytest.mark.parametrize("text", ["--fault-tolerant", "run --fault-tolerant now", "'--robust'"])
def test_a_command_line_option_is_not_a_claim(text):
    assert _words(f"# {text}\nx = 1\n") == []
    assert _words(f"cmd = {text!r}\n") == []


@pytest.mark.parametrize("text", ["fast -- robust", "fast--robust", "- robust", "-robust"])
def test_a_dash_is_not_an_option(text):
    assert _words(f"# {text}\nx = 1\n") == ["robust"]


def test_an_option_can_start_a_line_of_a_docstring():
    assert _words('"""Usage.\n\n--robust\n"""\n') == []
