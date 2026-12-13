"""3.21 B1: the JS/TS hollow channel contract, before any rule (languages/js_semantic).

A synthetic rule (one candidate per function declaration, the kind of an existing
Python rule so the ruleset knows it) stands in for R1-R4. The contract:
- candidates go to semantic_findings, never to the scored issues: issues and score
  are the same with and without the rule;
- states reuse the vocabulary: MEASURED, NOT_APPLICABLE (test_file, out of the
  total), UNMEASURED (no_parser, parse_error, error); with no rule the channel does
  not exist (no coverage, as in 3.20), so it is never shown as a measurement;
- each candidate is bound to its line (fingerprint, locator) and has one id in the
  AI report, report.md, report.html and the work order;
- per language next to the unchanged total; a Python-only report shows no new line;
- prove: a candidate whose channel did not run now is held (not_measured), never a
  fixed candidate; the structural findings of that file are compared as before.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer
from slop_detector.semantic import SemanticFinding

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

ON = "advanced:\n  js_hollow_enabled: true\n"  # the channel is opt-in (3.21)
_ID = re.compile(r"\bC[0-9a-f]{12}\b")
JS = (
    "function save(record) {\n"
    "  console.log(record);\n"
    "  return true;\n"
    "}\n\n"
    "function load(path) { return path; } function size(x) { return x; }\n"
)


def _synthetic(facts, content):
    """One candidate per function declaration, read from the shared facts."""
    declared = [f for f in facts.functions if f.node.type == "function_declaration"]
    return js_semantic.RuleOutcome(
        findings=[
            SemanticFinding(f.name, "success_without_effect", f.line, [], "synthetic")
            for f in declared
        ],
        targets=len(declared),
    )


@pytest.fixture
def rule(monkeypatch):
    monkeypatch.setattr(js_semantic, "RULES", [_synthetic])


def _on_detector(tmp_path):
    """A detector with the channel turned on (advanced.js_hollow_enabled, off by default),
    its config outside the scanned project."""
    from slop_detector.core import SlopDetector

    config = _write(tmp_path, "hollow_on.yaml", ON)
    return SlopDetector(config_path=str(config), read_only=True)


def _write(tmp_path, rel, text):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- states -------------------------------------------------------------------


def test_b1_an_empty_channel_is_not_a_measurement(tmp_path, monkeypatch):
    monkeypatch.setattr(js_semantic, "RULES", [])  # R1 is registered by default since 3.21
    result = JSAnalyzer(hollow_enabled=True).analyze(str(_write(tmp_path, "src/a.js", JS)))
    assert result.semantic_coverage == {} and result.semantic_findings == []
    assert result.to_dict()["semantic_coverage"] == {}


def test_b1_a_parse_error_leaves_the_whole_file_unjudged(tmp_path, rule):
    broken = JS + "function broken(x) {\n  return x +\n}\n"
    result = JSAnalyzer(hollow_enabled=True).analyze(str(_write(tmp_path, "src/b.js", broken)))
    assert result.semantic_coverage == {"state": "UNMEASURED", "reason": "parse_error"}
    assert result.semantic_findings == []  # not even the functions before the error


def test_b1_without_a_parser_the_channel_does_not_run(tmp_path, rule, monkeypatch):
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    result = JSAnalyzer(hollow_enabled=True).analyze(str(_write(tmp_path, "src/a.js", JS)))
    assert result.semantic_coverage == {"state": "UNMEASURED", "reason": "no_parser"}
    assert not result.ast_mode


def _in_scan(root, rel, text=JS):
    """Analyze `root/rel` as a project scan of `root` does (scan root set)."""
    from slop_detector.project_resolution import scan_root_scope

    path = _write(root, rel, text)
    with scan_root_scope(root):
        return JSAnalyzer(hollow_enabled=True).analyze(str(path))


@pytest.mark.parametrize(
    "rel",
    [
        "src/a.test.ts",
        "src/a.spec.jsx",
        "src/a.test-d.ts",
        "src/a.spec-d.mts",
        "src/__tests__/a.js",
        "src/__mocks__/a.js",
        "src/__fixtures__/a.ts",
        "test/a.ts",
        "tests/a.js",
    ],
)
def test_b1_a_test_file_is_skipped_by_the_new_channel_only(tmp_path, rule, rel):
    result = _in_scan(tmp_path, rel)
    assert result.semantic_coverage == {"state": "NOT_APPLICABLE", "reason": "test_file"}
    # the structural rules still read it (their own masking may hide test logging)
    assert result.ast_mode and (result.issues or result.masked_issues)


@pytest.mark.parametrize("rel", ["src/latest/a.js", "src/contest.ts", "src/testing.js"])
def test_b1_a_name_that_only_contains_test_is_not_a_test(tmp_path, rule, rel):
    assert _in_scan(tmp_path, rel).semantic_coverage["state"] == "MEASURED"


# --- B1.1 scope correction (C5) -------------------------------------------------


def test_b11_a_test_folder_above_the_scan_root_does_not_exclude_the_project(tmp_path, rule):
    project = tmp_path / "test" / "my-product"  # `test` is outside the project
    assert _in_scan(project, "src/service.js").semantic_coverage["state"] == "MEASURED"


def test_b11_without_a_scan_root_only_the_file_name_counts(tmp_path, rule):
    # a single-file scan: the folders above the file are not the project's
    path = _write(tmp_path / "test", "service.js", JS)
    assert (
        JSAnalyzer(hollow_enabled=True).analyze(str(path)).semantic_coverage["state"] == "MEASURED"
    )
    named = _write(tmp_path / "x", "service.test.js", JS)
    assert (
        JSAnalyzer(hollow_enabled=True).analyze(str(named)).semantic_coverage["reason"]
        == "test_file"
    )


def test_b11_a_benchmark_is_measured_and_marked(tmp_path, rule):
    coverage = _in_scan(tmp_path, "src/parse.bench.ts").semantic_coverage
    assert (coverage["state"], coverage["role"]) == ("MEASURED", "benchmark")


@pytest.mark.parametrize(
    "header",
    [
        "// @generated\n",
        "/* Code generated by protoc-gen-ts. DO NOT EDIT. */\n",
        "// This file was generated by openapi-generator.\n// Do not edit manually.\n",
    ],
)
def test_b11_a_generated_file_with_a_strong_header_is_not_applicable(tmp_path, rule, header):
    coverage = _in_scan(tmp_path, "src/api.ts", header + JS).semantic_coverage
    assert coverage == {"state": "NOT_APPLICABLE", "reason": "generated_file"}


@pytest.mark.parametrize(
    "text",
    [
        "// Generated by create-app\n" + JS,  # names a generator, no edit warning
        JS + "// @generated\n",  # not in the leading comments
        "function f() { return '@generated do not edit'; }\n" + JS,  # text in code
        "const x = 1;\n// @generated\n" + JS,  # after the first code
        # B11-001: prose, not a generator header
        "// This function processes generated data.\n// Do not edit the default configuration.\n"
        + JS,
        "// Files with the @generated tag are skipped by our linter.\n" + JS,  # a mention
    ],
)
def test_b11_weak_or_late_generated_text_is_not_enough(tmp_path, rule, text):
    assert _in_scan(tmp_path, "src/api.ts", text).semantic_coverage["state"] == "MEASURED"


def test_b11_exclusions_are_counted_by_reason(tmp_path, monkeypatch, rule):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = tmp_path / "test" / "proj"
    _write(root, "web/a.js", JS)
    _write(root, "web/a.test.js", JS)
    _write(root, "web/gen.ts", "// @generated\n" + JS)
    # a test folder below the root that discovery keeps (it drops tests/ folders):
    # told apart from the file name alone only with the scan root
    _write(root, "web/__tests__/b.js", JS)
    header, _ = _records(_on_detector(tmp_path).analyze_project(str(root)))
    js = header["hollow_by_language"]["javascript"]
    assert js["files"] == {"MEASURED": 1, "NOT_APPLICABLE": 3}
    assert js["reasons"] == {"generated_file": 1, "test_file": 2}
    assert js["state"] == "MEASURED"


def test_b1_a_rule_that_raises_is_unmeasured_not_clean(tmp_path, monkeypatch):
    def broken(root, content):
        raise RuntimeError("defect")

    monkeypatch.setattr(js_semantic, "RULES", [broken])
    result = JSAnalyzer(hollow_enabled=True).analyze(str(_write(tmp_path, "src/a.js", JS)))
    assert result.semantic_coverage["state"] == "UNMEASURED"
    assert result.semantic_coverage["reason"] == "error"


# --- score and identity -------------------------------------------------------


def test_b1_candidates_never_reach_the_scored_issues(tmp_path, monkeypatch):
    path = str(_write(tmp_path, "src/a.js", JS))
    without = JSAnalyzer(hollow_enabled=True).analyze(path)
    monkeypatch.setattr(js_semantic, "RULES", [_synthetic])
    with_rule = JSAnalyzer(hollow_enabled=True).analyze(path)
    assert [i.to_dict() for i in with_rule.issues] == [i.to_dict() for i in without.issues]
    assert (with_rule.slop_score, with_rule.status) == (without.slop_score, without.status)
    assert with_rule.semantic_coverage["state"] == "MEASURED"
    assert {f.function for f in with_rule.semantic_findings} == {"save", "load", "size"}


def test_b1_each_candidate_is_bound_to_its_line(tmp_path, rule):
    result = JSAnalyzer(hollow_enabled=True).analyze(str(_write(tmp_path, "src/a.js", JS)))
    by_name = {f.function: f for f in result.semantic_findings}
    assert by_name["save"].locator == "L1" and by_name["save"].fingerprint
    # load and size share line 6: same fingerprint, told apart by their order
    assert by_name["load"].fingerprint == by_name["size"].fingerprint
    assert {by_name["load"].locator, by_name["size"].locator} == {"L6#1", "L6#2"}
    assert result.to_dict()["semantic_findings"][0]["locator"] == "L1"


def _project(tmp_path):
    root = tmp_path / "proj"
    _write(root, "app/main.py", "def run(x):\n    return x * 2\n")
    _write(root, "web/a.js", JS)
    return root


def _records(result):
    from slop_detector.ai_report import render_ai_report

    lines = render_ai_report(result).splitlines()
    return json.loads(lines[0]), [json.loads(line) for line in lines[1:]]


def test_b1_one_id_in_every_report(tmp_path, rule, monkeypatch):
    from slop_detector.ai_report_md import render_ai_report_md
    from slop_detector.renderer_html import generate_html_report
    from slop_detector.renderer_markdown import generate_markdown_report

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    result = _on_detector(tmp_path).analyze_project(str(_project(tmp_path)))
    header, records = _records(result)
    ids = {r["id"] for r in records if r["kind"] == "REVIEW_CANDIDATE" and r["file"] == "web/a.js"}
    assert len(ids) == 3
    for text in (
        generate_markdown_report(result),
        generate_html_report(result),
        render_ai_report_md(result, mode="agent"),
    ):
        assert ids <= set(_ID.findall(text))
    assert header["hollow_by_language"]["javascript"]["state"] == "MEASURED"
    assert "By language:" in generate_markdown_report(result)


def test_b1_per_language_states_next_to_the_unchanged_total(tmp_path, monkeypatch, rule):
    from slop_detector.renderer_markdown import generate_markdown_report

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = _project(tmp_path)
    _write(root, "web/broken.js", "function f(x) {\n  return x +\n}\n")
    _write(root, "web/a.test.js", JS)
    result = _on_detector(tmp_path).analyze_project(str(root))
    header, _ = _records(result)
    by_language = header["hollow_by_language"]
    assert by_language["python"]["state"] == "MEASURED"
    assert by_language["javascript"] == {
        "state": "PARTIAL",
        "files": {"MEASURED": 1, "NOT_APPLICABLE": 1, "UNMEASURED": 1},
        "reasons": {"parse_error": 1, "test_file": 1},
    }
    assert header["measurement"]["hollow"] == "PARTIAL"  # the total: MEASURED and UNMEASURED
    assert "- By language: javascript PARTIAL (parse_error 1, test_file 1); python MEASURED" in (
        generate_markdown_report(result)
    )


def test_b1_test_files_alone_do_not_lower_the_total(tmp_path, monkeypatch, rule):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = _project(tmp_path)
    _write(root, "web/a.test.js", JS)
    header, _ = _records(_on_detector(tmp_path).analyze_project(str(root)))
    assert header["measurement"]["hollow"] == "MEASURED"
    assert header["hollow_by_language"]["javascript"]["state"] == "MEASURED"


def test_b1_a_python_only_report_has_no_new_line(tmp_path, monkeypatch):
    from slop_detector.renderer_markdown import generate_markdown_report

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = tmp_path / "py"
    _write(root, "app/main.py", "def run(x):\n    return x * 2\n")
    result = _on_detector(tmp_path).analyze_project(str(root))
    assert "By language" not in generate_markdown_report(result)
    assert set(_records(result)[0]["hollow_by_language"]) == {"python"}


# --- snapshot / prove ----------------------------------------------------------


@pytest.fixture
def loop(tmp_path, monkeypatch, rule):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = _project(tmp_path)
    _write(root, ".slopconfig.yaml", ON)  # snapshot and prove read the project config
    from slop_detector.service.prove import take_snapshot

    before = tmp_path / "before.json"
    before.write_text(json.dumps(take_snapshot(root)), encoding="utf-8")
    return root, before


def _states(receipt, kind_rule):
    return {
        (i["rule"], i["symbol"]): (i["state"], i["reason"])
        for i in receipt["items"]
        if i["rule"] in kind_rule
    }


def test_b1_snapshot_keeps_js_files_measured_and_records_the_hollow_state(loop):
    root, before = loop
    snap = json.loads(before.read_text(encoding="utf-8"))
    entry = snap["inventory"]["web/a.js"]
    assert entry["measured"] is True and entry["semantic"] == "MEASURED"
    kinds = {r["kind"] for r in snap["items"] if r["file"] == "web/a.js"}
    assert kinds == {"FINDING", "REVIEW_CANDIDATE"}


def test_b1_a_candidate_whose_channel_stops_is_held_not_fixed(loop, monkeypatch):
    from slop_detector.service.prove import prove

    root, before = loop
    monkeypatch.setattr(js_semantic, "RULES", [])  # the channel no longer runs: no_rules
    js = root / "web" / "a.js"
    js.write_text(JS.replace("  console.log(record);\n", ""), encoding="utf-8")
    receipt = prove(root, before)
    states = _states(receipt, {"success_without_effect", "js_console_log"})
    for name in ("save", "load", "size"):
        assert states[("success_without_effect", name)] == ("HOLD", "not_measured"), name
    # the structural finding of the same file does not depend on this channel: its
    # rules still measured the file and its function is found again (3.23.1)
    console = [i for i in receipt["items"] if i["rule"] == "js_console_log"]
    assert console and all(
        (i["state"], i["reason"]) == ("FIXED_CANDIDATE", "finding_gone") for i in console
    )
    assert not any(
        i["state"] == "FIXED_CANDIDATE"
        for i in receipt["items"]
        if i["rule"] == "success_without_effect"
    )


def test_b1_a_parse_error_after_the_fix_holds_the_candidates(loop):
    from slop_detector.service.prove import prove

    root, before = loop
    js = root / "web" / "a.js"
    js.write_text("function save(record) {\n  return true +\n}\n", encoding="utf-8")
    receipt = prove(root, before)
    for item in receipt["items"]:
        if item["rule"] == "success_without_effect":
            assert (item["state"], item["reason"]) == ("HOLD", "not_measured"), item
    # the hollow channel's parse_error does not make the file unmeasured for the
    # structural findings: they keep their 3.20 reason
    console = [i for i in receipt["items"] if i["rule"] == "js_console_log"]
    assert console and all(i["reason"] == "symbol_unverifiable" for i in console)
    assert json.loads(Path(before).read_text(encoding="utf-8"))["inventory"]["web/a.js"]["measured"]


# --- B1.3 coverage: functions, undecided functions, per-rule events --------------


def _undecided_twice(facts, content):
    """Leaves each async function undecided for two reasons (two events, one function)."""
    out = js_semantic.RuleOutcome()
    for f in facts.functions:
        if f.is_async:
            out.targets += 1
            out.undecided += [(f, "promise_unknown"), (f, "external_call")]
    return out


def test_b13_coverage_counts_functions_unique_undecided_and_events(tmp_path, monkeypatch):
    monkeypatch.setattr(js_semantic, "RULES", [_synthetic, _undecided_twice])
    source = "async function a() {}\nasync function b() {}\nfunction c() {}\nconst d = () => 1;\n"
    coverage = _in_scan(tmp_path, "src/x.js", source).semantic_coverage
    assert coverage == {
        "state": "MEASURED",
        "functions": 4,  # extracted; not every rule evaluates all of them
        "rule_targets": {"_synthetic": 3, "_undecided_twice": 2},
        "undecided_functions": 2,  # a and b, once each
        "unknown_reasons": {
            "_undecided_twice:external_call": 2,
            "_undecided_twice:promise_unknown": 2,
        },
        "decided": {},  # 3.23.1: kept by kind; these synthetic rules report no known kind
    }
    assert "effect_states" not in coverage  # no effect analysis yet: nothing manufactured


def test_b13_undecided_js_functions_reach_the_report_total(tmp_path, monkeypatch):
    monkeypatch.setattr(js_semantic, "RULES", [_synthetic, _undecided_twice])
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = tmp_path / "proj"
    _write(root, "web/x.js", "async function a() {}\nfunction c() {}\n")
    header, _ = _records(_on_detector(tmp_path).analyze_project(str(root)))
    assert header["hollow_not_decidable"] == 1
    assert header["hollow_functions"] >= 2  # the JS functions are counted with Python's
