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
    assert _words('ok = "a" not in w and g("robust")\n') == ["robust"]


def test_a_negation_is_read_in_the_string_that_holds_the_word():
    assert _words('ok = w not in "robust parser"\n') == ["robust"]
    assert _words('x = g("not robust", "b")\n') == []


def test_only_the_negated_word_is_left_out():
    assert _words("# not robust, but scalable\nx = 1\n") == ["scalable"]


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
    assert _words('w = [f("robust"), "x"]\n') == ["robust"]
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
    assert _words('d = {"a": f("robust")}  # scalable\n') == ["scalable", "robust"]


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
