"""3.19 RED-A: detector reliability before the remediation loop (A1-A19).

Three edge cases of the 3.18.2 changes, reproduced on probes and absent from the
fixed 14-repository corpus:

- T02 frame scope: a `locals()` inside a generator expression reads the
  generator's own frame, not the function's; a list/set/dict comprehension reads
  its own frame on Python 3.8-3.11 and the function's frame on 3.12+ (PEP 709,
  checked on 3.8.20 and 3.14.10). The target's Python version comes from the
  project's own `.venv` (pyvenv.cfg), never from the analyzer's interpreter;
  without it the snapshot is taken to carry the parameters (the answer that reports
  nothing). A frame snapshot never carries, on any version, a parameter that
  a comprehension target rebinds (A16).
- T04 value builtins: `dict(locals())` copies the snapshot only when `dict` is
  the builtin; a rebound name (parameter, local, module, conditional module
  binding) is an unknown call that receives it.
- T05 provider scope: a well-known top-level name says nothing about a dotted
  submodule; under a namespace marked in config/known_deps.yaml
  (`import_metadata`), a missing submodule has no identified provider at all.

Most frame cases are metamorphic pairs: the case and a control with the same
meaning must give the same pattern and semantic results.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import pytest
import yaml

from slop_detector.core import SlopDetector
from slop_detector.metrics import hallucination_deps

PYPROJECT = '[project]\nname = "demo"\nversion = "0.1"\ndependencies = []\n'


def _project(tmp_path: Path, target: Optional[str]) -> Path:
    """A project directory; `target` = the Python version of its own .venv."""
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    if target is not None:
        venv = tmp_path / ".venv"
        (venv / "Lib" / "site-packages").mkdir(parents=True)
        (venv / "pyvenv.cfg").write_text(f"home = x\nversion = {target}\n", encoding="utf-8")
    return tmp_path


def _analyze(root: Path, source: str, name: str):
    path = root / name
    path.write_text(source, encoding="utf-8")
    return SlopDetector(read_only=True).analyze_file(str(path))


def _channels(root: Path, source: str, name: str) -> Tuple[List[str], List[tuple]]:
    result = _analyze(root, source, name)
    pattern = sorted(
        i.subject or "" for i in result.pattern_issues if i.pattern_id == "ignored_parameter"
    )
    semantic = sorted((f.function, f.kind, tuple(f.inputs)) for f in result.semantic_findings)
    return pattern, semantic


def _same(tmp_path: Path, case: str, control: str, target: Optional[str] = None):
    root = _project(tmp_path, target)
    return _channels(root, case, "case.py"), _channels(root, control, "control.py")


def _fn(body: str) -> str:
    return f"def f(x=1):\n    return {body}\n"


# -- T02: frame scope (A1-A6, A16) ---------------------------------------------------


def test_a1_generator_element_snapshot_is_the_generators_frame(tmp_path):
    case, control = _same(
        tmp_path, _fn("list(locals() for i in range(3))"), _fn("list({} for i in range(3))")
    )
    assert case == control
    assert case[0] == ["x"]


def test_a2_generator_first_iterable_is_the_functions_frame(tmp_path):
    case, control = _same(
        tmp_path, _fn("list(k for k in locals())"), _fn('list(k for k in {"x": x})')
    )
    assert case == control
    assert case[0] == []


@pytest.mark.parametrize("shape", ["[{} for i in range(3)]", "{{str({}) for i in range(3)}}"])
def test_a3_comprehension_element_on_a_311_target_is_its_own_frame(tmp_path, shape):
    case, control = _same(
        tmp_path, _fn(shape.format("locals()")), _fn(shape.format("{}")), target="3.11.9"
    )
    assert case == control
    assert case[0] == ["x"]


@pytest.mark.parametrize("shape", ["[{} for i in range(3)]", "{{str({}) for i in range(3)}}"])
def test_a4_comprehension_element_on_a_312_target_is_inlined(tmp_path, shape):
    case, control = _same(
        tmp_path, _fn(shape.format("locals()")), _fn(shape.format('{"x": x}')), target="3.12.4"
    )
    assert case == control
    assert case[0] == []


def test_a5_without_a_target_version_the_snapshot_is_not_a_reason_to_report(tmp_path):
    root = _project(tmp_path, None)
    result = _analyze(root, _fn("[locals() for i in range(3)]"), "case.py")
    assert [i for i in result.pattern_issues if i.pattern_id == "ignored_parameter"] == []
    assert [f for f in result.semantic_findings if f.function == "f"] == []


@pytest.mark.parametrize("target", ["3.11.9", "3.12.4", None])
def test_a16_a_comprehension_target_rebinds_the_parameter(tmp_path, target):
    case, control = _same(
        tmp_path, _fn("[locals() for x in range(3)]"), _fn("[{} for x in range(3)]"), target=target
    )
    assert case == control
    assert case[0] == ["x"]


# -- T04: value builtins (A7-A10, A17) ----------------------------------------------


def _bare_copy(prefix: str, call: str, params: str = "x=1") -> str:
    return f"{prefix}def f({params}):\n    {call}(locals())\n    return True\n"


def _pattern(tmp_path: Path, source: str) -> List[str]:
    return _channels(_project(tmp_path, None), source, "m.py")[0]


def test_a7_a_module_function_named_dict_is_not_a_copy(tmp_path):
    source = _bare_copy("def dict(value):\n    publish(value)\n\n\n", "dict")
    assert _pattern(tmp_path, source) == []


def test_a8_a_parameter_named_list_is_not_a_copy(tmp_path):
    assert _pattern(tmp_path, _bare_copy("", "list", "list, x=1")) == []


def test_a9_a_local_named_sorted_is_not_a_copy(tmp_path):
    source = "def f(x=1):\n    sorted = publish\n    sorted(locals())\n    return True\n"
    assert _pattern(tmp_path, source) == []


def test_a10_the_builtin_dict_copy_is_still_dropped(tmp_path):
    assert _pattern(tmp_path, _bare_copy("", "dict")) == ["x"]


def test_a17_a_conditional_module_binding_is_not_taken_for_the_builtin(tmp_path):
    source = _bare_copy('import os\n\nif os.environ.get("FLAG"):\n    dict = print\n\n\n', "dict")
    assert _pattern(tmp_path, source) == []


# -- T05: provider scope (A11-A15, A19) ---------------------------------------------


def _imports(tmp_path: Path, source: str, target: Optional[str] = None):
    result = _analyze(_project(tmp_path, target), source, "m.py")
    rules = {"phantom_import", "undeclared_dependency", "undeclared_optional_dependency"}
    return [i for i in result.pattern_issues if i.pattern_id in rules]


def test_a11_a_missing_submodule_of_a_marked_namespace_has_no_provider(tmp_path):
    found = _imports(tmp_path, "import google.fake_x\n\n\ndef f():\n    return google\n")
    assert [(i.pattern_id, i.severity.value) for i in found] == [("phantom_import", "high")]
    assert found[0].message.startswith("Provider not identified:")
    assert found[0].evidence.get("known_name_scope") == "TOP_LEVEL_ONLY"


def test_a12_an_installed_namespace_is_not_this_branch(tmp_path):
    root = _project(tmp_path, "3.11.9")
    site = root / ".venv" / "Lib" / "site-packages"
    (site / "google" / "protobuf").mkdir(parents=True)
    (site / "google" / "protobuf" / "__init__.py").write_text("", encoding="utf-8")
    info = site / "protobuf-5.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: protobuf\nVersion: 5.0\n", encoding="utf-8"
    )
    (info / "top_level.txt").write_text("google\n", encoding="utf-8")
    result = _analyze(root, "import google.fake_x\n\n\ndef f():\n    return google\n", "m.py")
    assert [
        i
        for i in result.pattern_issues
        if i.pattern_id in {"phantom_import", "undeclared_dependency"}
    ] == []


def test_a13_a_dotted_import_under_a_known_name_speaks_of_the_top_level_only(tmp_path):
    found = _imports(tmp_path, "import numpy.fake_x\n\n\ndef f():\n    return numpy\n")
    assert [(i.pattern_id, i.severity.value) for i in found] == [
        ("undeclared_dependency", "medium")
    ]
    assert found[0].evidence.get("known_name_scope") == "TOP_LEVEL_ONLY"
    assert found[0].evidence.get("member_resolution") == "UNKNOWN"
    assert "'numpy' is a well-known top-level import name" in found[0].message
    assert "'numpy.fake_x' is a well-known" not in found[0].message


def test_a14_a_known_top_level_import_is_unchanged(tmp_path):
    found = _imports(tmp_path, "import numpy\n\n\ndef f():\n    return numpy\n")
    assert [(i.pattern_id, i.severity.value) for i in found] == [
        ("undeclared_dependency", "medium")
    ]
    assert found[0].evidence.get("known_name") is True


def test_a15_a_guarded_optional_import_is_unchanged(tmp_path):
    source = "try:\n    import google.fake_x\nexcept ImportError:\n    google = None\n"
    found = _imports(tmp_path, source)
    assert [i.pattern_id for i in found] == ["undeclared_optional_dependency"]


def _write_deps(tmp_path: Path, extra: dict) -> str:
    data = yaml.safe_load(hallucination_deps.KNOWN_DEPS_PATH.read_text(encoding="utf-8"))
    data.update(extra)
    path = tmp_path / "known_deps.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    "extra",
    [
        {"import_metadata": {"google": {"namespace": True}}},
        {"import_metadata": ["not", "a", "map"]},
        {"import_metadata": {"google": "yes"}},
    ],
)
def test_a19_import_metadata_never_disables_the_categories(tmp_path, extra):
    baseline = hallucination_deps.read_known_deps()
    loaded = hallucination_deps._read_known_deps(_write_deps(tmp_path, extra))
    assert loaded is not None
    assert loaded[0] == baseline[0]


def test_a19_the_shipped_config_marks_the_cloud_namespaces():
    data = yaml.safe_load(hallucination_deps.KNOWN_DEPS_PATH.read_text(encoding="utf-8"))
    marked = {k for k, v in (data.get("import_metadata") or {}).items() if v.get("namespace")}
    assert {"google", "azure"} <= marked
    assert all(isinstance(lib, str) for libs in data["categories"].values() for lib in libs)


# -- the semantic channel reads the same frame (shared snapshot_frame) --------------
# `sink(x)` reads the parameter only to drop it, so the semantic channel reports `x`
# unless a frame snapshot carries it on: the snapshot's frame decides the finding.

SINK = "def sink(value):\n    return 1\n\n\n"


def _sem(body: str, prefix: str = "") -> str:
    return f"{SINK}{prefix}def f(x=1):\n    sink(x)\n    return {body}\n"


@pytest.mark.parametrize(
    "case, control, target, reported",
    [
        ("list(locals() for i in range(3))", "list({} for i in range(3))", None, True),
        ("list(k for k in locals())", 'list(k for k in {"x": x})', None, False),
        ("[locals() for i in range(3)]", "[{} for i in range(3)]", "3.11.9", True),
        # no target version: the snapshot is not a reason to report
        ("[locals() for i in range(3)]", '[{"x": x} for i in range(3)]', None, False),
        ("[locals() for i in range(3)]", '[{"x": x} for i in range(3)]', "3.12.4", False),
        # the comprehension target `x` hides the parameter; the control decides
        ("[locals() for x in range(3)]", "[{} for x in range(3)]", "3.12.4", None),
    ],
)
def test_semantic_frame_of_a_snapshot(tmp_path, case, control, target, reported):
    got, expected = _same(tmp_path, _sem(case), _sem(control), target=target)
    assert got[1] == expected[1]
    if reported is not None:
        assert any(f[0] == "f" and f[1] == "input_never_used" for f in got[1]) is reported
