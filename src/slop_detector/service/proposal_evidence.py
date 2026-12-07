"""Which decisions of a verify record a configuration proposal may count as reviewed.

The record is read by the loader `prove` uses (bound to the snapshot, known item
ids, one decision per item, ACK / REJECT / UNSURE with a reason); `prove` itself
does not read the keys below. On top of it, a decision is reviewed evidence only
when it is REJECT, its `classification` is FALSE_POSITIVE, its reason is text
and its `decided_by` is `human`. `decided_by` is what the record says about its
author, not proof of it. Decisions marked `agent_dev` or `synthetic` are kept
apart as controls. Anything else is not evidence, with the reason why.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, Optional

from slop_detector.service.prove import load_decisions

CLASSIFICATIONS = frozenset({"FALSE_POSITIVE", "ACCEPTED_RISK", "NOT_ACTIONABLE", "DEFERRED"})
AUTHORS = frozenset({"human", "agent_dev", "synthetic"})


def load_review_evidence(path: Path, before: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{evidence, control, not_evidence} of the verify record at `path` for the
    snapshot `before`; ProveInputError when the record is refused."""
    return review_evidence(load_decisions(path, before))


def review_evidence(decisions: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Split loaded decisions: reviewed evidence (`human`), controls (`agent_dev`,
    `synthetic`) and the rest by item id with the reason it is not evidence."""
    result: Dict[str, Dict[str, Any]] = {"evidence": {}, "control": {}, "not_evidence": {}}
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
