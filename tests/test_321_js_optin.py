"""3.21 opt-in: the JS/TS hollow channel runs only when `advanced.js_hollow_enabled` is true.

Off (the default) is the 3.20 output: no channel, coverage `{}`, whether or not a parser
is installed. On runs the registered R1-R4: MEASURED, or UNMEASURED no_parser when the
[js] parser is missing, with the test-file, generated-file and parse-error states kept.
The setting belongs to each analyzer, never to the module: two detectors in one process
can disagree. Snapshot/prove read a toggle as a measurement change and never as a fix.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.config import Config, ConfigError
from slop_detector.core import SlopDetector
from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer
from slop_detector.service.scan import ScanRequest, ScanService

needs_parser = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

KIND = "success_without_effect"
SRC = (
    "export {};\n"
    "function writeRecord(record) {\n  return null;\n}\n"
    "function save(record) {\n  writeRecord(record);\n  return { ok: true };\n}\n"
    'function log() {\n  console.log("x");\n}\n'
)
RULE_NAMES = {"async_completion", "effect_contract", "failure_handling", "input_contract"}


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _yaml(path, enabled):
    value = "true" if enabled else "false"
    return _write(path, f"advanced:\n  js_hollow_enabled: {value}\n")


def _found(result):
    return [(f.kind, f.function) for f in result.semantic_findings]


def _structure(result):
    return (
        [(i.pattern_id, i.line, i.fingerprint, i.locator) for i in result.issues],
        result.slop_score,
        result.status,
        result.source_sha256,
    )


# --- configuration ----------------------------------------------------------------------


def test_the_channel_is_off_by_default():
    config = Config()
    assert config.get("advanced.js_hollow_enabled") is False
    assert config.js_hollow_enabled() is False


def test_the_setting_is_a_boolean(tmp_path):
    bad = _write(tmp_path / "bad.yaml", 'advanced:\n  js_hollow_enabled: "true"\n')
    with pytest.raises(ConfigError, match="js_hollow_enabled"):
        Config(str(bad))
    assert Config(str(_yaml(tmp_path / "on.yaml", True))).js_hollow_enabled() is True


# --- analyzer -----------------------------------------------------------------------------


def test_off_is_no_channel_with_or_without_a_parser(tmp_path, monkeypatch):
    path = str(_write(tmp_path / "src" / "a.js", SRC))
    result = JSAnalyzer().analyze(path)
    assert result.semantic_coverage == {} and result.semantic_findings == []
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    result = JSAnalyzer().analyze(path)
    assert result.semantic_coverage == {} and result.semantic_findings == []


def test_on_without_a_parser_is_unmeasured(tmp_path, monkeypatch):
    path = str(_write(tmp_path / "src" / "a.js", SRC))
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    result = JSAnalyzer(hollow_enabled=True).analyze(path)
    assert result.semantic_coverage == {"state": "UNMEASURED", "reason": "no_parser"}


@needs_parser
def test_on_runs_the_registered_rules(tmp_path):
    result = JSAnalyzer(hollow_enabled=True).analyze(str(_write(tmp_path / "src" / "a.js", SRC)))
    assert result.semantic_coverage["state"] == "MEASURED"
    assert set(result.semantic_coverage["rule_targets"]) == RULE_NAMES
    assert (KIND, "save") in _found(result)


@needs_parser
def test_on_keeps_the_test_file_and_parse_error_states(tmp_path):
    on = JSAnalyzer(hollow_enabled=True)
    test_file = on.analyze(str(_write(tmp_path / "a.test.js", SRC)))
    assert test_file.semantic_coverage == {"state": "NOT_APPLICABLE", "reason": "test_file"}
    broken = on.analyze(str(_write(tmp_path / "b.js", "function f( {\n")))
    assert broken.semantic_coverage == {"state": "UNMEASURED", "reason": "parse_error"}


@needs_parser
def test_the_structural_result_is_the_same_on_and_off(tmp_path):
    path = str(_write(tmp_path / "src" / "a.js", SRC))
    off, on = JSAnalyzer().analyze(path), JSAnalyzer(hollow_enabled=True).analyze(path)
    assert off.issues and _structure(off) == _structure(on)
    assert on.semantic_findings and not off.semantic_findings


@needs_parser
def test_two_detectors_in_one_process_keep_their_own_setting(tmp_path):
    path = str(_write(tmp_path / "src" / "a.js", SRC))
    rules = list(js_semantic.RULES)
    on = SlopDetector(config_path=str(_yaml(tmp_path / "on.yaml", True)), read_only=True)
    off = SlopDetector(read_only=True)
    assert on.analyze_js_file(path).semantic_coverage["state"] == "MEASURED"
    assert off.analyze_js_file(path).semantic_coverage == {}
    assert on.analyze_js_file(path).semantic_coverage["state"] == "MEASURED"
    assert js_semantic.RULES == rules  # the module list is never the switch


# --- scan service: project and single file read the same setting -----------------------


@needs_parser
@pytest.mark.parametrize("single_file", [False, True])
def test_the_scan_reads_the_project_config(tmp_path, monkeypatch, single_file):
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    js = _write(root / "web" / "a.js", SRC)
    target = js if single_file else root

    def coverage():
        result = ScanService().run(ScanRequest(target=target)).result
        (only,) = result.js_file_results
        return only.semantic_coverage

    assert coverage() == {}
    _yaml((js.parent if single_file else root) / ".slopconfig.yaml", True)
    assert coverage()["state"] == "MEASURED"


# --- snapshot / prove -------------------------------------------------------------------


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    _write(root / "app" / "main.py", "def run(x):\n    return x * 2\n")
    _write(root / "web" / "a.js", SRC)
    return root


def _snapshot(root, path):
    from slop_detector.service.prove import take_snapshot

    path.write_text(json.dumps(take_snapshot(root)), encoding="utf-8")
    return path


def _candidates(receipt):
    return {i["symbol"]: (i["state"], i["reason"]) for i in receipt["items"] if i["rule"] == KIND}


@needs_parser
def test_prove_on_then_on_keeps_the_candidate(proj, tmp_path):
    from slop_detector.service.prove import prove

    _yaml(proj / ".slopconfig.yaml", True)
    receipt = prove(proj, _snapshot(proj, tmp_path / "before.json"))
    assert _candidates(receipt) == {"save": ("PERSISTS", "same_id")}
    assert "measurement_changed" not in receipt["reasons"]


@needs_parser
def test_prove_on_then_off_holds_the_candidate(proj, tmp_path):
    from slop_detector.service.prove import prove

    _yaml(proj / ".slopconfig.yaml", True)
    before = _snapshot(proj, tmp_path / "before.json")
    _yaml(proj / ".slopconfig.yaml", False)
    receipt = prove(proj, before)
    assert _candidates(receipt) == {"save": ("HOLD", "not_measured")}
    assert "measurement_changed" in receipt["reasons"] and receipt["acceptance"] == "HOLD"


@needs_parser
def test_prove_off_then_on_is_a_measurement_change(proj, tmp_path):
    from slop_detector.service.prove import prove

    before = _snapshot(proj, tmp_path / "before.json")
    assert not [
        r for r in json.loads(before.read_text(encoding="utf-8"))["items"] if r["rule"] == KIND
    ]
    _yaml(proj / ".slopconfig.yaml", True)
    receipt = prove(proj, before)
    assert "measurement_changed" in receipt["reasons"] and receipt["acceptance"] == "HOLD"


def test_prove_off_then_off_has_no_candidate_and_no_fix(proj, tmp_path):
    from slop_detector.service.prove import prove

    receipt = prove(proj, _snapshot(proj, tmp_path / "before.json"))
    assert _candidates(receipt) == {}
    assert "measurement_changed" not in receipt["reasons"]
    assert not any(i["state"] == "FIXED_CANDIDATE" for i in receipt["items"])
