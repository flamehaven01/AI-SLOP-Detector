"""Whether the numbers of a snapshot hold together.

`prove` compares a new scan with a snapshot. A snapshot whose findings, metric values,
weights and score contradict each other was changed after the scan or written by a
defect, and nothing is judged from it.

The formula is written here a second time on purpose. A check that calls the code it
checks passes with the same defect on both sides; tests/test_325_backward_check.py binds
the two copies. Nothing here imports the scorer.

It covers Python files (the other languages score with their own formulas). It says that
the numbers agree, not that the scan found everything, and a snapshot in which every
number was changed consistently passes: that is what service/origin_check.py is for.
"""

from __future__ import annotations

from math import exp, isfinite, log
from typing import Any, Dict, Iterable, List, Mapping, Tuple

WEIGHTS = ("ldr", "inflation", "ddc", "purity")
_METRICS = ("ldr", "inflation", "ddc")
_POINTS = {"critical": 10.0, "high": 5.0, "medium": 2.0, "low": 1.0}
# The only rules whose findings can be reported without adding to the penalty.
_MAY_NOT_COUNT = frozenset(
    {
        "deep_nesting",
        "provider_conflict",
        "phantom_import",
        "undeclared_dependency",
        "undeclared_optional_dependency",
        "runtime_unavailable_dependency",
        "declared_outside_primary_metadata",
    }
)
_TOLERANCE = 1e-6


def recomputed_score(
    score: Mapping[str, Any], weights: Mapping[str, float], findings: Iterable[Mapping[str, Any]]
) -> float:
    """The deficit score of one file from its metric values and its findings
    (`id`, `severity`); those listed in `uncounted` add no penalty but still count
    for purity."""
    found = list(findings)
    skipped, uncounted = set(score["skipped"]), set(score["uncounted"])
    quality = {name: 1.0 for name in _METRICS}
    if "ldr" not in skipped:
        quality["ldr"] = score["ldr"]
    if "inflation" not in skipped:
        quality["inflation"] = 1.0 - min(score["inflation"], 2.0) / 2.0
    if "ddc" not in skipped:
        quality["ddc"] = score["ddc"]
    quality["purity"] = exp(-0.5 * sum(1 for f in found if f["severity"] == "critical"))
    total = sum(weights[name] for name in WEIGHTS)
    mean = sum(weights[name] * log(max(quality[name], 0.0001)) for name in WEIGHTS) / total
    penalty = sum(_POINTS[f["severity"]] for f in found if f["id"] not in uncounted)
    return min(100.0 * (1.0 - exp(mean)) + min(penalty, 50.0), 100.0)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def weights_shape(weights: Any) -> bool:
    """Four weights, none negative, not all zero."""
    return (
        isinstance(weights, dict)
        and set(weights) == set(WEIGHTS)
        and all(_number(w) and w >= 0 for w in weights.values())
        and sum(weights.values()) > 0
    )


def score_shape(score: Any) -> bool:
    return (
        isinstance(score, dict)
        and set(score) == {"value", *_METRICS, "skipped", "uncounted"}
        and all(_number(score[name]) for name in ("value", *_METRICS))
        and all(
            isinstance(score[name], list) and all(isinstance(v, str) for v in score[name])
            for name in ("skipped", "uncounted")
        )
    )


def _problem(
    entry: Mapping[str, Any], weights: Mapping[str, float], findings: List[Mapping[str, Any]]
) -> str:
    score = entry.get("score")
    if score is None:
        # only a file that could not be measured (it does not parse) has no score
        return "it has no score" if entry["measured"] or findings else ""
    rules = {f["id"]: f["rule"] for f in findings}
    for item_id in score["uncounted"]:
        if rules.get(item_id) not in _MAY_NOT_COUNT:
            return f"{item_id} is listed as not counted, which its rule does not allow"
    computed = recomputed_score(score, weights, findings)
    if abs(computed - score["value"]) > _TOLERANCE:
        return f"its score is {score['value']:.2f}, its findings and values give {computed:.2f}"
    return ""


def contradictions(snapshot: Mapping[str, Any]) -> List[Tuple[str, str]]:
    """(file, what does not add up) for each Python file of a well-formed snapshot."""
    findings: Dict[str, List[Mapping[str, Any]]] = {}
    for item in snapshot["items"]:
        if item["kind"] == "FINDING":
            findings.setdefault(item["file"], []).append(item)
    inventory = snapshot["inventory"]
    weights = snapshot["measurement"]["weights"]
    found = [(rel, "it is not in the inventory") for rel in sorted(set(findings) - set(inventory))]
    for rel, entry in sorted(inventory.items()):
        if entry.get("language") == "python":
            problem = _problem(entry, weights, findings.get(rel, []))
            if problem:
                found.append((rel, problem))
    return found
