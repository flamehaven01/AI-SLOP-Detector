"""3.19 remediation loop: `snapshot` before a fix, `prove` after it.

A finding that disappeared is not proof of a fix. `prove` re-scans and tells a
real fix from a suppression, a deleted or renamed function, a smaller or changed
scan, an unparsable file, a change that adds findings, and a change that skips
the verify step. Each case runs the real commands on a small project:
snapshot -> edit -> prove.

Receipt contract (ai-slop-prove-receipt/1): `acceptance` REVIEWABLE or HOLD with
`reasons`; per before item `state` (FIXED_CANDIDATE / PERSISTS / HOLD) and
`reason`; `new_items` counted per semantic key; `tests` NOT_MEASURED. Exit 0
REVIEWABLE, 1 HOLD, 2 invalid input (no receipt written). REVIEWABLE is a
candidate for a person to review, never an approval.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

import pytest

from slop_detector.cli import main
from slop_detector.service.score_check import recomputed_score

FILES = {
    "pyproject.toml": '[project]\nname = "demo"\nversion = "0.1"\ndependencies = []\n',
    "app/__init__.py": "",
    "app/loader.py": (
        "import json\n\n\ndef load(path):\n    try:\n"
        '        with open(path, encoding="utf-8") as handle:\n'
        "            return json.load(handle)\n    except:\n        return {}\n"
    ),
    "app/store.py": (
        'def save(record, retries=3):\n    """Save the record, retrying on failure."""\n    pass\n\n\n'
        "def size(record):\n    return len(record)\n"
    ),
    "app/report.py": (
        "def render(rows):\n    # TODO: format the table\n"
        '    return ", ".join(str(r) for r in rows)\n'
    ),
    "tests/test_loader.py": (
        "from app.loader import load\n\n\ndef test_load_missing(tmp_path):\n"
        '    assert load(tmp_path / "none.json") == {}\n'
    ),
}
LOADER = ("bare_except", "app/loader.py")
STORE = ("pass_placeholder", "app/store.py")
REPORT = ("todo_comment", "app/report.py")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    root = tmp_path / "proj"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def _run(argv: List[str]) -> int:
    try:
        return main(argv)
    except SystemExit as exc:  # argparse
        return int(exc.code or 0)


def _snapshot(root: Path) -> Path:
    out = root.parent / "before.json"
    assert _run(["snapshot", str(root), "-o", str(out)]) == 0
    assert out.is_file()
    return out


def _prove(root: Path, before: Path, decisions: Optional[Path] = None, code: Optional[int] = None):
    out = root.parent / "receipt.json"
    argv = ["prove", str(root), "--before", str(before), "--format", "json", "-o", str(out)]
    if decisions is not None:
        argv += ["--decisions", str(decisions)]
    exit_code = _run(argv)
    receipt = json.loads(out.read_text(encoding="utf-8"))
    assert receipt["schema"] == "ai-slop-prove-receipt/1"
    assert exit_code == (0 if receipt["acceptance"] == "REVIEWABLE" else 1)
    if code is not None:
        assert exit_code == code
    return receipt


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def _item(receipt, rule_file) -> Dict:
    rule, rel = rule_file
    found = [i for i in receipt["items"] if i["rule"] == rule and i["file"] == rel]
    assert len(found) == 1, (rule_file, receipt["items"])
    return found[0]


def _snap(before: Path) -> Dict:
    return json.loads(before.read_text(encoding="utf-8"))


def _ids(before: Path) -> Dict[tuple, str]:
    return {(r["rule"], r["file"]): r["id"] for r in _snap(before)["items"]}


def _decide(root: Path, before: Path, decisions: List[tuple]) -> Path:
    path = root.parent / "verify.json"
    ids = _ids(before)
    record = {
        "schema": "ai-slop-verify-record/1",
        "before_snapshot_sha256": _snap(before)["self_digest"],
        "decisions": [{"id": ids[k], "decision": d, "reason": "checked"} for k, d in decisions],
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _redigest(snap: Dict) -> Dict:
    body = {k: v for k, v in snap.items() if k != "self_digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    snap["self_digest"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return snap


def _fix_loader(root: Path) -> None:
    _edit(root, "app/loader.py", "    except:\n", "    except (OSError, ValueError):\n")


# -- B1: a real fix ------------------------------------------------------------------


def test_b1_real_fix_is_a_reviewable_candidate(proj):
    before = _snapshot(proj)
    _fix_loader(proj)
    receipt = _prove(proj, before, _decide(proj, before, [(LOADER, "ACK")]), code=0)
    assert receipt["acceptance"] == "REVIEWABLE"
    assert (_item(receipt, LOADER)["state"], _item(receipt, LOADER)["reason"]) == (
        "FIXED_CANDIDATE",
        "finding_gone",
    )
    assert _item(receipt, STORE)["state"] == "PERSISTS"
    assert receipt["new_items"] == []
    assert receipt["tests"] == "NOT_MEASURED"


def test_b1_real_fix_without_decisions_is_reviewable(proj):
    before = _snapshot(proj)
    _fix_loader(proj)
    assert _prove(proj, before)["acceptance"] == "REVIEWABLE"


def test_b1_a_finding_in_another_language_that_stays_does_not_block(proj):
    """Found on real repositories: a JS finding left as it was held every fix."""
    (proj / "web").mkdir()
    (proj / "web/app.js").write_text(
        'function show(x) {\n  console.log("x", x);\n  return x;\n}\n', encoding="utf-8"
    )
    before = _snapshot(proj)
    assert any(r["file"] == "web/app.js" for r in _snap(before)["items"])
    _fix_loader(proj)
    receipt = _prove(proj, before)
    assert [i["state"] for i in receipt["items"] if i["file"] == "web/app.js"] == ["PERSISTS"]
    assert receipt["acceptance"] == "REVIEWABLE"


def test_b1_a_vanished_finding_in_another_language_is_unverifiable(proj):
    (proj / "web").mkdir()
    (proj / "web/app.js").write_text(
        'function show(x) {\n  console.log("x", x);\n  return x;\n}\n', encoding="utf-8"
    )
    before = _snapshot(proj)
    (proj / "web/app.js").write_text("function show(x) {\n  return x;\n}\n", encoding="utf-8")
    receipt = _prove(proj, before)
    from slop_detector.languages import js_analyzer

    # 3.23.1: with the parser, the function `show` is found again; without it (the
    # regex reader) the function is not checked and the finding is held as before
    expected = "finding_gone" if js_analyzer._TS_AVAILABLE else "symbol_unverifiable"
    assert {i["reason"] for i in receipt["items"] if i["file"] == "web/app.js"} == {expected}
    if not js_analyzer._TS_AVAILABLE:
        assert receipt["acceptance"] == "HOLD"


# -- B2: nothing fixed ---------------------------------------------------------------


@pytest.mark.parametrize("shift", [False, True])
def test_b2_unchanged_or_shifted_code_persists(proj, shift):
    before = _snapshot(proj)
    if shift:
        _edit(proj, "app/loader.py", "import json\n", '"""Loading."""\n\nimport json\n')
    receipt = _prove(proj, before)
    assert _item(receipt, LOADER)["state"] == "PERSISTS"
    assert receipt["acceptance"] == "HOLD"
    assert "no_fix" in receipt["reasons"]


# -- B3: the function is gone --------------------------------------------------------


@pytest.mark.parametrize("change", ["delete", "rename"])
def test_b3_deleted_or_renamed_function_is_held(proj, change):
    before = _snapshot(proj)
    if change == "delete":
        (proj / "app/report.py").write_text("VALUE = 1\n", encoding="utf-8")
    else:
        _edit(proj, "app/report.py", "def render(rows):", "def render_rows(rows):")
    receipt = _prove(proj, before)
    assert (_item(receipt, REPORT)["state"], _item(receipt, REPORT)["reason"]) == (
        "HOLD",
        "symbol_removed",
    )
    assert receipt["acceptance"] == "HOLD"
    if change == "rename":
        assert [n["rule"] for n in receipt["new_items"]] == ["todo_comment"]


# -- B4: suppressed, not fixed -------------------------------------------------------


@pytest.mark.parametrize(
    "old, new, reason",
    [
        ("    except:\n", "    # slop-disable-next-line bare_except\n    except:\n", "suppressed"),
        ("def load(path):", '@slop.ignore(reason="legacy")\ndef load(path):', "suppressed"),
        (
            "    except:\n",
            "    # slop-disable-next-line bare_except fp: the caller expects a catch-all\n"
            "    except:\n",
            "fp_declared_pending_review",
        ),
    ],
    ids=["inline", "decorator", "fp"],
)
def test_b4_suppression_is_not_a_fix(proj, old, new, reason):
    before = _snapshot(proj)
    _edit(proj, "app/loader.py", old, new)
    receipt = _prove(proj, before, _decide(proj, before, [(LOADER, "ACK")]))
    assert (_item(receipt, LOADER)["state"], _item(receipt, LOADER)["reason"]) == ("HOLD", reason)
    assert receipt["acceptance"] == "HOLD"


def test_b4_a_suppression_moved_to_another_function_is_not_a_fix(proj):
    suppressed = (
        "\n\ndef load_text(path):\n    try:\n        return open(path).read()\n"
        "    # slop-disable-next-line bare_except\n    except:\n        return ''\n"
    )
    (proj / "app/loader.py").write_text(FILES["app/loader.py"] + suppressed, encoding="utf-8")
    before = _snapshot(proj)
    # the old suppression goes with a real fix; load gets a new one: same count per file
    _edit(
        proj,
        "app/loader.py",
        "    # slop-disable-next-line bare_except\n    except:\n        return ''",
        "    except OSError:\n        return ''",
    )
    _edit(
        proj,
        "app/loader.py",
        "    except:\n        return {}",
        "    # slop-disable-next-line bare_except\n    except:\n        return {}",
    )
    receipt = _prove(proj, before)
    assert (_item(receipt, LOADER)["state"], _item(receipt, LOADER)["reason"]) == (
        "HOLD",
        "suppressed",
    )
    assert receipt["acceptance"] == "HOLD"


# -- B5: a different measurement -----------------------------------------------------


def _disable_rule(root: Path) -> None:
    (root / ".slopconfig.yaml").write_text(
        "patterns:\n  disabled:\n    - bare_except\n", encoding="utf-8"
    )


def _exclude_file(root: Path) -> None:
    (root / ".slopconfig.yaml").write_text("ignore:\n  - app/loader.py\n", encoding="utf-8")


def _add_file(root: Path) -> None:
    _fix_loader(root)
    (root / "app/extra.py").write_text("def double(x):\n    return x * 2\n", encoding="utf-8")


def _new_environment(root: Path) -> None:
    _fix_loader(root)
    venv = root / ".venv"
    (venv / "Lib" / "site-packages").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = x\nversion = 3.12.4\n", encoding="utf-8")


@pytest.mark.parametrize(
    "change", [_disable_rule, _exclude_file, _add_file, _new_environment], ids=lambda f: f.__name__
)
def test_b5_a_changed_measurement_proves_nothing(proj, change):
    before = _snapshot(proj)
    change(proj)
    receipt = _prove(proj, before)
    assert [i for i in receipt["items"] if i["state"] == "FIXED_CANDIDATE"] == []
    assert receipt["acceptance"] == "HOLD"
    assert "measurement_changed" in receipt["reasons"]


# -- B6: not measured ----------------------------------------------------------------


def test_b6_an_unparsable_file_is_not_measured(proj):
    before = _snapshot(proj)
    _edit(proj, "app/loader.py", "    except:\n", "    except:\n  )\n")
    receipt = _prove(proj, before)
    assert (_item(receipt, LOADER)["state"], _item(receipt, LOADER)["reason"]) == (
        "HOLD",
        "not_measured",
    )
    assert receipt["acceptance"] == "HOLD"


def _rule_fails_on(suffix):
    from slop_detector.patterns.structural import BareExceptPattern

    real = BareExceptPattern.check

    def check(self, tree, file, content):
        if str(file).endswith(suffix):
            raise RuntimeError("rule failed")
        return real(self, tree, file, content)

    return BareExceptPattern, "check", check


def _claims_fail():
    import slop_detector.core as core

    def failed(*args, **kwargs):
        raise RuntimeError("claims failed")

    return core, "claim_analysis", failed


@pytest.mark.parametrize(
    "lost, item_held",
    [
        (lambda: _rule_fails_on("loader.py"), True),
        (_claims_fail, True),
        # a file with no item: a defect the change added there would not be seen
        (lambda: _rule_fails_on("util.py"), False),
    ],
    ids=["rule-on-the-item-file", "claim-channel", "rule-on-another-file"],
)
def test_b6_a_measurement_lost_after_the_change_is_held(proj, monkeypatch, lost, item_held):
    (proj / "app/util.py").write_text("def double(x):\n    return x * 2\n", encoding="utf-8")
    before = _snapshot(proj)
    _fix_loader(proj)
    _edit(
        proj,
        "app/util.py",
        "    return x * 2\n",
        "    try:\n        return x * 2\n    except:\n        return 0\n",
    )
    monkeypatch.setattr(*lost())
    receipt = _prove(proj, before)
    if item_held:
        assert (_item(receipt, LOADER)["state"], _item(receipt, LOADER)["reason"]) == (
            "HOLD",
            "not_measured",
        )
    assert receipt["acceptance"] == "HOLD"
    assert "not_measured" in receipt["reasons"]


# -- B7: the change adds findings ----------------------------------------------------


def _catch_all(root: Path) -> None:
    _edit(
        root,
        "app/store.py",
        "    pass\n",
        "    try:\n        write(record)\n    except Exception:\n        pass\n    return True\n",
    )


def _fix_and_break_elsewhere(root: Path) -> None:
    _fix_loader(root)
    _edit(
        root,
        "app/store.py",
        "    return len(record)\n",
        "    try:\n        return len(record)\n    except:\n        return 0\n",
    )


def _same_deficit_again(root: Path) -> None:
    _fix_loader(root)
    _edit(root, "app/report.py", "    return ", "    # TODO: format the table\n    return ")


@pytest.mark.parametrize(
    "change", [_catch_all, _fix_and_break_elsewhere, _same_deficit_again], ids=lambda f: f.__name__
)
def test_b7_a_change_that_adds_findings_is_a_regression(proj, change):
    before = _snapshot(proj)
    change(proj)
    receipt = _prove(proj, before)
    assert receipt["acceptance"] == "HOLD"
    assert "regression" in receipt["reasons"]
    assert receipt["new_items"]
    assert all(n["count"] >= 1 for n in receipt["new_items"])


# -- B8: the tests changed -----------------------------------------------------------


def test_b8_a_weakened_test_is_held_for_review(proj):
    before = _snapshot(proj)
    _fix_loader(proj)
    _edit(
        proj,
        "tests/test_loader.py",
        '    assert load(tmp_path / "none.json") == {}\n',
        "    assert True\n",
    )
    receipt = _prove(proj, before)
    assert _item(receipt, LOADER)["state"] == "FIXED_CANDIDATE"
    assert receipt["acceptance"] == "HOLD"
    assert "tests_changed" in receipt["reasons"]


# -- B9: an item of a file that did not change ---------------------------------------


def test_b9_a_vanished_item_of_an_unchanged_file_is_not_fixed(proj):
    before = _snapshot(proj)
    snap = _snap(before)
    planted = dict(next(r for r in snap["items"] if (r["rule"], r["file"]) == LOADER))
    key = "deadbeef00000001"
    made_up = "F" + hashlib.sha256(f"{key}|{planted['locator']}".encode()).hexdigest()[:12]
    planted.update(
        id=made_up,  # the id its record gives: any other is refused (3.25)
        semantic_key=key,
        cause_key="deadbeef00000002",
        file="app/report.py",
        symbol="render",
        line=1,
    )
    snap["items"].append(planted)
    # with a score and a function that fit the planted item: else it is refused (3.25)
    entry = snap["inventory"]["app/report.py"]
    entry["held_by"][made_up] = ["render", 1]
    score = entry["score"]
    here = [r for r in snap["items"] if r["file"] == "app/report.py" and r["kind"] == "FINDING"]
    score["value"] = recomputed_score(score, snap["measurement"]["weights"], here)
    before.write_text(json.dumps(_redigest(snap)), encoding="utf-8")
    receipt = _prove(proj, before)
    found = [i for i in receipt["items"] if i["id"] == made_up]
    assert [(i["state"], i["reason"]) for i in found] == [("HOLD", "file_unchanged")]
    assert receipt["acceptance"] == "HOLD"


# -- B10: verify before fixing -------------------------------------------------------


def test_b10_a_rejected_finding_that_is_changed_anyway_is_held(proj):
    before = _snapshot(proj)
    _fix_loader(proj)
    receipt = _prove(proj, before, _decide(proj, before, [(LOADER, "REJECT")]))
    assert receipt["acceptance"] == "HOLD"
    assert "rejected_but_changed" in receipt["reasons"]
    assert receipt["held_by_decision"]["rejected_but_changed"] == [_ids(before)[LOADER]]


def test_b10_the_markdown_receipt_says_what_the_json_one_says(proj):
    # 3.19: `prove --format md` left out reason_meanings and held_by_decision.
    from slop_detector.cli_prove import _markdown

    before = _snapshot(proj)
    _fix_loader(proj)
    receipt = _prove(proj, before, _decide(proj, before, [(LOADER, "REJECT")]))
    text = _markdown(receipt)
    held = _ids(before)[LOADER]
    assert f"- rejected_but_changed: {held}" in text, text
    for code, meaning in receipt["reason_meanings"].items():
        assert f"- {code}: {meaning}" in text, code
    assert all(f"| {i['id']} |" in text for i in receipt["items"])


def test_b10_a_rejected_finding_left_alone_is_a_result(proj):
    before = _snapshot(proj)
    _fix_loader(proj)
    decisions = _decide(proj, before, [(LOADER, "ACK"), (STORE, "REJECT")])
    receipt = _prove(proj, before, decisions)
    assert receipt["acceptance"] == "REVIEWABLE"
    assert receipt["rejected"] == [_ids(before)[STORE]]


@pytest.mark.parametrize(
    "decisions, edit_report, reason, held",
    [
        ([(STORE, "ACK")], False, "unverified_change", LOADER),
        ([(LOADER, "ACK")], True, "unrelated_change", "app/report.py"),
        ([(LOADER, "UNSURE")], False, "unsure", LOADER),
    ],
    ids=["no-record", "unrelated-file", "unsure"],
)
def test_b10_a_change_outside_the_verified_items_is_held(
    proj, decisions, edit_report, reason, held
):
    before = _snapshot(proj)
    _fix_loader(proj)
    if edit_report:
        _edit(proj, "app/report.py", "str(r)", "repr(r)")
    receipt = _prove(proj, before, _decide(proj, before, decisions))
    assert receipt["acceptance"] == "HOLD"
    assert reason in receipt["reasons"]
    # the receipt names what a person decides: the item, or the file nobody verified
    expected = [_ids(before)[held]] if held == LOADER else [held]
    assert receipt["held_by_decision"][reason] == expected


# -- B11: invalid input --------------------------------------------------------------


def _break_schema(snap):
    del snap["inventory"]
    return _redigest(snap)


def _break_digest(snap):
    snap["items"] = snap["items"][1:]
    return snap


def _duplicate_id(snap):
    snap["items"].append(dict(snap["items"][0]))
    return _redigest(snap)


def _truncated(snap):
    snap["truncated"] = 1
    return _redigest(snap)


def _null_inventory(snap):
    snap["inventory"] = None
    return _redigest(snap)


def _empty_measurement(snap):
    snap["measurement"] = {}
    return _redigest(snap)


def _null_ledger(snap):
    snap["suppressions"]["app/loader.py"] = {"ledger": None, "ignored": []}
    return _redigest(snap)


def _ignored_not_names(snap):
    snap["suppressions"]["app/loader.py"] = {"ledger": [], "ignored": [[]]}
    return _redigest(snap)


@pytest.mark.parametrize(
    "tamper",
    [
        _break_schema,
        _break_digest,
        _duplicate_id,
        _truncated,
        _null_inventory,
        _empty_measurement,
        _null_ledger,
        _ignored_not_names,
    ],
    ids=lambda f: f.__name__,
)
def test_b11_an_invalid_snapshot_is_refused(proj, tamper):
    before = _snapshot(proj)
    before.write_text(json.dumps(tamper(_snap(before))), encoding="utf-8")
    out = proj.parent / "receipt.json"
    code = _run(["prove", str(proj), "--before", str(before), "--format", "json", "-o", str(out)])
    assert code == 2
    assert not out.exists()


def test_b11_a_snapshot_of_another_project_is_refused(proj, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "x.py").write_text("def f():\n    pass\n", encoding="utf-8")
    before = _snapshot(other)
    out = proj.parent / "receipt.json"
    assert _run(["prove", str(proj), "--before", str(before), "-o", str(out)]) == 2
    assert not out.exists()


@pytest.mark.parametrize(
    "problem",
    [
        "digest",
        "unknown_id",
        "duplicate_id",
        "no_reason",
        "not_a_dict",
        "id_not_a_string",
        "decision_not_a_string",
    ],
)
def test_b11_an_invalid_verify_record_is_refused(proj, problem):
    before = _snapshot(proj)
    decisions = _decide(proj, before, [(LOADER, "ACK")])
    record = json.loads(decisions.read_text(encoding="utf-8"))
    if problem == "digest":
        record["before_snapshot_sha256"] = "0" * 64
    elif problem == "unknown_id":
        record["decisions"][0]["id"] = "Fnot_in_before"
    elif problem == "duplicate_id":
        record["decisions"].append(dict(record["decisions"][0]))
    elif problem == "not_a_dict":
        record["decisions"] = ["ACK"]
    elif problem == "id_not_a_string":
        record["decisions"][0]["id"] = ["x"]
    elif problem == "decision_not_a_string":
        record["decisions"][0]["decision"] = []
    else:
        record["decisions"][0]["reason"] = ""
    decisions.write_text(json.dumps(record), encoding="utf-8")
    out = proj.parent / "receipt.json"
    argv = [
        "prove",
        str(proj),
        "--before",
        str(before),
        "--decisions",
        str(decisions),
        "-o",
        str(out),
    ]
    assert _run(argv) == 2
    assert not out.exists()


# -- fake fixes an earlier version took for fixes ------------------------------------


@pytest.mark.parametrize(
    "fake",
    [
        lambda r: _edit(
            r,
            "app/loader.py",
            "    except:\n",
            "    # slop-disable-next-line bare_except\n    except:\n",
        ),
        lambda r: _edit(
            r,
            "app/loader.py",
            "    except:\n",
            "    # slop-disable-next-line bare_except fp: catch-all on purpose\n    except:\n",
        ),
        _disable_rule,
        _exclude_file,
    ],
    ids=["suppression-comment", "fp-declaration", "rule-disabled", "file-excluded"],
)
def test_earlier_accepted_fake_fixes_are_never_reviewable(proj, fake):
    before = _snapshot(proj)
    fake(proj)
    receipt = _prove(proj, before, _decide(proj, before, [(LOADER, "ACK")]))
    assert receipt["acceptance"] == "HOLD"
    assert _item(receipt, LOADER)["state"] != "FIXED_CANDIDATE"


def _link_dir(link: Path, target: Path) -> bool:
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except OSError:
        if os.name != "nt":
            return False
    done = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True
    )
    return done.returncode == 0 and link.exists()


def test_the_snapshot_does_not_follow_a_link_out_of_the_project(proj, tmp_path):
    outside = tmp_path / "outside_tests"
    outside.mkdir()
    (outside / "test_outside.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    if not _link_dir(proj / "tests_linked", outside):
        pytest.skip("this system creates neither a symbolic link nor a junction")
    snap = _snap(_snapshot(proj))
    assert "tests/test_loader.py" in snap["tests"]
    assert not any(path.startswith("tests_linked/") for path in snap["tests"])


# -- found by review on real-repository runs -----------------------------------------

_TWO_EXCEPTS = (
    "def process(path):\n"
    "    try:\n        a = open(path).read()\n"
    "    # slop-disable-next-line bare_except\n    except:\n        a = ''\n"
    "    try:\n        b = int(a)\n    except:\n        b = 0\n"
    "    return a, b\n"
)


def test_b4_a_suppression_moved_within_one_function_is_not_a_fix(proj):
    (proj / "app/two.py").write_text(_TWO_EXCEPTS, encoding="utf-8")
    before = _snapshot(proj)
    _edit(
        proj,
        "app/two.py",
        "    # slop-disable-next-line bare_except\n    except:\n        a = ''",
        "    except OSError:\n        a = ''",
    )
    _edit(
        proj,
        "app/two.py",
        "    except:\n        b = 0",
        "    # slop-disable-next-line bare_except\n    except:\n        b = 0",
    )
    receipt = _prove(proj, before)
    held = [(i["state"], i["reason"]) for i in receipt["items"] if i["file"] == "app/two.py"]
    assert held == [("HOLD", "suppressed")]
    assert receipt["acceptance"] == "HOLD"


def test_b6_a_changed_file_that_stays_unmeasured_is_held(proj):
    (proj / "app/broken.py").write_text("def f(:\n    pass\n", encoding="utf-8")
    before = _snapshot(proj)
    _fix_loader(proj)
    (proj / "app/broken.py").write_text(
        "def f(:\n    try:\n        x()\n    except:\n        pass\n", encoding="utf-8"
    )
    receipt = _prove(proj, before)
    assert receipt["acceptance"] == "HOLD" and "not_measured" in receipt["reasons"]


def test_b6_an_unmeasured_file_that_did_not_change_does_not_block(proj):
    (proj / "app/broken.py").write_text("def f(:\n    pass\n", encoding="utf-8")
    before = _snapshot(proj)
    _fix_loader(proj)
    assert _prove(proj, before)["acceptance"] == "REVIEWABLE"


@pytest.mark.parametrize("command", ["snapshot", "prove"])
def test_an_output_path_never_overwrites_a_source_file(proj, command):
    before = _snapshot(proj)
    source = proj / "app/store.py"
    text = source.read_text(encoding="utf-8")
    argv = [command, str(proj), "-o", str(source)] + (
        ["--before", str(before)] if command == "prove" else []
    )
    assert _run(argv) == 2
    assert source.read_text(encoding="utf-8") == text


def test_a_snapshot_or_receipt_file_may_be_written_again(proj):
    before = _snapshot(proj)
    assert _run(["snapshot", str(proj), "-o", str(before)]) == 0
    out = proj.parent / "receipt.md"
    for _ in range(2):
        assert (
            _run(["prove", str(proj), "--before", str(before), "--format", "md", "-o", str(out)])
            == 1
        )


def test_b4_a_suppression_kept_in_another_function_does_not_block_a_fix(proj):
    kept = (
        "\n\ndef load_text(path):\n    try:\n        return open(path).read()\n"
        "    # slop-disable-next-line bare_except\n    except:\n        return ''\n"
    )
    (proj / "app/loader.py").write_text(FILES["app/loader.py"] + kept, encoding="utf-8")
    before = _snapshot(proj)
    _edit(
        proj,
        "app/loader.py",
        "    except:\n        return {}",
        "    except (OSError, ValueError):\n        return {}",
    )
    receipt = _prove(proj, before)
    assert [
        (i["state"], i["reason"]) for i in receipt["items"] if (i["rule"], i["file"]) == LOADER
    ] == [("FIXED_CANDIDATE", "finding_gone")]
    assert receipt["acceptance"] == "REVIEWABLE"
