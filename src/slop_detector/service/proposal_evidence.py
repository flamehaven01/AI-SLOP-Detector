"""Which decisions of a verify record a configuration proposal may count as reviewed.

The record is bound by the rules `prove` uses (a checked snapshot, known item ids,
one decision per item, ACK / REJECT / UNSURE with a reason); `prove` itself does
not read the keys below. On top of it, a decision is reviewed evidence only when
it is REJECT, its `classification` is FALSE_POSITIVE, its reason is text and its
`decided_by` is `human`. `decided_by` is what the record says about its author,
not proof of it. Decisions marked `agent_dev` or `synthetic` are kept apart as
controls. Anything else is not evidence, with the reason why.

The file is read once: the digest names the bytes that were judged. Stricter than
`prove`: a repeated key or text that is not valid UTF-8 refuses the record.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from slop_detector.service.prove import ProveInputError, _check_shape, bind_decisions

CLASSIFICATIONS = frozenset({"FALSE_POSITIVE", "ACCEPTED_RISK", "NOT_ACTIONABLE", "DEFERRED"})
AUTHORS = frozenset({"human", "agent_dev", "synthetic"})


class ProposalInputError(ProveInputError):
    """An input a configuration proposal refuses."""


def load_review_evidence(path: Path, before: Dict[str, Any]) -> Dict[str, Any]:
    """{sha256, decisions, evidence, control, not_evidence} of the verify record at
    `path` for the snapshot `before` (checked here); ProveInputError when refused.
    `decisions` are the bound decisions as written, ACK and UNSURE included."""
    _check_shape(before)
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise ProposalInputError(f"verify record not readable: {exc}") from exc
    try:
        record = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProposalInputError(f"verify record not readable: {exc}") from exc
    _check_text(record)
    decisions = bind_decisions(record, before)
    result: Dict[str, Any] = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "decisions": decisions,
        "evidence": {},
        "control": {},
        "not_evidence": {},
    }
    for item_id, entry in decisions.items():
        why = _not_evidence(entry)
        if why is not None:
            result["not_evidence"][item_id] = why
            continue
        bucket = "evidence" if entry["decided_by"] == "human" else "control"
        result[bucket][item_id] = {
            "classification": entry["classification"],
            "decided_by": entry["decided_by"],
            "decided_by_verified": False,
            "reason_sha256": hashlib.sha256(entry["reason"].encode("utf-8")).hexdigest(),
        }
    return result


def _unique_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ProposalInputError("the verify record repeats a key in one object")
    return dict(pairs)


def _check_text(value: Any) -> None:
    """Every string encodes as UTF-8 (a lone surrogate escape does not)."""
    if isinstance(value, dict):
        for key, item in value.items():
            _check_text(key)
            _check_text(item)
    elif isinstance(value, list):
        for item in value:
            _check_text(item)
    elif isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ProposalInputError("the verify record holds text that is not UTF-8") from exc


def _not_evidence(entry: Dict[str, Any]) -> Optional[str]:
    if entry["decision"] != "REJECT":
        return "not_reject"
    if not isinstance(entry["reason"], str):
        return "reason_not_text"
    classification = entry.get("classification")
    if classification is None:
        return "no_classification"
    if not isinstance(classification, str) or classification not in CLASSIFICATIONS:
        return "unknown_classification"
    if classification != "FALSE_POSITIVE":
        return "not_false_positive"
    author = entry.get("decided_by")
    if author is None:
        return "no_decided_by"
    if not isinstance(author, str) or author not in AUTHORS:
        return "unknown_decided_by"
    return None
