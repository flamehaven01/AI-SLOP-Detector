"""`slop-detector config propose`: the receipt of a reviewed configuration proposal.

Exit codes: 0 every proposal REVIEWABLE, or ABSTAIN; 1 a proposal HOLD or
CONTROL_ONLY; 2 an input it refuses (nothing written). The command writes
nothing in the project, its configuration, history or cache. Decision records
here are synthetic fixtures; `decided_by: human` in them is a fixture value.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List

import pytest
import yaml

from slop_detector.cli import main
from slop_detector.service.prove import take_snapshot

SOURCE = (
    "import json\n\nimport foopkg.bar\nimport foopkg.baz\n\n\n"
    "def run():\n    return foopkg.bar.x + foopkg.baz.y + json.dumps(1)\n"
)
BAR, BAZ = ("phantom_import", 3), ("phantom_import", 4)
FP = "FALSE_POSITIVE"
GOOD = [(BAR, "REJECT", FP, "human"), (BAZ, "REJECT", FP, "human")]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    (root / "app").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1"\ndependencies = []\n', encoding="utf-8"
    )
    (root / "app/__init__.py").write_text("", encoding="utf-8")
    (root / "app/use.py").write_text(SOURCE, encoding="utf-8")
    (tmp_path / "before.json").write_text(json.dumps(take_snapshot(root)), encoding="utf-8")
    return root


def _decide(root: Path, entries: List[tuple]) -> Path:
    snap = json.loads((root.parent / "before.json").read_text(encoding="utf-8"))
    ids = {(r["rule"], r["line"]): r["id"] for r in snap["items"]}
    decisions = []
    for key, decision, classification, author in entries:
        entry = {"id": ids[key], "decision": decision, "reason": "fixture"}
        if classification:
            entry["classification"] = classification
        if author:
            entry["decided_by"] = author
        decisions.append(entry)
    record = {
        "schema": "ai-slop-verify-record/1",
        "before_snapshot_sha256": snap["self_digest"],
        "decisions": decisions,
    }
    path = root.parent / "verify.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _run(root: Path, entries: List[tuple], *extra: str):
    verify = _decide(root, entries)
    out = root.parent / "receipt.json"
    args = ["config", "propose", str(root), "--before", str(root.parent / "before.json")]
    code = main(args + ["--decisions", str(verify), "-o", str(out)] + list(extra))
    data = out.read_text(encoding="utf-8") if out.exists() else None
    return code, data


def _tree(base: Path) -> Dict[str, str]:
    return {
        str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


def test_a_reviewable_proposal_exits_0_with_its_receipt(proj):
    code, data = _run(proj, GOOD)
    assert code == 0
    receipt = json.loads(data)
    assert receipt["schema"] == "ai-slop-config-proposal/1"
    assert receipt["status"] == "PROPOSED"
    (proposal,) = receipt["proposals"]
    assert proposal["name"] == "foopkg"
    assert proposal["verdict"]["acceptance"] == "REVIEWABLE"
    assert yaml.safe_load(proposal["candidate_yaml"]) == {"phantom_import_allowlist": ["foopkg"]}
    assert "+phantom_import_allowlist:" in proposal["yaml_diff"]
    assert (
        receipt["inputs"]["decisions_sha256"]
        == hashlib.sha256((proj.parent / "verify.json").read_bytes()).hexdigest()
    )
    assert len(receipt["inputs"]["current_config_sha256"]) == 64
    assert any("not authenticated" in line for line in receipt["limits"])
    assert any("nothing is written" in line.lower() for line in receipt["limits"])


def test_the_receipt_states_the_evidence_of_each_removal(proj):
    _, data = _run(proj, GOOD)
    verdict = json.loads(data)["proposals"][0]["verdict"]
    for entry in verdict["evidence"].values():
        assert entry["classification"] == FP
        assert entry["decided_by_verified"] is False
        assert len(entry["reason_sha256"]) == 64
    scope = verdict["scope"]["foopkg"]
    assert scope["removed"] == scope["findings"] and scope["rules"] == ["phantom_import"]


def test_abstain_exits_0(proj):
    code, data = _run(proj, [(BAR, "ACK", None, None)])
    assert code == 0
    receipt = json.loads(data)
    assert receipt["status"] == "ABSTAIN" and receipt["proposals"] == []
    assert receipt["reasons"] == ["no_reviewed_false_positive"]


def test_a_held_proposal_exits_1(proj):
    code, data = _run(proj, [(BAR, "REJECT", FP, "human")])
    assert code == 1
    assert json.loads(data)["proposals"][0]["verdict"]["acceptance"] == "HOLD"


def test_a_control_only_proposal_exits_1(proj):
    code, data = _run(proj, [(BAR, "REJECT", FP, "agent_dev"), (BAZ, "REJECT", FP, "agent_dev")])
    assert code == 1
    assert json.loads(data)["proposals"][0]["verdict"]["acceptance"] == "CONTROL_ONLY"


def test_markdown_names_the_status_the_gates_and_the_diff(proj):
    code, data = _run(proj, GOOD, "--format", "md")
    assert code == 0
    assert data.startswith("# Config proposal: PROPOSED")
    assert "## foopkg: REVIEWABLE" in data
    assert "G0 PASS" in data and "```diff" in data
    assert "not authenticated" in data


def test_slop_config_is_refused_and_nothing_is_written(proj, monkeypatch):
    other = proj.parent / "other.yaml"
    other.write_text("phantom_import_allowlist: [x]\n", encoding="utf-8")
    monkeypatch.setenv("SLOP_CONFIG", str(other))
    code, data = _run(proj, GOOD)
    assert code == 2 and data is None


def test_a_missing_snapshot_is_refused(proj):
    verify = _decide(proj, GOOD)
    args = ["config", "propose", str(proj), "--before", str(proj.parent / "nope.json")]
    assert main(args + ["--decisions", str(verify)]) == 2


def test_an_output_that_is_not_a_receipt_is_not_overwritten(proj):
    target = proj / "app/use.py"
    before = target.read_bytes()
    verify = _decide(proj, GOOD)
    args = ["config", "propose", str(proj), "--before", str(proj.parent / "before.json")]
    assert main(args + ["--decisions", str(verify), "-o", str(target)]) == 2
    assert target.read_bytes() == before


def test_a_previous_receipt_may_be_overwritten(proj):
    _run(proj, GOOD)
    code, data = _run(proj, GOOD, "--format", "md")
    assert code == 0 and data.startswith("# Config proposal:")


def test_nothing_is_written_in_the_project_or_home(proj):
    project, home = _tree(proj), _tree(proj.parent / "home")
    _run(proj, GOOD)
    assert _tree(proj) == project
    assert _tree(proj.parent / "home") == home


def test_a_directory_named_config_is_still_scanned(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/mod.py").write_text("def f(a):\n    return a\n", encoding="utf-8")
    out = tmp_path / "scan.json"
    code = main(["config", "--json", "--no-history", "-o", str(out)])
    assert code in (0, 1)
    assert json.loads(out.read_text(encoding="utf-8"))


def test_a_json_file_that_is_not_a_receipt_is_not_overwritten(proj):
    target = proj / "package.json"
    target.write_text('{"name": "demo"}\n', encoding="utf-8")
    verify = _decide(proj, GOOD)
    args = ["config", "propose", str(proj), "--before", str(proj.parent / "before.json")]
    assert main(args + ["--decisions", str(verify), "-o", str(target)]) == 2
    assert target.read_text(encoding="utf-8") == '{"name": "demo"}\n'


def test_a_target_that_is_not_a_directory_is_refused(proj, capsys):
    verify = _decide(proj, GOOD)
    args = ["config", "propose", str(proj / "app/use.py")]
    args += ["--before", str(proj.parent / "before.json"), "--decisions", str(verify)]
    assert main(args) == 2
    assert "not a project directory" in capsys.readouterr().err
