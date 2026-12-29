"""DDC counts an import as used where the code uses it (3.25.0).

The formula and the weights are the same; what changed is the count they read. Each group
holds what was counted wrongly and, beside it, what must stay as it was.
"""

from __future__ import annotations

import ast
import sys

import pytest

from slop_detector.config import Config
from slop_detector.core import SlopDetector
from slop_detector.file_role import classify_file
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


@pytest.mark.parametrize(
    "code",
    [
        "from typing import TypeVar\n\nT = TypeVar('T', bound='os.PathLike | str')\n",
        "import typing\n\nT = typing.TypeVar('T', 'os.PathLike', str)\n",
        "import typing_extensions as te\n\nT = te.TypeVar('T', default='os.PathLike')\n",
        "from typing import cast as c\n\ndef f(x):\n    return c('os.PathLike', x)\n",
        "from typing import NewType\n\nP = NewType('P', 'os.PathLike')\n",
        "from typing import Optional\n\nP = Optional['os.PathLike']\n",
        "import typing as t\n\nP = t.Dict[str, t.List['os.PathLike']]\n",
        "from typing import TypeAlias\n\nP: TypeAlias = 'os.PathLike'\n",
        "from typing import TypedDict\n\nD = TypedDict('D', {'p': 'os.PathLike'})\n",
        "from typing import NamedTuple\n\nN = NamedTuple('N', [('p', 'os.PathLike')])\n",
        "from typing import Annotated\n\ndef f(p: Annotated['os.PathLike', 'text']): ...\n",
    ],
)
def test_a_string_where_typing_expects_a_type_is_an_annotation(code):
    result = _ddc("import os\n" + code)
    assert result.unused == [] and result.actually_used == [] and result.runtime_import_count == 0


@pytest.mark.parametrize(
    "code",
    [
        "from typing import TypeVar\n\nT = TypeVar('os')\n",  # the name of the variable
        "from typing import cast\n\nx = cast(str, 'os')\n",  # the value
        "from typing import Literal\n\nP = Literal['os']\n",
        "from typing import Annotated\n\nP = Annotated[int, 'os']\n",  # any metadata
        "from typing import Annotated\n\ndef f(p: Annotated[int, 'os']): ...\n",
        "from typing import TypedDict\n\nD = TypedDict('D', {'os': int})\n",  # a key
        "from db import cast\n\nx = cast('os', 1)\n",  # another cast
        "x = {}['os']\n",
        "x: str = 'os'\n",
    ],
)
def test_any_other_string_beside_a_type_is_not(code):
    assert "os" in _unused("import os\n" + code)


def test_a_name_typing_reads_when_the_module_runs_is_used():
    code = "import os\nfrom typing import TypeVar\n\nT = TypeVar('T', bound=os.PathLike)\n"
    assert _ddc(code).actually_used == ["os"]


@pytest.mark.skipif(sys.version_info < (3, 12), reason="type parameters are Python 3.12 syntax")
@pytest.mark.parametrize(
    "code",
    [
        "def f[T: os.PathLike](x: T): ...\n",
        "async def f[T: (os.PathLike, str)](x: T): ...\n",
        "def f[T: 'os.PathLike'](x: T): ...\n",
        "class C[T: os.PathLike]: ...\n",
        "type P = os.PathLike\n",
        "type P[T: os.PathLike] = list[T]\n",
        "type P = 'os.PathLike'\n",
    ],
)
def test_the_bound_of_a_type_parameter_is_an_annotation(code):
    """Python evaluates it only when asked for, as it does an annotation."""
    result = _ddc("import os\n" + code)
    assert result.unused == [] and result.actually_used == [] and result.runtime_import_count == 0


@pytest.mark.skipif(sys.version_info < (3, 13), reason="defaults are Python 3.13 syntax")
@pytest.mark.parametrize(
    "head", ["def f[{}](x): ...\n", "class C[{}]: ...\n", "type P[{}] = int\n"]
)
@pytest.mark.parametrize(
    "kind", ["T = {}", "T: int = {}", "*T = *tuple[{}]", "*T = {}", "**T = [{}]"]
)
@pytest.mark.parametrize("name", ["os.PathLike", "'os.PathLike'", "list['os.PathLike']"])
def test_the_default_of_every_kind_of_type_parameter_is_an_annotation(head, kind, name):
    result = _ddc("import os\n" + head.format(kind.format(name)))
    assert result.unused == [] and result.actually_used == [] and result.runtime_import_count == 0


@pytest.mark.parametrize(
    "call",
    [
        "TypeVarTuple('T', default='tuple[os.PathLike]')",
        "ParamSpec('T', default=['os.PathLike'])",
        "ParamSpec('T', bound='os.PathLike')",
        "TypeAliasType('T', 'os.PathLike')",
        "TypeAliasType('T', value='os.PathLike')",
        "NewType('T', tp='os.PathLike')",
        "cast(typ='os.PathLike', val=1)",
        "cast(val=1, typ='os.PathLike')",
        "assert_type(1, 'os.PathLike')",
        "assert_type(val=1, typ='os.PathLike')",
        "ForwardRef('os.PathLike')",
        "ForwardRef(arg='os.PathLike')",
        "NamedTuple('T', fields=[('a', 'os.PathLike')])",
        "NamedTuple('T', [['a', 'os.PathLike']])",
        "NamedTuple('T', (('a', 'os.PathLike'),))",
        "TypedDict('T', fields={'a': 'os.PathLike'})",
    ],
)
def test_a_string_that_typing_takes_as_a_type_is_one_also_by_keyword(call):
    name = call.split("(")[0]
    assert _unused(f"import os\nfrom typing import {name}\n\nT = {call}\n") == []


@pytest.mark.parametrize(
    "call",
    [
        "TypeVar('os')",
        "TypeAliasType('os', int)",
        "NewType('os', int)",
        "NewType(name='os', tp=int)",
        "cast(int, 'os')",
        "cast(typ=int, val='os')",
        "assert_type('os', str)",
        "TypedDict('os', {'os': int})",
        "NamedTuple('os', [('os', int)])",
        "NamedTuple('os', [['os', int]])",
        "NamedTuple('T', [('os',), ()])",
    ],
)
def test_any_other_string_given_to_typing_is_text(call):
    name = call.split("(")[0]
    assert _unused(f"import os\nfrom typing import {name}\n\nT = {call}\n") == ["os"]


# -- D11. a type parameter with the name of an import --------------------------------------


@pytest.mark.skipif(sys.version_info < (3, 12), reason="type parameters are Python 3.12 syntax")
@pytest.mark.parametrize(
    "code",
    [
        "def f[os](x: os) -> os: return x\n",
        "async def f[os](x): return os\n",
        "def f[os: os](x): ...\n",
        "def f[os, T: list[os]](x: T): ...\n",
        "def f[*os](*x: *os): ...\n",
        "def f[**os](x: os.args): ...\n",
        "def f[os](x):\n    def g(): return os\n    return g\n",
        "class C[os]:\n    x: os\n",
        "class C[os](list[os]): ...\n",
        "class C[os](metaclass=os): ...\n",
        "class C[os]:\n    x = os\n",
        "class C[os]:\n    def f(self, x: os) -> os: return os\n",
        "type P[os] = list[os]\n",
    ],
)
def test_a_type_parameter_is_not_a_use_of_the_import(code):
    assert _unused("import os\n" + code) == ["os"]


@pytest.mark.skipif(sys.version_info < (3, 12), reason="type parameters are Python 3.12 syntax")
@pytest.mark.parametrize(
    "code",
    [
        "@os.deco\ndef f[os](x): ...\n",
        "def f[os](x=os.sep): ...\n",
        "def f[os](*, x=os.sep): ...\n",
        "@os.deco\nclass C[os]: ...\n",
        "def f[os](x): ...\nprint(os.sep)\n",
        "class C[os]: ...\nprint(os.sep)\n",
        "type P[os] = int\nprint(os.sep)\n",
        "class C:\n    def f[os](self): ...\n    x = os.sep\n",
    ],
)
def test_outside_its_function_or_class_the_name_is_the_import(code):
    assert _ddc("import os\n" + code).actually_used == ["os"]


# -- D10. a local variable with the name of an import ----------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "def f(os):\n    return os.sep\n",
        "def f(*os, **k):\n    return os\n",
        "def f(os, /):\n    return os\n",
        "def f(*, os):\n    return os\n",
        "def f(x):\n    for os, p in x:\n        print(os, p)\n",
        "def f(x):\n    os = x()\n    return os.path(1)\n",
        "def f(x):\n    with x as os:\n        return os()\n",
        "def f(x):\n    try:\n        x()\n    except E as os:\n        print(os)\n",
        "def f(os):\n    def g():\n        return os.sep\n    return g\n",
        "def f(os):\n    class C:\n        x = os.sep\n    return C\n",
        "async def f(os):\n    return os\n",
        "f = lambda os: os.sep\n",
        "x = [os.sep for os in y]\n",
        "x = {os: 1 for a in y for os in a if os.sep}\n",
        "def f():\n    def os(): pass\n    return os()\n",
        "def f():\n    from sys import path as os\n    return os.sep\n",
        "class C:\n    def os(self): pass\n    x = os.sep\n",
    ],
)
def test_a_local_name_is_not_a_use_of_the_import(code):
    assert _unused("import os\n" + code) == ["os"]


def test_a_nonlocal_name_is_the_import_of_the_function_around_it():
    code = "def f():\n    import os\n    def g():\n        nonlocal os\n        os = os.path\n"
    assert _unused(code + "    return g\n") == []


@pytest.mark.parametrize(
    "code",
    [
        "def f(os=os.sep):\n    return os\n",  # the default is read outside
        "def f(os: int = os.sep):\n    return os\n",
        "@os.wraps\ndef f(os):\n    return os\n",
        "def f(x):\n    return os.sep\n\ndef g(os):\n    return os\n",
        "def f(os):\n    def g():\n        global os\n        return os.sep\n    return g\n",
        "def f(os):\n    def g():\n        import os\n        return os.sep\n    return g\n",
        "def f():\n    import os\n    os = os.path\n    return os\n",
        "def f():\n    global os\n    os = 1\n",
        "x = [os for os in os.environ]\n",  # the first iterable is read outside
        "f = lambda os=os.sep: os\n",
        "class C:\n    os = 1\n    def f(self):\n        return os.sep\n",  # not a scope of f
        "def f(x):\n    x.os = 1\n    return os.sep\n",
    ],
)
def test_a_read_of_the_import_beside_such_a_name_is_one(code):
    assert _unused("import os\n" + code) == []


def test_a_global_name_is_not_the_import_of_the_function_around_it():
    code = "import json as x\n\ndef f():\n    import csv as x\n    def g():\n        global x\n"
    assert _unused(code + "        return x.dumps(1)\n    return g\n") == ["csv"]


@pytest.mark.parametrize("line", ["os = 1", "os: object = 1", "print(os := 1)"])
def test_a_class_body_binds_a_name_with_any_statement(line):
    assert _unused(f"import os\nclass C:\n    {line}\n    x = os.sep\n") == ["os"]


def test_a_module_of_types_is_listed_as_one():
    assert _ddc("import typing\n\nx = 1\n").type_checking_imports == ["typing"]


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


@pytest.mark.parametrize(
    "code",
    [
        "try:\n    from os import sep\nexcept ImportError:\n    def sep():\n        return 1\n",
        "try:\n    from os import sep\nexcept ImportError:\n    class sep:\n        x = 1\n",
        "if OLD:\n    def sep():\n        return 1\nelse:\n    from os import sep\n",
        "if A:\n    from os import sep\nelif B:\n    async def sep():\n        return 1\n",
        "try:\n    if A:\n        from os import sep\nexcept ImportError:\n    def sep(): return 1\n",
    ],
)
def test_a_fallback_written_as_a_function_or_class_is_one_too(code):
    assert _unused(code) == []


@pytest.mark.parametrize(
    "code",
    [
        "from os import sep\n\ndef sep():\n    return 1\n",  # replaces it, always
        "try:\n    from os import sep\n    def sep(): return 1\nexcept ImportError:\n    pass\n",
        "try:\n    from os import sep\nexcept ImportError:\n    def other(): return 1\n",
        "try:\n    from os import sep\nexcept ImportError:\n    class C:\n        def sep(self): return 1\n",
    ],
)
def test_another_definition_of_the_name_is_no_fallback(code):
    assert _unused(code) == ["os"]


def test_an_optional_import_without_one_is():
    assert _unused("try:\n    import os\nexcept ImportError:\n    pass\n") == ["os"]


# -- D7. star imports ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "from os import *\n",
        "from os.path import *\n",
        "from .os import *\n",
        "from os import *\n\nprint(getcwd())\n",
        "try:\n    from os import *\nexcept ImportError:\n    pass\n",
    ],
)
def test_a_star_import_is_not_judged(code):
    """One file does not show which names it brings in, so it is neither used nor unused."""
    result = _ddc(code)
    assert result.unused == [] and result.usage_ratio == 1.0 and result.runtime_import_count == 0


def test_a_star_import_does_not_hide_an_unused_one():
    result = _ddc("from os import *\nimport sys\nimport json\n\njson.dumps(1)\n")
    assert result.unused == ["sys"] and result.runtime_import_count == 2


def test_two_star_imports_are_both_listed():
    assert _ddc("from os import *\nfrom json import *\n").imported == ["json", "os"]


def test_a_heavy_star_import_is_not_a_fake_import():
    assert _ddc("from numpy import *\n\nprint(array([1]))\n").fake_imports == []
    assert _ddc("import numpy\n").fake_imports == ["numpy"]


# -- D8. marks of a deliberate import ------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "from os import sep  # noqa\n",
        "import os  # NOQA\n",
        "import os  #noqa\n",
        "import os  # noqa kept for plugins\n",
        "import os  #noqa:F401\n",
        "import os  # noqa : F401\n",
        "from os import (  # noqa\n    sep,\n)\n",
        "from os import (\n    sep,  # noqa\n)\n",
    ],
)
def test_noqa_without_a_code_covers_every_rule(code):
    assert _unused(code + "import sys\n") == ["sys"]


@pytest.mark.parametrize(
    "code",
    [
        "import os  # noqa: E402\n",
        "import os  # noqa : E402\n",
        "import os  # noqap\n",
        "import os  # F401\n",
        "# noqa\nimport os\n",
        "import os\n# noqa\n",
        "x = 1  # noqa\nimport os\n",
    ],
)
def test_noqa_for_another_rule_or_line_does_not(code):
    assert _unused(code) == ["os"]


@pytest.mark.parametrize("code", ["from os import sep as sep\n", "import os as os\n"])
def test_an_import_renamed_to_itself_is_a_re_export(code):
    assert _unused(code + "import sys\n") == ["sys"]


@pytest.mark.parametrize("code", ["from os import sep as s\n", "import os as o\n"])
def test_any_other_rename_is_not(code):
    assert _unused(code) == ["os"]


def test_del_reads_the_name():
    assert _unused("import os\nimport sys\n\ndel os\n") == ["sys"]


@pytest.mark.parametrize(
    "line",
    [
        "import os  # noqa",
        "import os  # noqa: F401",
        "import os as os",
        "import os\n__all__ = ['os']",
        "from os import *\nimport os",
    ],
)
def test_a_marked_import_the_code_uses_is_used(line):
    """The mark excuses an import nobody reads here; it does not take back a use."""
    result = _ddc(f"{line}\nimport sys\n\nprint(os.sep)\n")
    assert result.unused == ["sys"]
    assert result.runtime_import_count == 2 and result.usage_ratio == 0.5


def test_a_rename_marks_its_own_module_only():
    assert _unused("import os as os, sys\n") == ["sys"]


# -- D9. which files only re-export --------------------------------------------------------

IMPORTS = "import os\nimport sys\nimport json\n"


def _role(code):
    return classify_file("m.py", code, ast.parse(code)).value


@pytest.mark.parametrize(
    "code",
    [
        IMPORTS + "\n\nclass C:\n    def f(self):\n        return 1\n",
        IMPORTS + "\n\nclass C:\n    async def f(self):\n        return 1\n",
        IMPORTS + "\n\nclass C:\n    x = 1\n\n    @property\n    def f(self):\n        return 1\n",
        IMPORTS + "\n\nclass A:\n    pass\n\n\nclass C(A):\n    def f(self):\n        return 1\n"
        "\n\nx = y = z = 1\nw = 2\nv = 3\nu = 4\n",
    ],
)
def test_a_module_whose_class_has_methods_is_code(code):
    assert _role(code) == "source"


@pytest.mark.parametrize(
    "code",
    [
        IMPORTS,
        IMPORTS + "__all__ = ['os']\n",
        IMPORTS + "\n\nclass MissingError(Exception):\n    pass\n",
        IMPORTS + "\n\nclass Limits:\n    top = 3\n",
        IMPORTS
        + "try:\n    from a import f\nexcept ImportError:\n\n    def f():\n        return 1\n",
    ],
)
def test_a_module_that_only_re_exports_is_still_one(code):
    assert _role(code) == "re_export"


def test_the_unused_imports_of_a_class_file_reach_the_score(tmp_path):
    body = "\n\nclass C:\n    def f(self):\n        return os.sep\n"
    scores = {}
    for name, imports in (("clean", "import os\n" * 3), ("unused", IMPORTS)):
        (tmp_path / f"{name}.py").write_text(imports + body, encoding="utf-8")
        scores[name] = SlopDetector().analyze_file(str(tmp_path / f"{name}.py")).deficit_score
    assert scores["unused"] > scores["clean"]


def test_a_top_level_function_makes_it_code():
    assert _role(IMPORTS + "\n\ndef f():\n    return os.sep\n") == "source"


def test_a_re_export_is_at_least_seventy_percent_imports_and_assignments():
    seven = IMPORTS + "a = 1\nb = 2\nc = 3\nd = 4\n"
    assert _role(seven + "print(1)\nprint(2)\nprint(3)\n") == "re_export"
    assert _role(seven + "print(1)\nprint(2)\nprint(3)\nprint(4)\n") == "source"
