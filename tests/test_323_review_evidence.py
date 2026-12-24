"""Review evidence for configuration proposals.

A configuration proposal may count a finding's disappearance as reviewed only
when a verify record bound to the snapshot says REJECT, classifies the finding
FALSE_POSITIVE and gives a text reason. Everything else is not evidence.
`decided_by` is what the record says about its author, never proof of it:
`human` is reviewed evidence, `agent_dev` and `synthetic` are controls only.

All records in this file are synthetic fixtures. The verify record loader of
`prove` is reused unchanged, and `prove` does not read the new keys.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from slop_detector.service.proposal_evidence import ProposalInputError, load_review_evidence
from slop_detector.service.prove import (
    SNAPSHOT_SCHEMA,
    ProveInputError,
    _digest,
    load_decisions,
    prove,
    take_snapshot,
)

ITEMS = ["F" + "a" * 12, "F" + "b" * 12, "F" + "c" * 12]
BEFORE: Dict[str, Any] = {
    "schema": SNAPSHOT_SCHEMA,
    "truncated": False,
    "items": [{"id": i} for i in ITEMS],
    "inventory": {},
    "excluded": [],
    "measurement": {
        "fingerprint": "f" * 64,
        "weights": {"ldr": 0.4, "inflation": 0.3, "ddc": 0.2, "purity": 0.1},
    },
    "environment": {},
    "tests": {},
    "suppressions": {},
}
BEFORE["self_digest"] = _digest(BEFORE)


def _record(entries: List[Dict[str, Any]], digest: str = BEFORE["self_digest"]) -> Dict:
    return {
        "schema": "ai-slop-verify-record/1",
        "before_snapshot_sha256": digest,
        "decisions": entries,
    }


def _entry(item: str = ITEMS[0], **fields: Any) -> Dict[str, Any]:
    entry = {
        "id": item,
        "decision": "REJECT",
        "reason": "the package is installed in production",
        "classification": "FALSE_POSITIVE",
        "decided_by": "human",
    }
    entry.update(fields)
    return {k: v for k, v in entry.items() if v is not _DROP}


_DROP = object()


def _load(tmp_path: Path, entries: List[Dict[str, Any]], **kw: Any) -> Dict[str, Any]:
    path = tmp_path / "verify.json"
    path.write_text(json.dumps(_record(entries, **kw)), encoding="utf-8")
    return load_review_evidence(path, BEFORE)


# -- reviewed evidence -----------------------------------------------------------


def test_reject_false_positive_with_a_text_reason_is_reviewed_evidence(tmp_path):
    result = _load(tmp_path, [_entry()])
    assert set(result["evidence"]) == {ITEMS[0]}
    assert result["control"] == {} and result["not_evidence"] == {}
    record = result["evidence"][ITEMS[0]]
    assert record["classification"] == "FALSE_POSITIVE"
    assert record["decided_by"] == "human"
    assert record["decided_by_verified"] is False
    reason = "the package is installed in production"
    assert record["reason_sha256"] == hashlib.sha256(reason.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("classification", ["ACCEPTED_RISK", "NOT_ACTIONABLE", "DEFERRED"])
def test_other_classifications_are_not_evidence(tmp_path, classification):
    result = _load(tmp_path, [_entry(classification=classification)])
    assert result["evidence"] == {} and result["control"] == {}
    assert result["not_evidence"] == {ITEMS[0]: "not_false_positive"}


def test_a_reject_without_a_classification_is_not_evidence(tmp_path):
    result = _load(tmp_path, [_entry(classification=_DROP)])
    assert result["not_evidence"] == {ITEMS[0]: "no_classification"}
    result = _load(tmp_path, [_entry(classification=None)])
    assert result["not_evidence"] == {ITEMS[0]: "no_classification"}


@pytest.mark.parametrize("decision", ["ACK", "UNSURE"])
def test_ack_or_unsure_is_not_evidence_whatever_it_is_classified(tmp_path, decision):
    result = _load(tmp_path, [_entry(decision=decision)])
    assert result["evidence"] == {} and result["control"] == {}
    assert result["not_evidence"] == {ITEMS[0]: "not_reject"}


@pytest.mark.parametrize(
    "classification", ["false_positive", "FALSE_POSITIVE ", "FP", 1, ["FALSE_POSITIVE"]]
)
def test_an_unknown_classification_is_not_evidence(tmp_path, classification):
    result = _load(tmp_path, [_entry(classification=classification)])
    assert result["not_evidence"] == {ITEMS[0]: "unknown_classification"}


@pytest.mark.parametrize("reason", [123, ["checked"], {"why": "checked"}, True])
def test_a_reason_that_is_not_text_is_not_evidence(tmp_path, reason):
    path = tmp_path / "verify.json"
    path.write_text(json.dumps(_record([_entry(reason=reason)])), encoding="utf-8")
    assert ITEMS[0] in load_decisions(path, BEFORE)  # prove accepts it, as before
    result = load_review_evidence(path, BEFORE)
    assert result["not_evidence"] == {ITEMS[0]: "reason_not_text"}


# -- decided_by is attribution, not authentication -----------------------------------


@pytest.mark.parametrize("author", ["agent_dev", "synthetic"])
def test_agent_and_synthetic_decisions_are_controls_only(tmp_path, author):
    result = _load(tmp_path, [_entry(decided_by=author)])
    assert result["evidence"] == {} and result["not_evidence"] == {}
    assert result["control"][ITEMS[0]]["decided_by"] == author
    assert result["control"][ITEMS[0]]["decided_by_verified"] is False


def test_a_decision_without_decided_by_is_not_evidence(tmp_path):
    result = _load(tmp_path, [_entry(decided_by=_DROP)])
    assert result["not_evidence"] == {ITEMS[0]: "no_decided_by"}


@pytest.mark.parametrize("author", ["Human", "admin", "user", 1, ""])
def test_an_unknown_decided_by_is_not_evidence(tmp_path, author):
    result = _load(tmp_path, [_entry(decided_by=author)])
    assert result["not_evidence"] == {ITEMS[0]: "unknown_decided_by"}


def test_each_item_is_judged_on_its_own(tmp_path):
    result = _load(
        tmp_path,
        [
            _entry(ITEMS[0]),
            _entry(ITEMS[1], classification="ACCEPTED_RISK"),
            _entry(ITEMS[2], decided_by="agent_dev"),
        ],
    )
    assert set(result["evidence"]) == {ITEMS[0]}
    assert result["not_evidence"] == {ITEMS[1]: "not_false_positive"}
    assert set(result["control"]) == {ITEMS[2]}


# -- refused records (the loader of prove, reused) ------------------------------------


def test_a_record_for_another_snapshot_is_refused(tmp_path):
    with pytest.raises(ProveInputError, match="another snapshot"):
        _load(tmp_path, [_entry()], digest="e" * 64)


def test_an_unknown_item_is_refused(tmp_path):
    with pytest.raises(ProveInputError, match="not an item of the snapshot"):
        _load(tmp_path, [_entry("F" + "f" * 12)])


def test_two_decisions_for_one_item_are_refused(tmp_path):
    with pytest.raises(ProveInputError, match="two decisions"):
        _load(tmp_path, [_entry(), _entry(classification="ACCEPTED_RISK")])


@pytest.mark.parametrize("reason", ["", "   ", None])
def test_an_empty_reason_is_refused(tmp_path, reason):
    with pytest.raises(ProveInputError, match="a reason"):
        _load(tmp_path, [_entry(reason=reason)])


def test_not_a_verify_record_is_refused(tmp_path):
    path = tmp_path / "verify.json"
    path.write_text(json.dumps({"schema": "something-else", "decisions": []}), encoding="utf-8")
    with pytest.raises(ProveInputError):
        load_review_evidence(path, BEFORE)


# -- prove does not read the new keys --------------------------------------------------

PROJECT = {
    "pyproject.toml": '[project]\nname = "demo"\nversion = "0.1"\ndependencies = []\n',
    "app/__init__.py": "",
    "app/loader.py": (
        "import json\n\n\ndef load(path):\n    try:\n"
        '        with open(path, encoding="utf-8") as handle:\n'
        "            return json.load(handle)\n    except:\n        return {}\n"
    ),
    "app/store.py": (
        'def save(record, retries=3):\n    """Save the record, retrying on failure."""\n    pass\n'
    ),
}


def test_prove_gives_the_same_receipt_with_or_without_the_new_keys(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    root = tmp_path / "proj"
    for rel, text in PROJECT.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    snap = take_snapshot(root)
    before = tmp_path / "before.json"
    before.write_text(json.dumps(snap), encoding="utf-8")
    ids = {r["rule"]: r["id"] for r in snap["items"]}
    assert {"bare_except", "pass_placeholder"} <= set(ids)
    loader = root / "app/loader.py"
    loader.write_text(
        loader.read_text(encoding="utf-8").replace("except:", "except OSError:"), encoding="utf-8"
    )

    legacy = [
        {"id": ids["bare_except"], "decision": "ACK", "reason": "checked"},
        {"id": ids["pass_placeholder"], "decision": "REJECT", "reason": "checked"},
    ]
    extended = [
        dict(legacy[0], classification="FALSE_POSITIVE", decided_by="human"),
        dict(legacy[1], classification="FALSE_POSITIVE", decided_by="synthetic"),
    ]
    receipts = []
    for name, entries in (("legacy", legacy), ("extended", extended)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(_record(entries, digest=snap["self_digest"])), encoding="utf-8")
        receipts.append(prove(root, before, path))
    assert receipts[0] == receipts[1]
    states = {i["rule"]: i["state"] for i in receipts[0]["items"]}
    assert states["bare_except"] == "FIXED_CANDIDATE"
    assert states["pass_placeholder"] == "PERSISTS"


# -- the proposal input boundary (stricter than prove) ---------------------------------


def test_the_digest_names_the_bytes_that_were_judged(tmp_path):
    path = tmp_path / "verify.json"
    data = json.dumps(_record([_entry()]), indent=2).encode("utf-8")
    path.write_bytes(data)
    assert load_review_evidence(path, BEFORE)["sha256"] == hashlib.sha256(data).hexdigest()


def test_the_bound_decisions_are_kept_as_written(tmp_path):
    entries = [
        _entry(ITEMS[0]),
        _entry(ITEMS[1], decision="ACK"),
        _entry(ITEMS[2], decision="UNSURE"),
    ]
    result = _load(tmp_path, entries)
    assert {k: v["decision"] for k, v in result["decisions"].items()} == {
        ITEMS[0]: "REJECT",
        ITEMS[1]: "ACK",
        ITEMS[2]: "UNSURE",
    }


def test_a_repeated_key_is_refused(tmp_path):
    text = json.dumps(_record([_entry()])).replace(
        '"classification": "FALSE_POSITIVE"',
        '"classification": "ACCEPTED_RISK", "classification": "FALSE_POSITIVE"',
    )
    path = tmp_path / "verify.json"
    path.write_text(text, encoding="utf-8")
    assert ITEMS[0] in load_decisions(path, BEFORE)  # prove reads the last value, as before
    with pytest.raises(ProposalInputError, match="repeats a key"):
        load_review_evidence(path, BEFORE)


def test_bytes_that_are_not_utf8_are_refused(tmp_path):
    path = tmp_path / "verify.json"
    data = json.dumps(_record([_entry(reason="r\u00e9")]), ensure_ascii=False).encode("latin-1")
    path.write_bytes(data)
    with pytest.raises(ProposalInputError, match="not readable"):
        load_review_evidence(path, BEFORE)


def test_a_lone_surrogate_is_refused(tmp_path):
    path = tmp_path / "verify.json"
    text = json.dumps(_record([_entry(reason="REASON")])).replace(
        "REASON", "bad " + chr(92) + "ud800"
    )
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ProposalInputError, match="not UTF-8"):
        load_review_evidence(path, BEFORE)


def test_a_snapshot_that_fails_its_digest_is_refused(tmp_path):
    path = tmp_path / "verify.json"
    path.write_text(json.dumps(_record([_entry()])), encoding="utf-8")
    forged = dict(BEFORE, items=BEFORE["items"] + [{"id": "F" + "f" * 12}])
    with pytest.raises(ProveInputError, match="self_digest"):
        load_review_evidence(path, forged)
