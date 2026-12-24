"""DDC counts an import as used where the code uses it (3.25.0).

The formula and the weights are the same; what changed is the count they read. Each group
holds what was counted wrongly and, beside it, what must stay as it was.
"""

from __future__ import annotations

import ast

import pytest

from slop_detector.config import Config
from slop_detector.metrics.ddc import DDCCalculator


def _ddc(code):
    return DDCCalculator(Config()).calculate("m.py", code, ast.parse(code))


def _unused(code):
    return _ddc(code).unused


# -- D1. default values --------------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "import os\n\ndef f(p=os.sep):\n    return p\n",
        "import os\n\nasync def f(p=os.sep):\n    return p\n",
        "import os\n\ndef f(*, p=os.sep):\n    return p\n",
        "import os\n\ndef f(a, *, q, p=os.sep):\n    return p\n",
        "import os\n\nclass C:\n    def f(self, p=os.path.join('a', 'b')):\n        return p\n",
        "from os import sep\n\ndef f(p: str = sep):\n    return p\n",
    ],
)
def test_an_import_used_in_a_default_is_used(code):
    assert _ddc(code).actually_used == ["os"] and _unused(code) == []


def test_an_import_beside_a_default_is_still_unused():
    assert _unused("import os\nimport sys\n\ndef f(p=os.sep):\n    return p\n") == ["sys"]


def test_an_annotation_is_still_not_a_use():
    result = _ddc(
        "import os\n\ndef f(p: os.PathLike, *a: os.PathLike, k: os.PathLike = 1) -> os.PathLike:\n    return p\n"
    )
    assert result.actually_used == [] and result.unused == [] and result.runtime_import_count == 0


# -- D2. __all__ ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exports",
    [
        "__all__ = ['sep']",
        "__all__: list = ['sep']",
        "__all__ = []\n__all__ += ['sep']",
        "try:\n    __all__ = ('sep',)\nexcept NameError:\n    pass",
    ],
)
def test_a_name_in_dunder_all_is_not_unused(exports):
    assert _unused(f"from os import sep\nimport sys\n\n{exports}\n") == ["sys"]


def test_another_list_does_not_export():
    assert _unused("from os import sep\n\nnames: list = ['sep']\nnames += ['sep']\n") == ["os"]


# -- D3. TYPE_CHECKING ---------------------------------------------------------------------


@pytest.mark.parametrize("test", ["TYPE_CHECKING", "typing.TYPE_CHECKING", "t.TYPE_CHECKING"])
def test_an_import_for_the_type_checker_is_left_out(test):
    result = _ddc(
        f"import typing\nimport typing as t\nfrom typing import TYPE_CHECKING\n\nif {test}:\n    import os\n"
    )
    assert result.unused == [] and result.runtime_import_count == 0


def test_the_else_branch_runs():
    code = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    import os\nelse:\n    import json\n"
    assert _unused(code) == ["json"]
    assert _unused(code + "\nprint(json.dumps(1))\n") == []


# -- D5. annotations written as strings ----------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "import os\n\ndef f(p: 'os.PathLike'):\n    return p\n",
        "import os\n\ndef f(p) -> 'os.PathLike':\n    return p\n",
        "import os\n\nasync def f(p) -> 'os.PathLike':\n    return p\n",
        "import os\n\nx: 'os.PathLike' = 1\n",
        "import os\nfrom typing import Optional\n\ndef f(p: Optional['os.PathLike']):\n    return p\n",
        "import os\n\ndef f(p: 'dict[str, os.PathLike]'):\n    return p\n",
    ],
)
def test_a_string_annotation_is_an_annotation(code):
    result = _ddc(code)
    assert result.unused == [] and result.actually_used == [] and result.runtime_import_count == 0


@pytest.mark.parametrize(
    "code",
    [
        "import os\n\nx = 'os.PathLike'\n",  # a string that is not an annotation
        "import os\n\ndef f(p='os.sep'):\n    return p\n",
        "import os\nfrom typing import Literal\n\ndef f(p: Literal['os']):\n    return p\n",
        "import os\nimport typing\n\ndef f(p: typing.Literal['os']):\n    return p\n",
        "import os\n\ndef f(p: 'not an expression'):\n    return p\n",
        "import os\n\ndef f(p: 'os.('):\n    return p\n",  # does not parse
    ],
)
def test_any_other_string_is_not(code):
    assert _unused(code) == ["os"]


# -- D6. noqa on an import over several lines ----------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "from os import sep  # noqa: F401\n",
        "from os import (  # noqa: F401\n    sep,\n)\n",
        "from os import (\n    sep,  # noqa: F401\n)\n",
        "from os import (\n    sep,\n)  # noqa: E402, F401\n",
        "import os  # noqa: F401\n",
        "import os.path  # noqa: F401\n",
        "import os.path as p  # noqa: F401\n",
        "try:\n    import os  # noqa: F401\nexcept ImportError:\n    pass\n",
    ],
)
def test_noqa_marks_the_whole_import(code):
    assert _unused(code + "import sys\n") == ["sys"]


def test_a_form_feed_does_not_move_the_lines():
    assert _unused("x = 1\n\x0c\nfrom os import sep  # noqa: F401\nimport sys\n") == ["sys"]


def test_one_noqa_line_marks_every_module_it_imports():
    assert _unused("import os, json  # noqa: F401\nimport sys\n") == ["sys"]


@pytest.mark.parametrize(
    "code",
    [
        "from os import (\n    sep,\n)\n# noqa: F401\n",
        "from os import sep  # noqa: E402\n",
        "from os import sep  # noqa: E402\nx = 'F401'\n",
        "x = 1  # noqa: F401\nfrom os import sep\n",
    ],
)
def test_a_noqa_elsewhere_marks_nothing(code):
    assert _unused(code) == ["os"]


# -- an optional import with a fallback ----------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "try:\n    from os import sep\nexcept ImportError:\n    sep = None\n",
        "try:\n    import os\nexcept ImportError:\n    os = None\n",
    ],
)
def test_an_optional_import_with_a_fallback_is_not_unused(code):
    """The module never reads it, but this is how a module offers an optional name to the ones
    that import it. One file does not tell that from a forgotten import."""
    assert _unused(code) == []


def test_an_optional_import_without_one_is():
    assert _unused("try:\n    import os\nexcept ImportError:\n    pass\n") == ["os"]
