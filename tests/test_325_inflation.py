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
    ],
)
def test_a_docstring_counts_however_many_lines_it_takes(code):
    assert _words(code) == ["robust"]


@pytest.mark.parametrize(
    "code",
    [
        'WORDS = [\n    "robust",\n    "scalable",\n]\n',
        "WORDS = (\n    'robust',\n    'scalable'\n)\n",
        'x = 1\n"robust"\n',  # a string that is not a docstring
    ],
)
def test_a_word_table_is_still_not_a_claim(code):
    assert _words(code) == []
