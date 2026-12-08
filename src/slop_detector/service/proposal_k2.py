"""K2: the names a reviewed record proposes for `phantom_import_allowlist`.

A top-level name (the first dotted part of a finding's subject in the current
scan) is proposed when a phantom_import or phantom_member finding under it has
a reviewed FALSE_POSITIVE decision: `evidence` when a decision is marked
`human`, `control` when they are all `agent_dev` / `synthetic`. A name is not
proposed (ABSTAIN, with the reason) when another import finding under it was
judged a real problem (ACK, or a REJECT not classified FALSE_POSITIVE), or when
it is not a top-level identifier. UNSURE and undecided findings are left to
the comparator's gates.

Each proposed name is judged alone: its candidate is the current configuration
file with that one name appended to the allowlist, written to a temporary
directory outside the project, scanned read-only and judged against the one
current scan (`proposal_compare`). Nothing in the project is written.
"""

from __future__ import annotations

import copy
import difflib
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from slop_detector.service.proposal_compare import (
    ALLOWLIST,
    IMPORT_RULES,
    LIMITS,
    _config_digest,
    judge_candidate,
    prepare,
)

SCHEMA = "ai-slop-config-proposal/1"
BASIS_RULES = frozenset({"phantom_import", "phantom_member"})
PROPOSAL_LIMITS = LIMITS + [
    "Nothing is written: apply the diff to your configuration yourself.",
    "The diff is between normalized YAML; comments and layout of your file are not shown.",
]


def names(
    review: Dict[str, Any],
    items: Dict[str, Dict[str, Any]],
    subjects: Dict[str, Optional[str]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """({name: {basis, ids}}, {name: abstain reason}) from the review's decisions,
    the current scan's items by id and the subject of each import finding."""
    under: Dict[str, List[str]] = {}
    for item_id, subject in subjects.items():
        if item_id in items and isinstance(subject, str):
            under.setdefault(subject.split(".")[0], []).append(item_id)
    reviewed = set(review["evidence"]) | set(review["control"])
    proposed: Dict[str, Dict[str, Any]] = {}
    abstain: Dict[str, str] = {}
    for name, ids in sorted(under.items()):
        basis = sorted(i for i in ids if i in reviewed and items[i]["rule"] in BASIS_RULES)
        if not basis:
            continue
        if not name.isidentifier():
            abstain[name] = "not_top_level"
        elif any(_judged_real(review["decisions"].get(i)) for i in ids):
            abstain[name] = "conflicting_decision"
        else:
            person = any(i in review["evidence"] for i in basis)
            proposed[name] = {"basis": "evidence" if person else "control", "ids": basis}
    return proposed, abstain


def propose(
    target: Path,
    before_path: Path,
    decisions_path: Path,
    current_config: Optional[Path] = None,
) -> Dict[str, Any]:
    """The receipt `ai-slop-config-proposal/1`: {schema, status PROPOSED | ABSTAIN,
    reasons, abstain, inputs, proposals, limits}; each proposal is {name, basis, ids,
    candidate_yaml, yaml_diff, verdict}."""
    prepared = prepare(target, before_path, decisions_path, current_config)
    snap, _, subjects = prepared["scan"]
    items = {r["id"]: r for r in snap["items"] if r["rule"] in IMPORT_RULES}
    proposed, abstain = names(prepared["review"], items, subjects)
    result: Dict[str, Any] = {
        "schema": SCHEMA,
        "status": "PROPOSED" if proposed else "ABSTAIN",
        "reasons": [] if proposed else _abstain_reasons(abstain),
        "abstain": abstain,
        "proposals": [],
        "inputs": {
            "project": str(prepared["root"]),
            "before_snapshot_sha256": prepared["before"]["self_digest"],
            "decisions_sha256": prepared["review"]["sha256"],
            "current_config": str(prepared["current"]) if prepared["current"] else None,
            "current_config_sha256": _config_digest(prepared["config"]),
        },
    }
    raw = _raw(prepared["current"])
    with tempfile.TemporaryDirectory(prefix="slop-proposal-") as tmp:
        for name, found in proposed.items():
            text = _candidate_yaml(raw, name)
            path = Path(tmp) / "candidate.yaml"
            path.write_text(text, encoding="utf-8")
            verdict = judge_candidate(prepared, path)
            verdict["inputs"]["candidate_config"] = None
            result["proposals"].append(
                dict(
                    found,
                    name=name,
                    candidate_yaml=text,
                    yaml_diff=_diff(raw, text),
                    verdict=verdict,
                )
            )
    result["limits"] = list(PROPOSAL_LIMITS)
    return result


def _judged_real(entry: Optional[Dict[str, Any]]) -> bool:
    if entry is None:
        return False
    if entry["decision"] == "ACK":
        return True
    return entry["decision"] == "REJECT" and entry.get("classification") != "FALSE_POSITIVE"


def _abstain_reasons(abstain: Dict[str, str]) -> List[str]:
    return ["conflicting_or_invalid"] if abstain else ["no_reviewed_false_positive"]


def _raw(current: Optional[Path]) -> Dict[str, Any]:
    """The current configuration file as written ({} for the defaults); `prepare`
    has already validated it."""
    from slop_detector.config import _load_yaml

    if current is None:
        return {}
    return _load_yaml(Path(current)) or {}


def _diff(raw: Dict[str, Any], candidate: str) -> str:
    current = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True) if raw else ""
    lines = difflib.unified_diff(
        current.splitlines(keepends=True),
        candidate.splitlines(keepends=True),
        "current (normalized)",
        "candidate (normalized)",
    )
    return "".join(lines)


def _candidate_yaml(raw: Dict[str, Any], name: str) -> str:
    candidate = copy.deepcopy(raw)
    candidate[ALLOWLIST] = list(candidate.get(ALLOWLIST) or []) + [name]
    return yaml.safe_dump(candidate, sort_keys=False, allow_unicode=True)
