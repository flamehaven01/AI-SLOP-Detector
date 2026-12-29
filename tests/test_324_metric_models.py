"""3.24: what a file's DDC and LDR say when the evidence is small or declared.

One unused import is one fact, not a critical file; an abstract method is a
declaration, not a missing body, and it excuses no other function of its file.
"""

import ast
from math import exp, log
from types import SimpleNamespace

import pytest

from slop_detector.ci_gate import CIGate, GateMode
from slop_detector.config import Config
from slop_detector.core import SlopDetector
from slop_detector.metrics.ddc import DDCCalculator
from slop_detector.metrics.ldr import LDRCalculator

BODY = """

def area(r, k):
    v = r * r * k
    if v > 10:
        return v - 1
    return v
"""


def _ddc(source):
    return DDCCalculator(Config()).calculate("m.py", source, ast.parse(source))


def _ldr(source, name="m.py", config=None):
    return LDRCalculator(config or Config()).calculate(name, source, ast.parse(source))


def _file(tmp_path, source, name="m.py"):
    path = tmp_path / name
    path.write_text(source, encoding="utf-8")
    return SlopDetector(read_only=True).analyze_file(str(path))


# --- DDC ---------------------------------------------------------------


def test_one_unused_import_does_not_make_a_file_critical(tmp_path):
    result = _file(tmp_path, "import math\n" + BODY)
    assert result.ddc.usage_ratio == 0.0  # the fact stays
    assert result.ddc.unused == ["math"]
    assert result.ddc.runtime_import_count == 1
    assert result.ddc.scored_usage_ratio == pytest.approx(1 / 2)
    assert result.deficit_score == pytest.approx(100 * (1 - 0.5**0.2), abs=1e-9)
    assert result.deficit_breakdown["ddc_penalty"] == pytest.approx(12.9449, abs=1e-3)
    assert result.status.value == "clean"
    assert not any(w.startswith("CRITICAL") for w in result.warnings)


def test_the_breakdown_splits_the_score_by_the_scored_ratio(tmp_path):
    result = _file(tmp_path, "import math\n" + BODY + "\n\ndef later(a):\n    pass\n")
    ldr, ddc = 0.4 * log(result.ldr.ldr_score), 0.2 * log(1 / 2)
    base = 100 * (1 - exp(ldr + ddc))
    assert ldr < 0
    assert result.deficit_breakdown["ddc_penalty"] == pytest.approx(
        base * ddc / (ldr + ddc), abs=1e-3
    )


def test_more_unused_imports_weigh_more():
    names = ["math", "json", "csv", "re", "sys"]
    seen = [
        _ddc("".join(f"import {n}\n" for n in names[:count]) + BODY).scored_usage_ratio
        for count in range(len(names) + 1)
    ]
    assert seen == pytest.approx([1.0, 1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 6])


def test_a_partly_used_import_list_is_scored_as_it_was():
    result = _ddc("import os\nimport json\nimport csv\nprint(os.name)\n")
    assert result.usage_ratio == pytest.approx(1 / 3)
    assert result.scored_usage_ratio == result.usage_ratio
    assert result.runtime_import_count == 3


def test_annotation_only_imports_are_not_counted():
    result = _ddc("from typing import Any\nimport math\n\ndef f(a: Any):\n    return a\n")
    assert result.runtime_import_count == 1


def test_an_unused_heavy_import_keeps_its_evidence(tmp_path):
    result = _file(tmp_path, "import torch\n" + BODY)
    assert result.ddc.fake_imports == ["torch"]
    assert any(w.startswith("FAKE IMPORTS") for w in result.warnings)
    assert "dependency_noise" in result.flags


@pytest.mark.parametrize("names, fails", [(["math"], False), (["math", "json"], True)])
def test_the_ci_gate_reads_the_scored_ratio(tmp_path, names, fails):
    result = _file(tmp_path, "".join(f"import {n}\n" for n in names) + BODY)
    verdict = CIGate(mode=GateMode.HARD).evaluate(result).verdict.value
    assert (verdict == "fail") is fails


def test_the_new_ddc_keys_survive_the_cache_and_the_json(tmp_path):
    from slop_detector.models import DDCResult

    data = _file(tmp_path, "import math\n" + BODY).ddc.to_dict()
    assert data["usage_ratio"] == 0.0
    assert data["scored_usage_ratio"] == 0.5
    assert data["runtime_import_count"] == 1
    assert DDCResult(**data).to_dict() == data


# --- LDR ---------------------------------------------------------------

ABSTRACT = """from abc import ABC, abstractmethod


class Reader(ABC):
    @abstractmethod
    def read(self, path):
        {body}
"""


@pytest.mark.parametrize("body", ["pass", "...", "return None", "raise NotImplementedError"])
def test_an_abstract_method_is_a_declaration(body):
    result = _ldr(ABSTRACT.format(body=body))
    assert result.ldr_score == 1.0
    assert result.declaration_lines == result.empty_lines > 0


@pytest.mark.parametrize(
    "source",
    [
        ABSTRACT.format(body="pass").replace("def read", "async def read"),
        ABSTRACT.format(body="pass")
        .replace("(ABC)", "(metaclass=ABCMeta)")
        .replace("import ABC,", "import ABCMeta,"),
        ABSTRACT.format(body="pass")
        .replace("from abc import ABC, abstractmethod", "import abc as a")
        .replace("(ABC)", "(a.ABC)")
        .replace("@abstractmethod", "@a.abstractmethod"),
        ABSTRACT.format(body="pass")
        .replace("abstractmethod\n\n", "abstractmethod as must\n\n")
        .replace("@abstractmethod", "@must"),
        ABSTRACT.format(body="pass").replace("@abstractmethod", "@property\n    @abstractmethod"),
    ],
    ids=["async", "metaclass", "module-alias", "name-alias", "property"],
)
def test_every_spelling_of_an_abstract_method(source):
    assert _ldr(source).ldr_score == 1.0


OLD_MARKS = ["abstractproperty", "abstractclassmethod", "abstractstaticmethod"]
SIX = ABSTRACT.format(body="pass").replace("(ABC)", "(object)").replace("ABC,", "ABCMeta,")


@pytest.mark.parametrize("mark", OLD_MARKS)
@pytest.mark.parametrize("name", ["{}", "abc.{}"])
def test_the_old_marks_of_abc_declare_too(mark, name):
    source = ABSTRACT.format(body="pass").replace("@abstractmethod", "@" + name.format(mark))
    source = source.replace("import ABC, abstractmethod", f"import ABC, {mark}\nimport abc")
    assert _ldr(source).ldr_score == 1.0


@pytest.mark.parametrize(
    "source",
    [
        ABSTRACT.format(body="pass").replace("import ABC, abstractmethod", "import *"),
        "from typing import *\n\n\nclass R(Protocol):\n    def read(self): ...\n",
        SIX.replace("class", "@six.add_metaclass(ABCMeta)\nclass"),
        SIX.replace("class", "@add_metaclass(ABCMeta)\nclass"),
    ],
    ids=["star-abc", "star-typing", "six", "six-name"],
)
def test_a_star_import_and_six_say_the_same(source):
    result = _ldr(source)
    assert result.ldr_score == 1.0 and result.declaration_lines == result.empty_lines > 0


@pytest.mark.parametrize(
    "source",
    [
        ABSTRACT.format(body="pass").replace(
            "from abc import ABC, abstractmethod", "from mine import *"
        ),
        SIX.replace("class", "@register(ABCMeta)\nclass"),
        SIX.replace("class", "@add_metaclass(type)\nclass"),
        ABSTRACT.format(body="pass").replace(
            "from abc import ABC, abstractmethod",
            "from abc import *\nfrom mine import abstractmethod",
        ),
    ],
    ids=["another-star", "another-decorator", "another-metaclass", "rebound"],
)
def test_no_other_star_import_or_decorator_does(source):
    assert _ldr(source).declaration_lines == 0


def test_an_abstract_method_excuses_no_other_function():
    plain = "    def close(self):\n        pass\n"
    mixed = _ldr(ABSTRACT.format(body="pass") + "\n" + plain)
    # 7 code lines: read() declares 2, close() leaves out 2.
    assert (mixed.total_lines, mixed.empty_lines, mixed.declaration_lines) == (7, 4, 2)
    assert mixed.ldr_score == pytest.approx(5 / 7)


@pytest.mark.parametrize(
    "source",
    [
        "def close(self):\n    pass\n",
        # a decorator of the same name that is not abc's
        ABSTRACT.format(body="pass").replace(
            "from abc import ABC, abstractmethod", "from mine import ABC, abstractmethod"
        ),
        ABSTRACT.format(body="pass").replace(
            "from abc import ABC, abstractmethod",
            "import abc\nfrom abc import ABC\nfrom mine import abstractmethod",
        ),
        # without a base or a metaclass abstractmethod has no effect: the class
        # is instantiated and the empty body runs
        ABSTRACT.format(body="pass").replace("(ABC)", ""),
    ],
    ids=["plain", "own-decorator", "own-decorator-beside-abc", "no-base"],
)
def test_an_empty_body_that_can_run_stays_empty(source):
    result = _ldr(source)
    assert result.declaration_lines == 0
    assert result.ldr_score == pytest.approx(result.logic_lines / result.total_lines)
    assert result.empty_lines > 0


def test_a_stub_file_is_declarations():
    result = _ldr("def f(x: int) -> str: ...\nclass C:\n    def g(self): ...\n", "m.pyi")
    assert result.ldr_score == 1.0


def test_the_configured_reduction_applies_to_declarations_only(tmp_path):
    path = tmp_path / ".slopconfig.yaml"
    path.write_text("exceptions:\n  abc_interface:\n    penalty_reduction: 0.5\n")
    source = ABSTRACT.format(body="pass") + "\n    def close(self):\n        pass\n"
    assert _ldr(source, config=Config(str(path))).ldr_score == pytest.approx((3 + 2 * 0.5) / 7)
    path.write_text("exceptions:\n  abc_interface:\n    enabled: false\n")
    assert _ldr(source, config=Config(str(path))).ldr_score == pytest.approx(3 / 7)


# --- Project aggregation ------------------------------------------------


def _row(lines, inflation=0.0, used=0, imports=0):
    unused = [f"u{i}" for i in range(imports - used)]
    return SimpleNamespace(
        ldr=SimpleNamespace(total_lines=lines),
        inflation=SimpleNamespace(inflation_score=inflation),
        ddc=SimpleNamespace(
            usage_ratio=used / imports if imports else 1.0,
            runtime_import_count=imports,
            unused=unused,
        ),
    )


def test_the_project_ddc_is_the_share_of_its_imports_that_are_used():
    from slop_detector.core_project import project_ddc

    rows = [_row(1000, used=0, imports=1), _row(10, used=9, imports=9)]
    assert project_ddc(rows) == pytest.approx(9 / 10)
    assert project_ddc(rows[::-1]) == project_ddc(rows)
    assert project_ddc(rows * 3) == pytest.approx(project_ddc(rows))
    # A file without imports says nothing about imports.
    assert project_ddc(rows + [_row(5000)]) == project_ddc(rows)
    assert project_ddc([_row(5000)]) == 1.0


def test_the_project_inflation_is_weighted_by_lines():
    from slop_detector.core_project import project_inflation

    rows = [_row(900, inflation=0.2), _row(100, inflation=1.2)]
    assert project_inflation(rows) == pytest.approx(0.3)
    assert project_inflation(rows[::-1]) == pytest.approx(0.3)
    assert project_inflation(rows * 3) == pytest.approx(0.3)
    assert project_inflation([_row(0, 0.2), _row(0, 0.4)]) == pytest.approx(0.3)
    assert project_inflation([]) == 0.0


# --- Reports -------------------------------------------------------------


def _low_density_project(tmp_path):
    stubs = "".join(f"def s{i}(a):\n    pass\n\n\n" for i in range(4))
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "stubs.py").write_text(stubs, encoding="utf-8")
    (tmp_path / "core.py").write_text(BODY * 4, encoding="utf-8")
    return SlopDetector(read_only=True).analyze_project(str(tmp_path))


def test_every_report_names_the_low_density_files(tmp_path):
    from slop_detector.renderer_glossary import project_metric_rows
    from slop_detector.renderer_html import generate_html_report
    from slop_detector.renderer_markdown import generate_markdown_report
    from slop_detector.renderer_text import generate_text_report

    result = _low_density_project(tmp_path)
    assert result.ldr_low_density_share == pytest.approx(8 / 28)
    row = next(r for r in project_metric_rows(result) if r["label"] == "Low-Density Share")
    assert row["value"] == "28.6% in 1 file: pkg/stubs.py 28.6%"
    # It is where to look, not the share of code that is empty.
    assert "not the share of empty code" in row["means"]
    for text in (
        generate_text_report(result),
        generate_markdown_report(result),
        generate_html_report(result),
    ):
        assert "28.6% in 1 file: pkg/stubs.py 28.6%" in text


def test_the_low_density_row_does_not_become_the_top_concern(tmp_path):
    from slop_detector.renderer_glossary import next_steps, project_metric_rows

    (tmp_path / "core.py").write_text(BODY, encoding="utf-8")
    clean = SlopDetector(read_only=True).analyze_project(str(tmp_path))
    row = next(r for r in project_metric_rows(clean) if r["label"] == "Low-Density Share")
    assert (row["value"], row["health"]) == ("0.0%", "info")
    assert not any("Low-Density" in step for step in next_steps(clean))
