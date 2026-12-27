"""3.25: what the outside review of the core algorithms found, by algorithm.

DDC counts libraries. A name is looked up where it is read: what a `match` captures, what a
class body or a function binds, and what a function imports itself is not the import of the
module with that name.
"""

from __future__ import annotations

import ast
import sys
from types import SimpleNamespace

import pytest

from slop_detector.config import Config
from slop_detector.core import SlopDetector
from slop_detector.metrics.ddc import DDCCalculator


def _ddc(text):
    return DDCCalculator(Config()).calculate("a.py", text, ast.parse(text))


def _rules(text, name="a.py"):
    result = SlopDetector().analyze_code_string(text, filename=name)
    return [issue.pattern_id for issue in result.pattern_issues]


# --- DDC -----------------------------------------------------------------------------------

IN_F = "import os\n\n\ndef f(v):\n"
MATCH = IN_F + "    match v:\n        case %s:\n            print(os)\n"
NOT_USED = {
    "class_body": "import os\n\n\nclass A:\n    os = 1\n    x = os\n",
    "class_body_only_sets": "import os\n\n\nclass A:\n    os = 1\n",
    "class_body_annotated": "import os\n\n\nclass A:\n    os: int = 1\n",
    "walrus_in_a_comprehension": IN_F + "    [0 for x in v if (os := x)]\n    return os\n",
}
NOT_USED_310 = {
    "capture": MATCH % "os",
    "capture_as": MATCH % "int() as os",
    "capture_star": MATCH % "[*os]",
    "capture_rest": MATCH % "{**os}",
}
USED = {
    "class_reads_the_module": "import os\n\n\nclass A:\n    os = os\n",
    "class_method": "import os\n\n\nclass A:\n    os = 1\n\n    def f(self):\n        return os.name\n",
    "class_reads": "import os\n\n\nclass A:\n    x = os.name\n",
    "other_function": IN_F + "    os = v\n    return os\n\n\ndef g():\n    return os.name\n",
    "own_import": "import os\n\n\ndef f():\n    import os\n\n    return os.name\n",
    "own_import_read_by_an_inner_function": (
        "def f():\n    import os\n\n    def g():\n        return os.name\n\n    return g\n"
    ),
    "global_import": "def f():\n    global os\n    import os\n\n\ndef g():\n    return os.name\n",
}


@pytest.mark.parametrize("name", sorted(NOT_USED))
def test_another_thing_with_the_name_of_an_import_is_no_use_of_it(name):
    assert _ddc(NOT_USED[name]).unused == ["os"]


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match")
@pytest.mark.parametrize("name", sorted(NOT_USED_310))
def test_a_name_a_match_captures_is_no_use_of_the_import(name):
    assert _ddc(NOT_USED_310[name]).unused == ["os"]


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match")
def test_a_value_a_match_compares_with_is_a_use():
    assert _ddc(MATCH % "os.name").unused == []


@pytest.mark.parametrize("name", sorted(USED))
def test_a_read_of_the_import_is_a_use(name):
    result = _ddc(USED[name])
    assert (result.unused, result.actually_used) == ([], ["os"])


def test_a_function_that_imports_the_name_from_elsewhere_does_not_use_the_module_import():
    text = "import json\n\n\ndef f():\n    from orjson import json\n\n    return json\n"
    result = _ddc(text)
    assert (result.unused, result.actually_used, result.usage_ratio) == (["json"], ["orjson"], 0.5)


EITHER = "try:\n    import tomllib\nexcept ImportError:\n    import tomli as tomllib\n"
INSIDE = "def f(p):\n" + "".join(f"    {line}\n" for line in EITHER.splitlines())


@pytest.mark.parametrize("text", [EITHER + "\nprint(tomllib)\n", INSIDE + "    return tomllib\n"])
def test_a_name_two_imports_can_supply_uses_both(text):
    result = _ddc(text)
    assert (result.unused, sorted(result.actually_used)) == ([], ["tomli", "tomllib"])


@pytest.mark.parametrize("text", [EITHER, INSIDE])
def test_a_name_two_imports_can_supply_and_nobody_reads(text):
    assert sorted(_ddc(text).unused) == ["tomli", "tomllib"]


def test_an_import_a_function_does_not_read_is_unused_there():
    text = "from orjson import json\n\n\ndef f():\n    import json\n\n\nprint(json)\n"
    result = _ddc(text)
    assert (result.unused, result.actually_used) == (["json"], ["orjson"])


def test_a_name_only_annotations_of_the_function_read_is_an_annotation_there():
    text = "import json\n\n\ndef f():\n    import os\n\n    x: os.PathLike = None\n    return json.dumps(x)\n"
    result = _ddc(text)
    assert (result.unused, result.actually_used) == ([], ["json"])


# --- raise NotImplementedError ---------------------------------------------------------------

DONE = "def g(x):\n    return x + 1\n\n\n"
STUBS = {
    "module": "import builtins\n\n\n%sdef f():\n    raise builtins.NotImplementedError('x')\n",
    "module_renamed": "import builtins as b\n\n\n%sdef f():\n    raise b.NotImplementedError\n",
    "renamed": "from builtins import NotImplementedError as NIE\n\n\n%sdef f():\n    raise NIE()\n",
    "either_way": (
        "try:\n    from builtins import NotImplementedError as E\n"
        "except ImportError:\n    E = NotImplementedError\n\n\n%sdef f():\n    raise E\n"
    ),
    "twice": "A = NotImplementedError\nB = A\n\n\n%sdef f():\n    raise B\n",
    "assigned": "NIE = NotImplementedError\n\n\n%sdef f():\n    raise NIE\n",
}


@pytest.mark.parametrize("name", sorted(STUBS))
def test_not_implemented_is_seen_however_it_is_named(name):
    text = STUBS[name] % DONE
    plain = SlopDetector().analyze_code_string(DONE + "def f():\n    raise NotImplementedError\n")
    result = SlopDetector().analyze_code_string(text, filename="a.py")
    assert "not_implemented" in [i.pattern_id for i in result.pattern_issues]
    assert result.ldr.ldr_score < 1.0 and plain.ldr.ldr_score < 1.0


@pytest.mark.parametrize(
    "text",
    [
        "NIE = ValueError\n\n\ndef f():\n    raise NIE\n",
        "from errors import NotImplementedYet as NIE\n\n\ndef f():\n    raise NIE()\n",
        "import builtins\n\n\ndef f():\n    raise builtins.ValueError\n",
        "import errors\n\n\ndef f():\n    raise errors.NotImplementedError\n",
        "E = NotImplementedError\n\n\ndef f(E):\n    raise E\n",
        "E = NotImplementedError\nfor E in ERRORS:\n    pass\n\n\ndef f():\n    raise E\n",
        "A = B\nB = A\n\n\ndef f():\n    raise A\n",
        "E = make()\n\n\ndef f():\n    raise E\n",
        "E = NotImplementedError\n\n\ndef E():\n    return 1\n\n\ndef f():\n    raise E\n",
    ],
)
def test_another_error_is_not_a_stub(text):
    assert "not_implemented" not in _rules(text)


def test_a_name_of_one_file_means_nothing_in_the_next():
    first = STUBS["renamed"] % DONE
    assert "not_implemented" in _rules(first)
    assert "not_implemented" not in _rules("def f(NIE):\n    raise NIE\n", "b.py")


# --- the project of a file -------------------------------------------------------------------

LAYOUT = {
    "src/__init__.py": "",
    "src/total.py": "from utils.calc import add\n\nresult = add(1, 2)\n",
    "utils/__init__.py": "",
    "utils/calc.py": "def add(a, b):\n    return a + b\n",
}


@pytest.fixture
def scan(tmp_path, monkeypatch):
    from slop_detector.core import SlopDetector as Detector

    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.setattr("slop_detector.project_resolution.find_project_root", _root_below(tmp_path))

    def run(files, target="app"):
        for rel, text in files.items():
            path = tmp_path / "app" / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        found = Detector().analyze_project(str(tmp_path / target)).file_results
        return sorted(i.pattern_id for f in found for i in f.pattern_issues)

    return run


def _root_below(tmp_path):
    """find_project_root that does not see a marker above the test's folder."""
    from slop_detector.project_resolution import find_project_root

    def find(path):
        root = find_project_root(path)
        return root if root is not None and tmp_path in [root, *root.parents] else None

    return find


def test_the_scanned_folder_is_the_project_of_a_file_without_a_marker(scan):
    assert scan(LAYOUT) == []


def test_a_package_the_scanned_folder_does_not_have_is_still_phantom(scan):
    files = {
        **LAYOUT,
        "src/other.py": "import nonexistent_module_xyz\n\nnonexistent_module_xyz.x()\n",
    }
    assert scan(files) == ["phantom_import"]


def test_a_folder_below_the_project_is_not_the_project(scan):
    """What is above the scanned folder is not read, so it is not known, never missing. A marker
    above, or the package the folder is part of, says where the project begins."""
    assert scan(LAYOUT, "app/src") == []
    assert scan({**LAYOUT, "requirements.txt": ""}, "app/src") == []


@pytest.mark.parametrize("marker", [{}, {"requirements.txt": ""}])
def test_a_name_that_is_not_above_the_scanned_folder_either_is_phantom(scan, marker):
    files = {**LAYOUT, **marker, "src/total.py": "import nonexistent_xyz\n\nnonexistent_xyz.x()\n"}
    assert scan(files, "app/src") == ["phantom_import"]


def test_a_folder_that_says_nothing_about_what_is_above_it(scan):
    files = {rel: text for rel, text in LAYOUT.items() if rel != "src/__init__.py"}
    assert scan(files, "app/src") == ["phantom_import"]


def test_a_marker_inside_the_scanned_folder_stays_the_project_of_its_files(scan):
    files = {f"svc/{rel}": text for rel, text in LAYOUT.items()}
    files.update({"svc/requirements.txt": "", "other/__init__.py": ""})
    files["svc/src/total.py"] += "\nimport other\n\nother.run()\n"
    assert scan(files) == ["phantom_import"]


def test_the_roots_of_a_file(tmp_path, monkeypatch):
    from slop_detector import project_resolution as paths

    monkeypatch.setattr(paths, "find_project_root", _root_below(tmp_path))
    file, scanned = tmp_path / "app" / "a.py", (tmp_path / "app").resolve()
    file.parent.mkdir()
    file.write_text("x = 1\n", encoding="utf-8")
    assert paths.resolution_roots(file) == ()
    with paths.scan_root_scope(scanned):
        assert paths.resolution_roots(file) == (scanned,)
        assert paths.resolution_roots(tmp_path / "other" / "b.py") == ()
        with paths.no_location_scope():
            assert paths.resolution_roots(file) == ()


def test_the_roots_outside_the_scanned_folder_are_outside(tmp_path):
    from slop_detector import project_resolution as paths

    package = tmp_path / "app" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    with paths.scan_root_scope(package):
        assert paths._roots_outside(package, package) == (tmp_path / "app",)


def test_an_empty_name_is_nowhere(tmp_path):
    from slop_detector.project_resolution import ProjectModuleIndex

    index = ProjectModuleIndex(tmp_path)
    index.roots, index._outside = [SimpleNamespace(path=tmp_path, authority="E4")], (tmp_path,)
    assert index.locate("") == () == index.blocked_paths("")


# --- a denial that goes on over a line break -------------------------------------------------


def _claims(*lines):
    doc = "\n    ".join(lines)
    result = SlopDetector().analyze_code_string(
        f'def f(x):\n    """{doc}\n    """\n    return x + 1\n', filename="a.py"
    )
    return [detail["word"] for detail in result.inflation.jargon_details]


@pytest.mark.parametrize(
    "lines",
    [
        ("This is not", "Robust."),
        ("This is not a", "Production-ready system."),
        ("It isn't the", "Scalable version of it."),
    ],
)
def test_a_line_that_cannot_end_there_goes_on_below(lines):
    assert _claims(*lines) == []


@pytest.mark.parametrize(
    "lines",
    [
        ("No dependencies", "Robust parser"),
        ("It does not wait.", "Robust and safe."),
        ("This is not", "", "Robust parser"),
        ("- not", "- Robust parser"),
        ("Not slow", "Robust"),
        ("Robust parser",),
        ("Not only", "Robust but also fast"),
        ("Cached: no", "Robust parser"),
        ("This is not", "* Robust parser"),
    ],
)
def test_a_claim_on_its_own_line_still_claims(lines):
    assert _claims(*lines) == ["robust"]


# --- Go: a name declared for one block -------------------------------------------------------

GO = "package demo\n\nfunc Run(fs []func(string), ch chan func(string), v any) {\n%s}\n"
HIDDEN_PANIC = {
    "range": "\tfor _, panic := range fs {\n\t\tpanic(1)\n\t}\n",
    "range_key": "\tfor panic := range fs {\n\t\tpanic(1)\n\t}\n",
    "type_switch": "\tswitch panic := v.(type) {\n\tcase func(string):\n\t\tpanic(1)\n\t}\n",
    "select": "\tselect {\n\tcase panic := <-ch:\n\t\tpanic(1)\n\t}\n",
}
REAL_PANIC = {
    "after_the_range": "\tfor _, panic := range fs {\n\t\t_ = panic\n\t}\n\tpanic(1)\n",
    "in_the_range_clause": "\tfor _, panic := range panic(1) {\n\t\t_ = panic\n\t}\n",
    "other_name": "\tfor _, cb := range fs {\n\t\tcb(1)\n\t\tpanic(1)\n\t}\n",
    "after_the_switch": "\tswitch panic := v.(type) {\n\tdefault:\n\t\t_ = panic\n\t}\n\tpanic(1)\n",
    "other_case": "\tselect {\n\tcase panic := <-ch:\n\t\t_ = panic\n\tdefault:\n\t\tpanic(1)\n\t}\n",
}


def _go(body, tmp_path):
    pytest.importorskip("tree_sitter_go")
    from slop_detector.languages.go_analyzer import GoAnalyzer

    path = tmp_path / "a.go"
    path.write_text(GO % body, encoding="utf-8")
    return [i.pattern_id for i in GoAnalyzer().analyze(str(path)).issues]


@pytest.mark.parametrize("name", sorted(HIDDEN_PANIC))
def test_a_variable_named_panic_is_not_the_built_in(name, tmp_path):
    assert "go_panic" not in _go(HIDDEN_PANIC[name], tmp_path)


@pytest.mark.parametrize("name", sorted(REAL_PANIC))
def test_the_built_in_outside_that_block_is_reported(name, tmp_path):
    assert _go(REAL_PANIC[name], tmp_path).count("go_panic") == 1
