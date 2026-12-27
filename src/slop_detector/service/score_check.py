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

from hashlib import sha256
from math import exp, isfinite, log
from typing import Any, Dict, Iterable, List, Mapping, Tuple

from slop_detector.metrics.hallucination_deps import namespace_import_names

WEIGHTS = ("ldr", "inflation", "ddc", "purity")
_METRICS = ("ldr", "inflation", "ddc")
_POINTS = {"critical": 10.0, "high": 5.0, "medium": 2.0, "low": 1.0}
# The only findings that can be reported without adding to the penalty: about the
# environment; one of several import findings of a rule; and deep_nesting where
# nested_complexity counts the same nesting.
_ENVIRONMENT = frozenset({"provider_conflict", "runtime_unavailable_dependency"})
_ONCE_PER_PACKAGE = frozenset(
    {
        "phantom_import",
        "undeclared_dependency",
        "undeclared_optional_dependency",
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
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value)
    except OverflowError:  # an integer no float can hold
        return False


def weights_shape(weights: Any) -> bool:
    """Four weights, none negative, not all zero."""
    return (
        isinstance(weights, dict)
        and set(weights) == set(WEIGHTS)
        and all(_number(w) and w >= 0 for w in weights.values())
        and _number(sum(weights.values()))
        and sum(weights.values()) > 0
    )


def score_shape(score: Any) -> bool:
    return (
        isinstance(score, dict)
        and set(score) == {"value", *_METRICS, "skipped", "uncounted"}
        and all(_number(score[name]) for name in ("value", *_METRICS))
        and _texts(score["skipped"])
        and isinstance(score["uncounted"], dict)
        and all(
            given is None
            or (
                isinstance(given, dict)
                and set(given) == {"by", "about"}
                and isinstance(given["by"], str)
                and _texts(given["about"])
            )
            for given in score["uncounted"].values()
        )
    )


def _texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _may_not_count(
    item: Mapping[str, Any], score: Mapping[str, Any], by_id: Mapping[str, Any]
) -> bool:
    """Whether a finding can add no penalty: it is about the environment, or the finding
    named for it does count and is the same problem."""
    given = score["uncounted"][item["id"]]
    if given is None:
        return item["rule"] in _ENVIRONMENT
    other = by_id.get(given["by"])
    if other is None or other["id"] in score["uncounted"]:
        return False
    if item["rule"] == "deep_nesting":
        return other["rule"] == "nested_complexity" and other["line"] == item["line"]
    return (
        item["rule"] in _ONCE_PER_PACKAGE | _ENVIRONMENT
        and other["rule"] == item["rule"]
        and _POINTS[other["severity"]] >= _POINTS[item["severity"]]
        and _same_package(item, other, given["about"])
    )


def _same_package(item: Mapping[str, Any], other: Mapping[str, Any], about: List[str]) -> bool:
    """Whether two import findings are about one package. `about`: the import name of each
    and the package. The names are those of the records: a record's cause_key holds its
    own. Names that begin alike are one package, but below a namespace, where each can
    come from another; so are names whose findings both name the package."""
    if len(about) != 3 or any(
        _cause_of(record, name) != record["cause_key"] for record, name in zip((item, other), about)
    ):
        return False
    first, second, package = about
    top = first.split(".")[0]
    if top == second.split(".")[0] and (first == second or top not in namespace_import_names()):
        return True
    named = f"'{package}'"
    return named in item["evidence"].lower() and named in other["evidence"].lower()


def _cause_of(item: Mapping[str, Any], subject: str) -> str:
    """ai_report._cause_key, written a second time."""
    key = f"{item['kind']}|{item['rule']}|{item['file']}|{item['symbol']}|{subject}"
    return sha256(key.encode("utf-8")).hexdigest()[:16]


def _id_of(item: Mapping[str, Any]) -> str:
    """The id its own record gives (ai_report._item_id, written a second time)."""
    key = f"{item['semantic_key']}|{item['locator']}".encode("utf-8")
    prefix = "F" if item["kind"] == "FINDING" else "C"
    return prefix + sha256(key).hexdigest()[:12]


def _problem(
    entry: Mapping[str, Any], weights: Mapping[str, float], findings: List[Mapping[str, Any]]
) -> str:
    score = entry.get("score")
    if score is None:
        # only a file that could not be measured (it does not parse) has no score
        return "it has no score" if entry["measured"] or findings else ""
    unknown = [f["id"] for f in findings if f["severity"] not in _POINTS]
    if unknown:
        return f"{unknown[0]} has no severity a finding has"
    by_id = {f["id"]: f for f in findings}
    for item_id in score["uncounted"]:
        if item_id not in by_id or not _may_not_count(by_id[item_id], score, by_id):
            return f"{item_id} is listed as not counted, but it has to count"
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
    found: List[Tuple[str, str]] = []
    found += [(rel, "it is not in the inventory") for rel in sorted(set(findings) - set(inventory))]
    for rel, entry in sorted(inventory.items()):
        if entry.get("language") == "python":
            problem = _problem(entry, weights, findings.get(rel, []))
            if problem:
                found.append((rel, problem))
    return found + [
        (item["file"], f"{item['id']} is not the id of its record")
        for item in snapshot["items"]
        if item["id"] != _id_of(item)
    ]
