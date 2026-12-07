"""The comparator a configuration proposal must pass (G0-G5, NC-18).

One project with two phantom imports under one missing package (`foopkg.bar`,
`foopkg.baz`), one phantom member of an installed module (`json.nope_member`)
and one import whose platform is undecided (`winonly_pkg`). The good case adds
`foopkg` to `phantom_import_allowlist` with both foopkg findings reviewed as
FALSE_POSITIVE; every other control changes one thing from it. All decision
records here are synthetic fixtures; `decided_by: human` in them is a fixture
value, not a person's review.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from slop_detector.config import Config
from slop_detector.history import measurement_provenance
from slop_detector.service import proposal_compare as pc
from slop_detector.service.proposal_evidence import ProposalInputError, load_review_evidence
from slop_detector.service.prove import ProveInputError, load_snapshot, take_snapshot

SOURCE = (
    "import sys\nimport json\n\nimport foopkg.bar\nimport foopkg.baz\n"
    "from json import nope_member\n\n"
    'if sys.platform == "win32":\n    import winonly_pkg\n\n\n'
    "def run():\n    return foopkg.bar.x + foopkg.baz.y + json.dumps(nope_member)\n"
)
BAR, BAZ, MEMBER = ("phantom_import", 4), ("phantom_import", 5), ("phantom_member", 6)


def _make(base: Path, source: str) -> Path:
    root = base / "proj"
    (root / "app").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1"\ndependencies = []\n', encoding="utf-8"
    )
    (root / "app/__init__.py").write_text("", encoding="utf-8")
    (root / "app/other.py").write_text("def total(a, b):\n    return a + b\n", encoding="utf-8")
    (root / "app/use.py").write_text(source, encoding="utf-8")
    before = base / "before.json"
    before.write_text(json.dumps(take_snapshot(root)), encoding="utf-8")
    return root


@pytest.fixture
def proj(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    return _make(tmp_path, SOURCE)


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
    path = root.parent / "verify.json"
    path.write_text(
        json.dumps(
            {
                "schema": "ai-slop-verify-record/1",
                "before_snapshot_sha256": snap["self_digest"],
                "decisions": decisions,
            }
        ),
        encoding="utf-8",
    )
    return path


def _config(root: Path, text: str, name: str = "candidate.yaml") -> Path:
    path = root.parent / name
    path.write_text(text, encoding="utf-8")
    return path


FP = "FALSE_POSITIVE"
GOOD = [(BAR, "REJECT", FP, "human"), (BAZ, "REJECT", FP, "human")]
ALLOW_FOOPKG = "phantom_import_allowlist: [foopkg]\n"


def _compare(root: Path, decisions: List[tuple], candidate: str = ALLOW_FOOPKG, **kw: Any):
    return pc.compare_candidate(
        root, root.parent / "before.json", _decide(root, decisions), _config(root, candidate), **kw
    )


# -- the good case ---------------------------------------------------------------------


def test_reviewed_false_positives_under_one_added_name_are_reviewable(proj):
    verdict = _compare(proj, GOOD)
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]
    assert verdict["reasons"] == []
    assert set(verdict["gates"].values()) == {"PASS"}
    ids = _ids(proj)
    assert verdict["removed"] == sorted([ids[BAR], ids[BAZ]])
    assert set(verdict["evidence"]) == {ids[BAR], ids[BAZ]}
    assert verdict["added_names"] == ["foopkg"]
    scope = verdict["scope"]["foopkg"]
    assert scope["findings"] == sorted([ids[BAR], ids[BAZ]])
    assert scope["removed"] == scope["findings"] and scope["kept"] == []
    assert scope["rules"] == ["phantom_import"] and scope["undecided_lost"] == []
    assert verdict["disclosed"] == {"new": [], "changed": []}
    data = (proj.parent / "verify.json").read_bytes()
    assert verdict["inputs"]["decisions_sha256"] == hashlib.sha256(data).hexdigest()
    assert any("not authenticated" in line for line in verdict["limits"])
    assert verdict["undecided_lost"] == [] and verdict["unmeasured_files"] == []


def test_the_verdict_keeps_what_a_receipt_discloses(proj):
    verdict = _compare(proj, GOOD)
    removed = verdict["records"]["removed"]
    assert [r["id"] for r in removed] == verdict["removed"]
    assert all(r["rule"] == "phantom_import" and r["file"] == "app/use.py" for r in removed)
    assert all(r["severity"] for r in removed)
    assert verdict["records"]["new"] == [] and verdict["records"]["changed"] == []
    before = json.loads((proj.parent / "before.json").read_text(encoding="utf-8"))
    assert verdict["snapshots"]["current"] == before["self_digest"]
    assert verdict["snapshots"]["candidate"] != before["self_digest"]
    assert verdict["config_diff"] == {
        "phantom_import_allowlist": {"current": [], "candidate": ["foopkg"]}
    }
    digests = verdict["inputs"]["effective_config_sha256"]
    assert set(digests) == {"current", "candidate"} and digests["current"] != digests["candidate"]


def test_a_clone_with_the_same_bytes_is_compared_as_the_project(proj, tmp_path):
    clone = tmp_path / "clone"
    shutil.copytree(proj, clone)
    verdict = pc.compare_candidate(
        clone, proj.parent / "before.json", _decide(proj, GOOD), _config(proj, ALLOW_FOOPKG)
    )
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]
    assert verdict["inputs"]["project"] == str(clone.resolve())
    assert any("Another directory" in line for line in verdict["limits"])


# -- G3: what disappears must be reviewed ----------------------------------------------


def test_one_unreviewed_finding_under_the_name_holds(proj):
    verdict = _compare(proj, [(BAR, "REJECT", FP, "human")])
    assert verdict["acceptance"] == "HOLD"
    assert verdict["reasons"] == ["unreviewed_removed"]
    assert verdict["gates"]["G3"] == "HOLD"
    assert verdict["scope"]["foopkg"]["removed"] == sorted([_ids(proj)[BAR], _ids(proj)[BAZ]])


def test_no_decisions_holds(proj):
    assert _compare(proj, [])["reasons"] == ["unreviewed_removed"]


@pytest.mark.parametrize("classification", ["ACCEPTED_RISK", "NOT_ACTIONABLE", "DEFERRED", None])
def test_a_reject_not_classified_false_positive_holds(proj, classification):
    entries = [(BAR, "REJECT", FP, "human"), (BAZ, "REJECT", classification, "human")]
    assert _compare(proj, entries)["reasons"] == ["unreviewed_removed"]


def test_unsure_holds(proj):
    entries = [(BAR, "REJECT", FP, "human"), (BAZ, "UNSURE", FP, "human")]
    assert _compare(proj, entries)["reasons"] == ["unreviewed_removed"]


@pytest.mark.parametrize("author", ["agent_dev", "synthetic"])
def test_agent_or_synthetic_decisions_are_control_only(proj, author):
    verdict = _compare(proj, [(BAR, "REJECT", FP, "human"), (BAZ, "REJECT", FP, author)])
    assert verdict["acceptance"] == "CONTROL_ONLY"
    assert verdict["reasons"] == []
    assert list(verdict["control"]) == [_ids(proj)[BAZ]]


def test_a_name_with_nothing_under_it_has_no_effect(proj):
    verdict = _compare(proj, GOOD, candidate="phantom_import_allowlist: [unused_pkg]\n")
    assert verdict["reasons"] == ["no_effect"]


# -- G2: ACK findings stay --------------------------------------------------------------


def test_an_ack_member_finding_removed_with_its_package_holds(proj):
    verdict = _compare(
        proj, [(MEMBER, "ACK", None, None)], candidate="phantom_import_allowlist: [json]\n"
    )
    assert verdict["acceptance"] == "HOLD"
    assert "ack_removed" in verdict["reasons"]
    assert verdict["gates"]["G2"] == "HOLD"
    assert verdict["scope"]["json"]["rules"] == ["phantom_member"]


def test_an_ack_finding_that_stays_does_not_hold(proj):
    verdict = _compare(proj, GOOD + [(MEMBER, "ACK", None, None)])
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]


# -- G0: only names added to the allowlist ----------------------------------------------


def test_another_key_changed_with_the_allowlist_holds(proj):
    candidate = ALLOW_FOOPKG + "patterns:\n  god_function:\n    complexity_threshold: 99\n"
    verdict = _compare(proj, GOOD, candidate=candidate)
    assert verdict["reasons"] == ["config_key_not_allowed"]
    assert verdict["gates"]["G0"] == "HOLD"


def test_a_broad_ignore_glob_with_the_allowlist_holds(proj):
    verdict = _compare(proj, GOOD, candidate=ALLOW_FOOPKG + 'ignore: ["**/*.py"]\n')
    assert verdict["acceptance"] == "HOLD"
    assert "config_key_not_allowed" in verdict["reasons"]


def test_a_dotted_allowlist_entry_holds(proj):
    verdict = _compare(
        proj, GOOD, candidate=ALLOW_FOOPKG.replace("[foopkg]", "[foopkg, foopkg.bar]")
    )
    assert "allowlist_entry_not_top_level" in verdict["reasons"]


def test_a_second_added_name_holds(proj):
    verdict = _compare(proj, GOOD, candidate="phantom_import_allowlist: [foopkg, unused_pkg]\n")
    assert verdict["acceptance"] == "HOLD"
    assert verdict["reasons"] == ["more_than_one_added_name"]
    assert verdict["gates"]["G0"] == "HOLD"


def test_a_removed_allowlist_entry_holds(proj):
    current = _config(proj, "phantom_import_allowlist: [keep_pkg]\n", "current.yaml")
    verdict = _compare(proj, GOOD, current_config=current)
    assert "allowlist_entry_removed" in verdict["reasons"]


# -- G1: the reviewed project, the given configurations -----------------------------------


@pytest.mark.parametrize("edit", ["comment", "fp"])
def test_a_source_change_after_the_snapshot_holds(proj, edit):
    use = proj / "app/use.py"
    suffix = "# a note\n" if edit == "comment" else ""
    text = use.read_text(encoding="utf-8")
    if edit == "fp":
        text = text.replace(
            "import foopkg.baz\n", "import foopkg.baz  # slop: ignore[phantom_import]\n"
        )
    use.write_text(text + suffix, encoding="utf-8")
    verdict = _compare(proj, GOOD)
    assert verdict["acceptance"] == "HOLD"
    assert "changed_since_review" in verdict["reasons"]
    assert verdict["gates"]["G1"] == "HOLD"


def test_slop_config_is_refused(proj, monkeypatch):
    monkeypatch.setenv("SLOP_CONFIG", str(_config(proj, ALLOW_FOOPKG, "env.yaml")))
    with pytest.raises(ProposalInputError, match="SLOP_CONFIG"):
        _compare(proj, GOOD)


def test_a_record_for_another_snapshot_is_refused(proj):
    path = _decide(proj, GOOD)
    record = json.loads(path.read_text(encoding="utf-8"))
    record["before_snapshot_sha256"] = "0" * 64
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ProveInputError, match="another snapshot"):
        pc.compare_candidate(proj, proj.parent / "before.json", path, _config(proj, ALLOW_FOOPKG))


# -- NC-18: undecided import records -----------------------------------------------------


def test_an_undecided_import_record_lost_under_an_added_name_holds(proj):
    verdict = _compare(proj, GOOD, candidate="phantom_import_allowlist: [winonly_pkg]\n")
    assert verdict["reasons"] == ["no_effect", "undecided_import_lost"]
    assert verdict["gates"]["NC-18"] == "HOLD"
    lost = verdict["scope"]["winonly_pkg"]["undecided_lost"]
    assert [row[2] for row in lost] == ["winonly_pkg"]
    assert verdict["undecided_lost"] == lost


def test_a_candidate_that_adds_no_name_holds(proj):
    verdict = _compare(proj, GOOD, candidate="phantom_import_allowlist: []\n")
    assert verdict["acceptance"] == "HOLD"
    assert "no_added_name" in verdict["reasons"]
    assert verdict["gates"]["G0"] == "HOLD"


# -- the gates on tampered scans (one field each) ----------------------------------------


def _parts_for(root: Path, verify: Path, candidate: str = ALLOW_FOOPKG):
    """judge's arguments: [before, review, (snap, rows, subjects) current, ... candidate,
    configs, fingerprints]."""
    before = load_snapshot(root.parent / "before.json")
    review = load_review_evidence(verify, before)
    cand = _config(root, candidate)
    configs = [Config(None, read_environment=False), Config(str(cand), read_environment=False)]
    expected = tuple(measurement_provenance(c, root).measurement_fingerprint for c in configs)
    a, b = pc._scan(root, None), pc._scan(root, cand)
    return [before, review, a, b, (configs[0].config, configs[1].config), expected]


def _parts(root: Path, decisions: List[tuple], candidate: str = ALLOW_FOOPKG):
    return _parts_for(root, _decide(root, decisions), candidate)


def _judge(parts: List[Any], change: Optional[Any] = None) -> Dict[str, Any]:
    parts = copy.deepcopy(parts)
    if change is not None:
        change(parts)
    return pc.judge(*parts)


def _b(parts):
    return parts[3][0]


def _first_file(snap):
    return sorted(snap["inventory"])[0]


TAMPER = {
    "measurement_lost": lambda p: _b(p)["inventory"][_first_file(_b(p))].update(measured=False),
    "truncated": lambda p: _b(p).update(truncated=True),
    "exclusion_changed": lambda p: _b(p).update(excluded=["app/other.py"]),
    "channels_changed": lambda p: _b(p)["measurement"].update(channels={"x": "PARTIAL"}),
    "config_not_applied": lambda p: _b(p)["measurement"].update(fingerprint="0" * 64),
    "source_or_environment_differs": lambda p: _b(p)["environment"].update(target_python="9.9"),
    "removed_outside_added_names": lambda p: p[2][2].clear(),
    "no_effect": lambda p: _b(p).update(items=copy.deepcopy(p[2][0]["items"])),
    "file_state_changed": lambda p: _b(p)["inventory"]["app/other.py"].update(
        semantic="UNMEASURED"
    ),
    "tests_differ": lambda p: _b(p)["tests"].update({"tests/test_use.py": "0" * 64}),
    "suppressions_differ": lambda p: _b(p)["suppressions"].update(
        {"app/use.py": {"ledger": [], "ignored": ["run"]}}
    ),
}


@pytest.fixture
def parts(proj):
    return _parts(proj, GOOD + [(MEMBER, "ACK", None, None)])


def test_the_untampered_parts_are_reviewable(parts):
    verdict = _judge(parts)
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]


@pytest.mark.parametrize("reason", sorted(TAMPER))
def test_one_tampered_field_holds_for_its_reason(parts, reason):
    verdict = _judge(parts, TAMPER[reason])
    assert verdict["acceptance"] == "HOLD"
    assert verdict["reasons"] == [reason]
    assert verdict["gates"][pc.GATE_OF[reason]] == "HOLD"


def test_an_undecided_import_record_lost_under_no_added_name_holds(parts):
    assert parts[2][1], "the project has an undecided import record"

    def change(p):
        p[3] = (p[3][0], [], p[3][2])

    verdict = _judge(parts, change)
    assert verdict["reasons"] == ["undecided_import_lost"]
    assert verdict["scope"]["foopkg"]["undecided_lost"] == []
    assert verdict["undecided_lost"] == [tuple(r) for r in parts[2][1]]


def test_changed_bytes_between_the_two_scans_hold(parts):
    def change(p):
        _b(p)["inventory"]["app/use.py"]["sha256"] = "0" * 64

    assert _judge(parts, change)["reasons"] == ["source_or_environment_differs"]


def test_an_ack_finding_that_loses_severity_holds(parts, proj):
    member = _ids(proj)[MEMBER]

    def change(p):
        for r in _b(p)["items"]:
            if r["id"] == member:
                r["severity"] = "low"

    verdict = _judge(parts, change)
    assert verdict["reasons"] == ["ack_severity_lowered"]
    assert verdict["disclosed"]["changed"] == [member]
    (pair,) = verdict["records"]["changed"]
    assert pair["before"]["id"] == pair["after"]["id"] == member
    assert pair["before"]["severity"] != "low" and pair["after"]["severity"] == "low"


def test_a_new_finding_is_disclosed_not_held(parts):
    def change(p):
        extra = copy.deepcopy(_b(p)["items"][0])
        extra["id"] = "F" + "e" * 12
        _b(p)["items"].append(extra)

    verdict = _judge(parts, change)
    assert verdict["acceptance"] == "REVIEWABLE"
    assert verdict["disclosed"]["new"] == ["F" + "e" * 12]
    (new,) = verdict["records"]["new"]
    assert new["id"] == "F" + "e" * 12 and new["rule"] and new["severity"] and new["file"]


# -- G5: file-level measurement state (Inspector T3-001) ---------------------------------


def _both(change):
    """Apply `change(snapshot)` to the current and the candidate scan alike."""

    def apply(p):
        change(p[2][0])
        change(p[3][0])

    return apply


@pytest.mark.parametrize("digest", ["", "zz", "0" * 63])
def test_a_missing_or_malformed_source_digest_holds(parts, digest):
    verdict = _judge(parts, _both(lambda s: s["inventory"]["app/other.py"].update(sha256=digest)))
    assert verdict["reasons"] == ["source_digest_invalid"]
    assert verdict["gates"]["G1"] == "HOLD"


def test_a_finding_removed_from_a_file_unmeasured_in_both_scans_holds(parts):
    verdict = _judge(parts, _both(lambda s: s["inventory"]["app/use.py"].update(measured=False)))
    assert verdict["reasons"] == ["removed_from_unmeasured_file"]
    assert verdict["gates"]["G5"] == "HOLD"
    assert verdict["unmeasured_files"] == ["app/use.py"]


def test_a_semantic_failure_in_both_scans_counts_as_unmeasured(parts):
    verdict = _judge(
        parts, _both(lambda s: s["inventory"]["app/use.py"].update(semantic="UNMEASURED"))
    )
    assert verdict["reasons"] == ["removed_from_unmeasured_file"]


def test_a_file_unmeasured_in_both_scans_without_a_removal_is_listed(parts):
    verdict = _judge(parts, _both(lambda s: s["inventory"]["app/other.py"].update(measured=False)))
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]
    assert verdict["unmeasured_files"] == ["app/other.py"]


def test_a_skipped_channel_is_not_a_failure(parts):
    verdict = _judge(
        parts, _both(lambda s: s["inventory"]["app/use.py"].update(semantic="SKIPPED"))
    )
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]
    assert verdict["unmeasured_files"] == []


def test_a_measured_file_gained_holds_too(parts):
    def change(p):
        p[2][0]["inventory"]["app/other.py"]["measured"] = False

    assert _judge(parts, change)["reasons"] == ["file_state_changed"]


# -- NC-18: undecided records keep their count and fields (Inspector T3-003) -------------


def test_the_undecided_rows_keep_their_uncertainty_fields(parts):
    (row,) = parts[2][1]
    assert "verification_basis" in json.loads(row[5])


def test_a_duplicate_undecided_record_reduced_to_one_holds(parts):
    def change(p):
        p[2] = (p[2][0], list(p[2][1]) * 2, p[2][2])

    verdict = _judge(parts, change)
    assert verdict["reasons"] == ["undecided_import_lost"]
    assert verdict["undecided_lost"] == [tuple(r) for r in parts[2][1]]


def test_a_changed_uncertainty_field_counts_as_lost(parts):
    def change(p):
        rows = [tuple(r[:5]) + (json.dumps({"verification_basis": "other"}),) for r in p[3][1]]
        p[3] = (p[3][0], rows, p[3][2])

    assert _judge(parts, change)["reasons"] == ["undecided_import_lost"]


# -- NC-18: attribution by the finding's own subject (Inspector T3-002) ------------------

SAME_LINE = "import foopkg, otherpkg\n\n\ndef run():\n    return foopkg.x + otherpkg.y\n"


@pytest.fixture
def same_line(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = _make(tmp_path / "two", SAME_LINE)
    snap = json.loads((root.parent / "before.json").read_text(encoding="utf-8"))
    found = [r for r in snap["items"] if r["rule"] == "phantom_import"]
    assert len(found) == 2 and found[0]["line"] == found[1]["line"] == 1
    verify = root.parent / "verify.json"
    verify.write_text(
        json.dumps(
            {
                "schema": "ai-slop-verify-record/1",
                "before_snapshot_sha256": snap["self_digest"],
                "decisions": [
                    {
                        "id": r["id"],
                        "decision": "REJECT",
                        "reason": "fixture",
                        "classification": FP,
                        "decided_by": "human",
                    }
                    for r in found
                ],
            }
        ),
        encoding="utf-8",
    )
    return _parts_for(root, verify)


def test_two_imports_on_one_line_are_attributed_to_their_own_package(same_line):
    subjects = same_line[2][2]
    assert sorted(subjects.values()) == ["foopkg", "otherpkg"]
    verdict = _judge(same_line)
    assert verdict["acceptance"] == "REVIEWABLE", verdict["reasons"]
    (foo,) = [i for i, s in subjects.items() if s == "foopkg"]
    assert verdict["scope"]["foopkg"]["findings"] == [foo] == verdict["removed"]


def test_a_loss_on_the_same_line_outside_the_added_name_holds(same_line):
    subjects = same_line[2][2]
    (other,) = [i for i, s in subjects.items() if s == "otherpkg"]

    def change(p):
        p[3][0]["items"] = [r for r in p[3][0]["items"] if r["id"] != other]

    verdict = _judge(same_line, change)
    assert verdict["acceptance"] == "HOLD"
    assert verdict["reasons"] == ["removed_outside_added_names"]
    assert other not in verdict["scope"]["foopkg"]["findings"]


def test_a_finding_with_no_subject_is_not_attributed(same_line):
    def change(p):
        for item_id in p[2][2]:
            p[2][2][item_id] = None

    assert _judge(same_line, change)["reasons"] == ["removed_outside_added_names"]
