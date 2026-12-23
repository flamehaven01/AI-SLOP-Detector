"""3.24.0 (U7, U8): one cause is charged once, the analyzer's machine is not charged, and
signatures that Python requires to be empty are declarations."""

import ast
from pathlib import Path

import pytest

from slop_detector.config import Config
from slop_detector.core_scoring import calculate_pattern_penalty, calculate_slop_status
from slop_detector.metrics.ldr import LDRCalculator
from slop_detector.models import DDCResult, InflationResult, LDRResult
from slop_detector.patterns.base import Axis, Issue, Severity

WEIGHT = {"critical": 10.0, "high": 5.0, "medium": 2.0, "low": 1.0}


def _import(rule, severity, name, line=1, provider=None, environment="target", file="m.py"):
    return Issue(
        pattern_id=rule,
        severity=Severity(severity),
        axis=Axis.QUALITY,
        file=Path(file),
        line=line,
        column=0,
        message="",
        evidence={"import_name": name, "provider": provider, "environment": environment},
    )


CAUSED = [
    ("phantom_import", "high"),
    ("undeclared_dependency", "medium"),
    ("undeclared_optional_dependency", "medium"),
    ("runtime_unavailable_dependency", "medium"),
    ("declared_outside_primary_metadata", "low"),
]


@pytest.mark.parametrize("rule, severity", CAUSED)
def test_one_package_is_charged_once_per_file(rule, severity):
    once = WEIGHT[severity]
    lines = [_import(rule, severity, n, i) for i, n in enumerate(["pkg", "pkg.a", "pkg.b"], 1)]
    assert calculate_pattern_penalty(lines) == once
    # a distribution known under two import names is one cause too
    known = [
        _import(rule, severity, n, provider=p) for n, p in (("PIL", "Pillow"), ("x", "pillow"))
    ]
    assert calculate_pattern_penalty(known) == once


@pytest.mark.parametrize("rule, severity", CAUSED)
def test_different_causes_are_each_charged(rule, severity):
    once = WEIGHT[severity]
    packages = [_import(rule, severity, n) for n in ("pkg", "other")]
    assert calculate_pattern_penalty(packages) == 2 * once
    files = [_import(rule, severity, "pkg", file=f) for f in ("m.py", "n.py")]
    assert calculate_pattern_penalty(files) == 2 * once
    # several distributions install below google: its submodules are not one package
    below = [_import(rule, severity, n) for n in ("google.aa", "google.bb")]
    assert calculate_pattern_penalty(below) == 2 * once


def test_two_rules_about_one_package_are_each_charged():
    issues = [
        _import("undeclared_dependency", "medium", "pkg"),
        _import("runtime_unavailable_dependency", "medium", "pkg"),
    ]
    assert calculate_pattern_penalty(issues) == 4.0


def test_a_package_missing_only_on_the_analyzer_machine_is_not_charged():
    def issue(environment):
        return _import("runtime_unavailable_dependency", "medium", "pkg", environment=environment)

    assert calculate_pattern_penalty([issue("analyzer")]) == 0.0
    assert calculate_pattern_penalty([issue("target")]) == 2.0  # the project's own environment


def test_a_name_nobody_provides_is_charged_on_any_machine():
    for environment in ("analyzer", "target"):
        issue = _import("phantom_import", "high", "pkg", environment=environment)
        assert calculate_pattern_penalty([issue]) == 5.0


def test_other_rules_are_charged_per_finding():
    for rule in ("empty_except", "phantom_member"):
        issues = [_import(rule, "medium", "pkg", line) for line in (1, 2, 3)]
        assert calculate_pattern_penalty(issues) == 6.0


def test_purity_counts_every_critical_finding_once():
    weights = {"ldr": 0.4, "inflation": 0.3, "ddc": 0.2, "purity": 0.1}
    ldr = LDRResult(10, 10, 0, 1.0, "excellent")
    ddc = DDCResult([], [], [], [], [], 1.0, "EXCELLENT")
    inflation = InflationResult(0, 1.0, 0.0, "pass", [])
    scores = [
        calculate_slop_status(
            weights,
            ldr,
            inflation,
            ddc,
            [_import("bare_except", "critical", "x", line) for line in range(count)],
        )
        for count in range(4)
    ]
    assert scores[0][0] == 0.0
    for count, (score, _, _, parts) in enumerate(scores):
        # 100 * (1 - exp(-0.05 n)) for purity, 10 n for the findings
        base = 100 * (1 - 2.718281828459045 ** (-0.05 * count))
        assert score == pytest.approx(base + 10 * count)
        assert parts["purity_penalty"] == pytest.approx(base, abs=1e-3)
        assert parts["pattern_hits"] == pytest.approx(10 * count, abs=1e-3)


# --- LDR: overload signatures and Protocol methods ----------------------------------


def _ldr(source):
    result = LDRCalculator(Config()).calculate("m.py", source, ast.parse(source))
    return result.total_lines, result.empty_lines, result.declaration_lines


OVERLOAD = """{imports}

{decorator}
def f(x: int) -> int: ...
{decorator}
def f(x: str) -> str: ...
def f(x):
    return x
"""


@pytest.mark.parametrize(
    "imports, decorator",
    [
        ("from typing import overload", "@overload"),
        ("from typing_extensions import overload as sig", "@sig"),
        ("import typing", "@typing.overload"),
        ("import typing as t", "@t.overload"),
    ],
)
def test_an_overload_signature_is_a_declaration(imports, decorator):
    assert _ldr(OVERLOAD.format(imports=imports, decorator=decorator)) == (7, 2, 2)


def test_an_overload_method_is_a_declaration_in_a_class_without_a_base():
    source = "from typing import overload\nclass A:\n    @overload\n    def f(self, x: int): ...\n"
    assert _ldr(source + "    def f(self, x):\n        return x\n") == (6, 1, 1)


@pytest.mark.parametrize(
    "source",
    [
        OVERLOAD.format(imports="from mine import overload", decorator="@overload"),
        OVERLOAD.format(imports="import router", decorator="@router.overload"),
    ],
    ids=["own-name", "own-object"],
)
def test_another_decorator_named_overload_declares_nothing(source):
    assert _ldr(source)[2] == 0


PROTOCOL = """{imports}

class Reader({base}):
    limit = 3
    def read(self, n: int) -> bytes: ...
    async def aread(self, n: int) -> bytes:
        pass
    def size(self) -> int:
        return self.limit
"""


@pytest.mark.parametrize(
    "imports, base",
    [
        ("from typing import Protocol", "Protocol"),
        ("from typing import Protocol", "Protocol[int]"),
        ("from typing_extensions import Protocol as P", "Sized, P"),
        ("import typing as t", "t.Protocol"),
    ],
)
def test_a_protocol_method_is_a_declaration(imports, base):
    assert _ldr(PROTOCOL.format(imports=imports, base=base)) == (8, 3, 3)


@pytest.mark.parametrize(
    "imports, base",
    [("from mine import Protocol", "Protocol"), ("from typing import Protocol", "Reads")],
    ids=["own-protocol", "implements-a-protocol"],
)
def test_a_class_that_is_not_a_protocol_declares_nothing(imports, base):
    assert _ldr(PROTOCOL.format(imports=imports, base=base)) == (8, 3, 0)


def test_an_empty_function_beside_a_protocol_stays_empty():
    source = PROTOCOL.format(imports="from typing import Protocol", base="Protocol")
    assert _ldr(source + "\ndef later(a):\n    pass\n") == (10, 5, 3)


@pytest.mark.parametrize(
    "head",
    [
        "from typing import Protocol\nclass A(Protocol):\n",
        "from abc import ABC, abstractmethod\nclass A(ABC):\n    @abstractmethod\n",
        "from typing import overload\nclass A:\n    @overload\n",
    ],
    ids=["protocol", "abstract", "overload"],
)
def test_a_pass_inside_a_real_body_stays_empty(head):
    body = "    def f(self, a):\n        if a:\n            pass\n        return a\n"
    assert _ldr(head + body)[1:] == (1, 0)
