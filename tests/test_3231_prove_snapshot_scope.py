"""3.23.1: what a snapshot keeps for `prove`, and what a receipt keeps when the two
measurements differ.

A snapshot keeps the JS/TS names `prove` reads from it and nothing more: the names
holding a finding's line, with every definition of each (duplicates and two
definitions on the same lines stay visible). Where each rule decided a function is
read from prove's own re-scan, so the snapshot does not store it. `prove` reads the
names of a re-scanned file once.

When the measurement changed (another detector version or configuration), an item
whose finding is gone stays HOLD `measurement_changed`. The receipt keeps, under
`comparison`, what the comparison gives when the measurements are read as equal,
marked ADVISORY_ONLY: it never makes the item a fix candidate, the receipt
REVIEWABLE or the exit code 0, and no other hold is replaced by it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from slop_detector.languages import js_analyzer

needs_js = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

LOAD = "def load(path):\n    try:\n        return open(path).read()\n    except:\n        pass\n"
FIXED_LOAD = "def load(path):\n    with open(path) as f:\n        return f.read()\n"
HIDDEN_LOAD = LOAD.replace(
    "    except:\n", "    # slop-disable-next-line bare_except\n    except:\n"
)
REPORT = 'export function report(x) {\n  console.log("x", x);\n  return x;\n}\n'
FIXED_REPORT = REPORT.replace('  console.log("x", x);\n', "")
ADVISORY = {"authority": "ADVISORY_ONLY", "measurement_comparable": False}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    root.mkdir()
    return root


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _snapshot(root: Path, tmp_path: Path, files, edit=None) -> Path:
    """Snapshot `files`; `edit(snapshot)` changes the stored one (digest recomputed)."""
    from slop_detector.service.prove import _digest, take_snapshot

    for rel, text in files.items():
        _write(root, rel, text)
    snapshot = take_snapshot(root)
    if edit is not None:
        edit(snapshot)
        snapshot["self_digest"] = _digest({k: v for k, v in snapshot.items() if k != "self_digest"})
    before = tmp_path / "before.json"
    before.write_text(json.dumps(snapshot), encoding="utf-8")
    return before


def _other_detector(snapshot) -> None:
    snapshot["measurement"]["fingerprint"] = "0" * 64  # as a snapshot of another version


def _item(receipt, rule):
    found = [i for i in receipt["items"] if i["rule"] == rule]
    assert len(found) == 1, receipt["items"]
    return found[0]


# --- the names a snapshot keeps ----------------------------------------------------------

NESTED = (
    "export class Orders {\n"  # 1
    "  save(r) {\n"  # 2
    "    const pick = () => r;\n"  # 3
    "    return pick();\n"  # 4
    "  }\n"  # 5
    "}\n"  # 6
    "export const api = {\n"  # 7
    "  save(r) { return r; },\n"  # 8
    "};\n"  # 9
    "const a = () => 1; const b = () => 2;\n"  # 10
    "function save(r) {\n"  # 11
    "  return r;\n"  # 12
    "}\n"  # 13
    "function save(r) {\n"  # 14
    "  return r;\n"  # 15
    "}\n"  # 16
)


@needs_js
def test_the_kept_names_place_every_line_as_all_the_names_do(tmp_path):
    # enclosing (the innermost name, a tie, the module) and the definitions of the name
    # it gives are the same with the kept names as with all of them, line by line
    from slop_detector.finding_identity import MODULE, read_source
    from slop_detector.languages.js_symbols import enclosing, symbol_spans
    from slop_detector.service.prove import _holding_names

    path = tmp_path / "a.js"
    path.write_text(NESTED, encoding="utf-8")
    full = symbol_spans(path, read_source(str(path))[1])
    assert full is not None and len(full["save"]) == 2  # the case is the one intended
    lines = range(1, NESTED.count("\n") + 2)
    for line in lines:
        kept = _holding_names(full, {line})
        name = enclosing(full, line)
        assert enclosing(kept, line) == name, line
        if name not in (None, MODULE):
            assert kept[name] == full[name], line
    assert enclosing(full, 10) is None  # a and b on one line: a tie, kept as a tie
    assert _holding_names(full, set(lines)) == full


@needs_js
def test_prove_reads_the_names_of_a_changed_file_once(proj, tmp_path, monkeypatch):
    from slop_detector.languages import js_symbols
    from slop_detector.service.prove import prove

    _write(proj, ".slopconfig.yaml", "advanced:\n  js_hollow_enabled: true\n")
    two = REPORT + REPORT.replace("report", "audit")
    before = _snapshot(proj, tmp_path, {"web/a.js": two, "web/keep.js": REPORT})
    _write(proj, "web/a.js", FIXED_REPORT + FIXED_REPORT.replace("report", "audit"))
    read = []
    real = js_symbols.symbol_spans
    monkeypatch.setattr(js_symbols, "symbol_spans", lambda p, d: read.append(p.name) or real(p, d))
    receipt = prove(proj, before)
    changed = [i["state"] for i in receipt["items"] if i["file"] == "web/a.js"]
    assert changed == ["FIXED_CANDIDATE", "FIXED_CANDIDATE"]
    assert read == ["a.js"]  # once for its two items; keep.js did not change


# --- a measurement that changed: HOLD, with the comparison kept as advice ------------------


def test_a_fix_under_another_measurement_stays_held_with_the_comparison_kept(proj, tmp_path):
    from slop_detector.service.prove import prove

    before = _snapshot(proj, tmp_path, {"app/load.py": LOAD}, edit=_other_detector)
    _write(proj, "app/load.py", FIXED_LOAD)
    receipt = prove(proj, before)
    item = _item(receipt, "bare_except")
    assert (item["state"], item["reason"]) == ("HOLD", "measurement_changed")
    assert item["comparison"] == dict(ADVISORY, state="FIXED_CANDIDATE", reason="finding_gone")
    # nothing counts the advice: no fix, HOLD, and the summary counts the item as HOLD
    assert receipt["acceptance"] == "HOLD"
    assert {"no_fix", "measurement_changed"} <= set(receipt["reasons"])
    assert receipt["changed"]["counts"] == {"HOLD": 1}
    assert "finding_gone" in receipt["reason_meanings"]


def test_the_comparison_does_not_hide_a_suppression(proj, tmp_path):
    from slop_detector.service.prove import prove

    before = _snapshot(proj, tmp_path, {"app/load.py": LOAD}, edit=_other_detector)
    _write(proj, "app/load.py", HIDDEN_LOAD)
    item = _item(prove(proj, before), "bare_except")
    assert (item["state"], item["reason"]) == ("HOLD", "measurement_changed")
    assert item["comparison"] == dict(ADVISORY, state="HOLD", reason="suppressed")


def test_the_same_measurement_has_no_comparison(proj, tmp_path):
    from slop_detector.service.prove import prove

    before = _snapshot(proj, tmp_path, {"app/load.py": LOAD})
    _write(proj, "app/load.py", FIXED_LOAD)
    item = _item(prove(proj, before), "bare_except")
    assert (item["state"], item["reason"]) == ("FIXED_CANDIDATE", "finding_gone")
    assert "comparison" not in item


@needs_js
def test_a_js_finding_without_names_keeps_its_own_hold_and_no_comparison(proj, tmp_path):
    # a 3.23.0 snapshot has no names: its JS/TS items stay symbol_unverifiable, never a
    # fix candidate as advice either
    from slop_detector.service.prove import prove

    def old(snapshot):
        _other_detector(snapshot)
        for entry in snapshot["inventory"].values():
            if entry["language"] == "javascript":
                for field in ("symbols", "idle", "silent", "held_by"):
                    entry.pop(field, None)

    _write(proj, ".slopconfig.yaml", "advanced:\n  js_hollow_enabled: true\n")
    before = _snapshot(proj, tmp_path, {"web/r.js": REPORT, "app/load.py": LOAD}, edit=old)
    _write(proj, "web/r.js", FIXED_REPORT)
    _write(proj, "app/load.py", FIXED_LOAD)
    receipt = prove(proj, before)
    js = _item(receipt, "js_console_log")
    assert (js["state"], js["reason"]) == ("HOLD", "symbol_unverifiable")
    assert "comparison" not in js
    assert _item(receipt, "bare_except")["comparison"]["state"] == "FIXED_CANDIDATE"


def test_the_cli_exit_and_report_keep_the_hold(proj, tmp_path, capsys):
    from slop_detector.cli_prove import run

    before = _snapshot(proj, tmp_path, {"app/load.py": LOAD}, edit=_other_detector)
    _write(proj, "app/load.py", FIXED_LOAD)
    assert run("prove", [str(proj), "--before", str(before), "--format", "md"]) == 1
    out = capsys.readouterr().out
    assert "# Prove receipt: HOLD" in out
    assert "advisory comparison (the measurements differ; not a verdict" in out
    assert "FIXED_CANDIDATE finding_gone" in out
