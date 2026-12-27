"""3.25: the reports say which files fail the CI gate, apart from where to start reading.

"Start with" ranks files by the severity of their findings; `--ci-mode hard` also fails a
file for its score. Fixing the file named first could leave CI red with nothing said why.
"""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest

from slop_detector.ci_gate import CIGate
from slop_detector.core import SlopDetector
from slop_detector.gate.models import GateMode
from slop_detector.renderer_glossary import ci_blockers, next_steps

LOW = "def load(p):\n    try:\n        return open(p)\n    except OSError:\n        return None\n"
# one high finding: read first, but under the gate
FIRST = "pub fn load() -> i32 {\n    todo!()\n}\n"
# one medium finding, and a score over the limit
SCORED = 'package p\n\nfunc F() { panic("x") }\n'
# over the limit too
BLOCKER = "".join(f"def h{n}(a):\n    pass\n\n\n" for n in range(9))


def _scan(tmp_path, **files):
    for name, text in files.items():
        (tmp_path / name.replace("_", ".")).write_text(text, encoding="utf-8")
    return SlopDetector().analyze_project(str(tmp_path))


@pytest.fixture
def scanned(tmp_path):
    return _scan(tmp_path, first_rs=FIRST, blocker_go=SCORED, fine_py=LOW)


def _ci(result):
    return [step for step in next_steps(result) if step.startswith("CI blockers")]


def test_the_case_is_the_one_intended(scanned):
    gate = CIGate(mode=GateMode.HARD).evaluate(scanned)
    assert [p.endswith("blocker.go") for p in gate.failed_files] == [True]
    (start,) = [step for step in next_steps(scanned) if step.startswith("Start with")]
    assert "`first.rs`" in start


def test_the_steps_name_the_file_the_gate_fails_and_why(scanned):
    (step,) = _ci(scanned)
    assert "--ci-mode hard" in step and "first.rs" not in step
    assert "`blocker.go` (score 100.0, limit 70)" in step


def test_every_report_shows_it(scanned):
    from rich.console import Console

    from slop_detector.ai_report_md import render_ai_report_md
    from slop_detector.renderer_html import render_view_html
    from slop_detector.renderer_markdown import generate_markdown_report
    from slop_detector.renderer_terminal import print_summary
    from slop_detector.report_view import build_report_view

    view = build_report_view(scanned)
    out = io.StringIO()
    print_summary(view, console=Console(file=out, width=300))
    for text in (
        out.getvalue(),
        generate_markdown_report(scanned),
        render_view_html(view),
        render_ai_report_md(scanned),
        "\n".join(scanned.to_dict()["next_steps"]),
    ):
        assert "CI blockers" in text and "limit 70" in text


def test_a_project_the_gate_passes_has_no_such_step(tmp_path):
    assert _ci(_scan(tmp_path, first_rs=FIRST, fine_py=LOW)) == []


def test_many_files_are_counted_not_listed(tmp_path):
    result = _scan(tmp_path, **{f"b{n}_py": BLOCKER for n in range(5)})
    (step,) = _ci(result)
    assert step.count("limit 70") == 3 and "and 2 more" in step


def _file(score=0.0, inflation=0.0, usage=1.0, severities=()):
    return SimpleNamespace(
        deficit_score=score,
        pattern_issues=[SimpleNamespace(severity=SimpleNamespace(value=s)) for s in severities],
        skipped_metrics=(),
        inflation=SimpleNamespace(inflation_score=inflation),
        ddc=SimpleNamespace(usage_ratio=usage, imported=["a"], type_checking_imports=[]),
        context_jargon=None,
    )


@pytest.mark.parametrize(
    "file, reason",
    [
        (_file(score=70.0), "score 70.0, limit 70"),
        (_file(score=69.9), ""),
        (_file(severities=["critical"] * 3), "3 critical findings, limit 3"),
        (_file(severities=["critical"] * 2), ""),
        (_file(inflation=1.5), "inflation 1.50, limit 1.5"),
    ],
)
def test_each_limit_has_its_own_words(file, reason):
    assert CIGate(mode=GateMode.HARD)._fail_reason(file) == reason


@pytest.mark.parametrize(
    "score, severities, reason",
    [
        (100.0, ["medium"], "score 100.0, limit 70"),
        (10.0, ["critical"] * 3, "3 critical findings, limit 3"),
        (69.9, ["critical", "critical"], ""),
    ],
)
def test_other_languages_have_the_same_words(score, severities, reason):
    issues = [SimpleNamespace(severity=s) for s in severities]
    file = SimpleNamespace(slop_score=score, issues=issues)
    assert CIGate(mode=GateMode.HARD)._fail_reason(file) == reason


def test_the_ci_report_gives_the_reason(scanned):
    gate = CIGate(mode=GateMode.HARD).evaluate(scanned)
    assert "`blocker.go`: score " in gate.pr_comment and "limit 70" in gate.pr_comment
    assert list(gate.to_dict()["fail_reasons"]) == gate.failed_files


def test_an_incomplete_scan_is_a_blocker_too(scanned):
    scanned.scan_coverage = dict(
        scanned.scan_coverage, complete=False, failed={"total": 2, "files": []}
    )
    (step,) = _ci(scanned)
    assert "2 files could not be analyzed" in step and "`blocker.go`" in step


@pytest.mark.parametrize("mode", ["agent", "auditor"])
def test_the_work_order_says_what_to_do_with_an_unconfirmed_fix(scanned, mode):
    from slop_detector.ai_report_md import render_ai_report_md

    text = render_ai_report_md(scanned, mode=mode)
    for part in (
        "does_nothing",
        "origin NOT_CHECKED",
        "never report it as verified",
        "HOLD is a result, not a tool error",
        "not_checked=<ids with origin NOT_CHECKED|none>",
    ):
        assert part in text, part


def test_the_limits_are_told_apart_at_their_edge(tmp_path):
    """Half of the imports used is the limit itself, and passes."""
    half = "import json\nimport os\n\n\ndef load(p):\n    return json.loads(p)\n"
    third = half.replace("import os\n", "import os\nimport sys\n")
    result = _scan(tmp_path, half_py=half, third_py=third)
    gate = CIGate(mode=GateMode.HARD).evaluate(result)
    reasons = {p[-8:]: why for p, why in gate.fail_reasons.items()}
    assert reasons == {"third.py": "import usage 0.33, at least 0.5 needed"}


def test_a_claim_without_its_test_fails_with_its_reason(monkeypatch):
    gate = CIGate(mode=GateMode.HARD, claims_strict=True)
    monkeypatch.setattr(gate, "_has_uncovered_production_claims", lambda jargon: True)
    file_result = SimpleNamespace(context_jargon=object())
    assert gate._fail_reason(file_result) == "a production claim without an integration test"


def test_three_files_are_all_named(tmp_path):
    names = [f"m{n}_go" for n in range(3)]
    (step,) = _ci(_scan(tmp_path, **dict.fromkeys(names, SCORED)))
    assert all(name.replace("_", ".") in step for name in names) and "more" not in step


def test_nothing_is_said_where_nothing_fails(tmp_path):
    result = _scan(tmp_path, fine_py=LOW)
    assert ci_blockers(result) == "" == ci_blockers(result.file_results[0])


def test_a_result_without_coverage_or_a_folder_is_still_told(scanned, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    scanned.scan_coverage = scanned.project_path = None
    assert "`blocker.go`" in ci_blockers(scanned)


def test_the_warning_starts_at_its_limit():
    gate = CIGate(mode=GateMode.HARD)
    limit = gate.thresholds.deficit_warn
    verdicts = [
        gate._check_file_thresholds(SimpleNamespace(slop_score=score, issues=[])).name
        for score in (limit - 0.1, limit)
    ]
    assert verdicts == ["PASS", "WARN"]
