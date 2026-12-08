"""K2: the names a reviewed record proposes for `phantom_import_allowlist`.

A top-level name is proposed when a phantom_import or phantom_member finding
under it has a reviewed FALSE_POSITIVE decision. A name is not proposed when
another finding under it was judged a real problem (ACK, or REJECT not
classified FALSE_POSITIVE), or when it is not a top-level identifier. Each
proposed name is judged alone by the comparator (one added name per candidate).
Decision records here are synthetic fixtures; `decided_by: human` in them is a
fixture value, not a person's review.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from slop_detector.service import proposal_k2 as k2
from slop_detector.service.proposal_evidence import ProposalInputError
from slop_detector.service.prove import take_snapshot

# The project of tests/test_323_proposal_compare.py: two phantom imports under one
# missing package, one phantom member of an installed module, one undecided import.
SOURCE = (
    "import sys\nimport json\n\nimport foopkg.bar\nimport foopkg.baz\n"
    "from json import nope_member\n\n"
    'if sys.platform == "win32":\n    import winonly_pkg\n\n\n'
    "def run():\n    return foopkg.bar.x + foopkg.baz.y + json.dumps(nope_member)\n"
)
BAR, BAZ, MEMBER = ("phantom_import", 4), ("phantom_import", 5), ("phantom_member", 6)
FP = "FALSE_POSITIVE"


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
    snap = take_snapshot(root)
    (tmp_path / "before.json").write_text(json.dumps(snap), encoding="utf-8")
    return root


def _ids(root: Path) -> Dict[tuple, str]:
    snap = json.loads((root.parent / "before.json").read_text(encoding="utf-8"))
    return {(r["rule"], r["line"]): r["id"] for r in snap["items"]}


def _decide(root: Path, entries: List[tuple]) -> Path:
    """entries: (key, decision, classification, decided_by)."""
    snap = json.loads((root.parent / "before.json").read_text(encoding="utf-8"))
    ids = _ids(root)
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


def _propose(root: Path, decisions: List[tuple], **kw: Any) -> Dict[str, Any]:
    return k2.propose(root, root.parent / "before.json", _decide(root, decisions), **kw)


def _tree(root: Path) -> Dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# -- names from reviewed decisions (pure) -------------------------------------------------


def _review(
    evidence: Optional[List[str]] = None,
    control: Optional[List[str]] = None,
    decisions: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    fp = {"decision": "REJECT", "classification": FP}
    found = {i: dict(fp) for i in (evidence or []) + (control or [])}
    found.update(decisions or {})
    return {
        "decisions": found,
        "evidence": {i: {} for i in evidence or []},
        "control": {i: {} for i in control or []},
    }


ITEMS = {
    "a1": {"rule": "phantom_import"},
    "a2": {"rule": "phantom_import"},
    "m1": {"rule": "phantom_member"},
    "u1": {"rule": "undeclared_dependency"},
    "r1": {"rule": "phantom_import"},
    "n1": {"rule": "phantom_import"},
}
SUBJECTS = {
    "a1": "foopkg.bar",
    "a2": "foopkg.baz",
    "m1": "json",
    "u1": "yamlish",
    "r1": ".local",
    "n1": None,
}


def test_a_reviewed_phantom_import_proposes_its_top_level_name():
    names, abstain = k2.names(_review(evidence=["a1"]), ITEMS, SUBJECTS)
    assert names == {"foopkg": {"basis": "evidence", "ids": ["a1"]}}
    assert abstain == {}


def test_a_reviewed_phantom_member_proposes_its_module_name():
    names, _ = k2.names(_review(evidence=["m1"]), ITEMS, SUBJECTS)
    assert names == {"json": {"basis": "evidence", "ids": ["m1"]}}


def test_a_false_positive_on_another_rule_proposes_nothing():
    names, abstain = k2.names(_review(evidence=["u1"]), ITEMS, SUBJECTS)
    assert names == {} and abstain == {}


@pytest.mark.parametrize(
    "against",
    [
        {"decision": "ACK"},
        {"decision": "REJECT", "classification": "ACCEPTED_RISK"},
        {"decision": "REJECT"},
    ],
)
def test_a_finding_under_the_name_judged_real_abstains(against):
    review = _review(evidence=["a1"], decisions={"a2": against})
    names, abstain = k2.names(review, ITEMS, SUBJECTS)
    assert names == {} and abstain == {"foopkg": "conflicting_decision"}


def test_an_unsure_finding_under_the_name_is_left_to_the_gates():
    review = _review(evidence=["a1"], decisions={"a2": {"decision": "UNSURE"}})
    names, abstain = k2.names(review, ITEMS, SUBJECTS)
    assert list(names) == ["foopkg"] and abstain == {}


def test_a_name_that_is_not_top_level_abstains():
    names, abstain = k2.names(_review(evidence=["r1"]), ITEMS, SUBJECTS)
    assert names == {} and abstain == {"": "not_top_level"}


def test_a_finding_with_no_subject_proposes_nothing():
    names, abstain = k2.names(_review(evidence=["n1"]), ITEMS, SUBJECTS)
    assert names == {} and abstain == {}


def test_control_decisions_alone_give_a_control_basis():
    names, _ = k2.names(_review(control=["a1"]), ITEMS, SUBJECTS)
    assert names == {"foopkg": {"basis": "control", "ids": ["a1"]}}


def test_one_person_reviewed_decision_makes_the_basis_evidence():
    names, _ = k2.names(_review(evidence=["a2"], control=["a1"]), ITEMS, SUBJECTS)
    assert names == {"foopkg": {"basis": "evidence", "ids": ["a1", "a2"]}}


def test_two_names_are_proposed_apart():
    names, _ = k2.names(_review(evidence=["a1", "m1"]), ITEMS, SUBJECTS)
    assert sorted(names) == ["foopkg", "json"]


# -- the proposal on a project -------------------------------------------------------------

GOOD = [(BAR, "REJECT", FP, "human"), (BAZ, "REJECT", FP, "human")]


def test_reviewed_false_positives_give_one_reviewable_proposal(proj):
    result = _propose(proj, GOOD)
    assert result["status"] == "PROPOSED" and result["abstain"] == {}
    (proposal,) = result["proposals"]
    assert proposal["name"] == "foopkg" and proposal["basis"] == "evidence"
    verdict = proposal["verdict"]
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]
    assert verdict["added_names"] == ["foopkg"]
    assert verdict["config_diff"] == {
        "phantom_import_allowlist": {"current": [], "candidate": ["foopkg"]}
    }
    assert verdict["scope"]["foopkg"]["kept"] == []


def test_a_name_with_an_unreviewed_finding_is_proposed_and_held(proj):
    result = _propose(proj, [(BAR, "REJECT", FP, "human")])
    (proposal,) = result["proposals"]
    assert proposal["verdict"]["acceptance"] == "HOLD"
    assert "unreviewed_removed" in proposal["verdict"]["reasons"]


def test_no_reviewed_false_positive_abstains(proj):
    result = _propose(proj, [(BAR, "ACK", None, None)])
    assert result["status"] == "ABSTAIN" and result["proposals"] == []
    assert result["reasons"] == ["no_reviewed_false_positive"]


def test_conflicting_decisions_abstain(proj):
    result = _propose(proj, [(BAR, "REJECT", FP, "human"), (BAZ, "ACK", None, None)])
    assert result["status"] == "ABSTAIN" and result["proposals"] == []
    assert result["abstain"] == {"foopkg": "conflicting_decision"}
    assert result["reasons"] == ["conflicting_or_invalid"]


@pytest.mark.parametrize("author", ["agent_dev", "synthetic"])
def test_control_decisions_give_a_control_only_proposal(proj, author):
    result = _propose(proj, [(BAR, "REJECT", FP, author), (BAZ, "REJECT", FP, author)])
    (proposal,) = result["proposals"]
    assert proposal["basis"] == "control"
    assert proposal["verdict"]["acceptance"] == "CONTROL_ONLY"


def test_two_names_are_judged_one_at_a_time(proj):
    result = _propose(proj, GOOD + [(MEMBER, "REJECT", FP, "human")])
    assert [p["name"] for p in result["proposals"]] == ["foopkg", "json"]
    for proposal in result["proposals"]:
        assert proposal["verdict"]["added_names"] == [proposal["name"]]
        assert "more_than_one_added_name" not in proposal["verdict"]["reasons"]


def test_the_candidate_keeps_every_other_key_of_the_current_config(proj):
    current = proj.parent / "current.yaml"
    current.write_text("ignore:\n  - 'build/**'\nphantom_import_allowlist: [zzz]\n", "utf-8")
    result = _propose(proj, GOOD, current_config=current)
    (proposal,) = result["proposals"]
    verdict = proposal["verdict"]
    assert verdict["gates"]["G0"] == "PASS", verdict["reasons"]
    assert verdict["config_diff"] == {
        "phantom_import_allowlist": {"current": ["zzz"], "candidate": ["zzz", "foopkg"]}
    }


def test_proposing_writes_nothing_in_the_project(proj):
    before = _tree(proj)
    _propose(proj, GOOD)
    assert _tree(proj) == before


def test_slop_config_is_refused(proj, monkeypatch):
    monkeypatch.setenv("SLOP_CONFIG", str(proj.parent / "x.yaml"))
    with pytest.raises(ProposalInputError):
        _propose(proj, GOOD)


def test_the_result_names_its_inputs(proj):
    result = _propose(proj, GOOD)
    snap = json.loads((proj.parent / "before.json").read_text(encoding="utf-8"))
    assert result["inputs"]["before_snapshot_sha256"] == snap["self_digest"]
    data = (proj.parent / "verify.json").read_bytes()
    assert result["inputs"]["decisions_sha256"] == hashlib.sha256(data).hexdigest()
    assert _ids(proj)[BAR] in result["proposals"][0]["ids"]
