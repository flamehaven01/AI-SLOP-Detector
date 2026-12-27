"""Compare a candidate configuration with the current one on the same bytes.

A proposal is REVIEWABLE only when every gate passes:

- G0  the effective configurations differ only by ONE top-level name added to
      `phantom_import_allowlist`;
- G1  the project is the reviewed one (a fresh scan with the current
      configuration has the reviewed snapshot's digest), each scan used the
      configuration it was given, and both scans read the same bytes (every
      source digest a SHA-256), the same test files and the same suppressions,
      in the same environment;
- G2  no ACK finding disappears or loses severity;
- G3  every finding that disappears has a reviewed FALSE_POSITIVE decision;
- G4  new and changed findings are listed with their records (not a hold by
      themselves);
- G5  nothing is truncated or excluded differently, no file is measured
      differently (language, measured, semantic state), and nothing disappears
      from a file that is not fully measured;
- NC-18  everything that disappears is attributed (by the finding's own
      subject, the module the scan named) to the added name, and no undecided
      import record is lost (records compared as a multiset, every field kept).

A file not fully measured means: `measured` is false (it does not parse, a rule
raised, or a channel failed) or its semantic state is UNMEASURED. A channel the
scan did not run (SKIPPED, or no state) is not a failure. Such a file in both
scans is listed (`unmeasured_files`); it holds only when a finding disappears
from it.

Removals covered by `agent_dev` / `synthetic` decisions make it CONTROL_ONLY: the
mechanism ran, but nothing a person reviewed backs it. Nothing is written.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from slop_detector.service.proposal_evidence import ProposalInputError, load_review_evidence
from slop_detector.service.prove import load_snapshot, scan_snapshot

ALLOWLIST = "phantom_import_allowlist"
IMPORT_RULES = frozenset(
    {
        "phantom_import",
        "runtime_unavailable_dependency",
        "undeclared_optional_dependency",
        "undeclared_dependency",
        "declared_outside_primary_metadata",
        "phantom_member",
        "provider_conflict",
    }
)
GATE_OF = {
    "config_key_not_allowed": "G0",
    "allowlist_entry_removed": "G0",
    "allowlist_entry_not_top_level": "G0",
    "no_added_name": "G0",
    "more_than_one_added_name": "G0",
    "changed_since_review": "G1",
    "config_not_applied": "G1",
    "source_or_environment_differs": "G1",
    "source_digest_invalid": "G1",
    "tests_differ": "G1",
    "suppressions_differ": "G1",
    "ack_removed": "G2",
    "ack_severity_lowered": "G2",
    "unreviewed_removed": "G3",
    "no_effect": "G3",
    "truncated": "G5",
    "exclusion_changed": "G5",
    "measurement_lost": "G5",
    "file_state_changed": "G5",
    "removed_from_unmeasured_file": "G5",
    "channels_changed": "G5",
    "removed_outside_added_names": "NC-18",
    "undecided_import_lost": "NC-18",
}
LIMITS = [
    "A snapshot does not prove who owns the project or who wrote a decision.",
    "Another directory with the same relative paths and bytes is compared as this project.",
    "decided_by is what the record says; it is not authenticated.",
    "This compares two configurations on the same bytes; it does not measure detection accuracy.",
    "A file not fully measured in both scans is listed; what it would show is not known.",
]
_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_ROW_FIELDS = ("line", "requested_module", "requested_name", "reason")

Scan = Tuple[Dict[str, Any], List[tuple], Dict[str, Optional[str]]]


def compare_candidate(
    target: Path,
    before_path: Path,
    decisions_path: Path,
    candidate_config: Path,
    current_config: Optional[Path] = None,
) -> Dict[str, Any]:
    """Scan `target` with the current and the candidate configuration (read-only) and
    judge the candidate against the reviewed snapshot and its verify record."""
    return judge_candidate(
        prepare(target, before_path, decisions_path, current_config), candidate_config
    )


def prepare(
    target: Path,
    before_path: Path,
    decisions_path: Path,
    current_config: Optional[Path] = None,
) -> Dict[str, Any]:
    """The checked inputs and one read-only scan with the current configuration, for
    judging any number of candidates (`judge_candidate`)."""
    from slop_detector.config import Config, ConfigError
    from slop_detector.history import measurement_provenance
    from slop_detector.service.policy import resolve_config_path

    if os.environ.get("SLOP_CONFIG"):
        raise ProposalInputError("SLOP_CONFIG is set: it would replace both configurations")
    root = Path(target).resolve()
    before = load_snapshot(before_path)
    review = load_review_evidence(decisions_path, before)
    found = resolve_config_path(root, True, None)
    current = current_config or (Path(found) if found else None)
    try:
        config = Config(str(current) if current else None, read_environment=False)
    except ConfigError as exc:
        raise ProposalInputError(f"configuration not usable: {exc}") from exc
    return {
        "root": root,
        "before": before,
        "review": review,
        "current": current,
        "config": config.config,
        "expected": measurement_provenance(config, root).measurement_fingerprint,
        "scan": _scan(root, current),
    }


def judge_candidate(prepared: Dict[str, Any], candidate_config: Path) -> Dict[str, Any]:
    """Scan with `candidate_config` and judge it against the prepared current scan."""
    from slop_detector.config import Config, ConfigError
    from slop_detector.history import measurement_provenance

    root, current = prepared["root"], prepared["current"]
    try:
        candidate = Config(str(candidate_config), read_environment=False)
    except ConfigError as exc:
        raise ProposalInputError(f"configuration not usable: {exc}") from exc
    expected = (
        prepared["expected"],
        measurement_provenance(candidate, root).measurement_fingerprint,
    )
    configs = (prepared["config"], candidate.config)
    verdict = judge(
        prepared["before"],
        prepared["review"],
        prepared["scan"],
        _scan(root, candidate_config),
        configs,
        expected,
    )
    verdict["inputs"] = {
        "project": str(root),
        "before_snapshot_sha256": prepared["before"]["self_digest"],
        "decisions_sha256": prepared["review"]["sha256"],
        "current_config": str(current) if current else None,
        "candidate_config": str(candidate_config),
        "effective_config_sha256": {
            "current": _config_digest(configs[0]),
            "candidate": _config_digest(configs[1]),
        },
        "fingerprints": {"current": expected[0], "candidate": expected[1]},
    }
    return verdict


def judge(
    before: Dict[str, Any],
    review: Dict[str, Any],
    current: Scan,
    candidate: Scan,
    configs: Tuple[Dict[str, Any], Dict[str, Any]],
    expected: Tuple[str, ...],
) -> Dict[str, Any]:
    """The gates on two scans already taken: (snapshot, undecided import rows, subject
    of each import finding by id) each. Attribution uses the current scan's subjects."""
    (a, rows_a, subjects), (b, rows_b, _) = current, candidate
    reasons: Set[str] = set()
    added = _config_gate(configs, reasons)
    _same_project(before, a, b, expected, reasons)
    items_a = {r["id"]: r for r in a["items"]}
    items_b = {r["id"]: r for r in b["items"]}
    removed = sorted(set(items_a) - set(items_b))
    unmeasured = _measured_alike(a, b, reasons)
    if any(items_a[i]["file"] in unmeasured for i in removed):
        reasons.add("removed_from_unmeasured_file")
    for item_id, entry in review["decisions"].items():
        if entry["decision"] != "ACK" or item_id not in items_a:
            continue
        if item_id not in items_b:
            reasons.add("ack_removed")
        elif _RANK.get(items_b[item_id]["severity"], 0) < _RANK.get(
            items_a[item_id]["severity"], 0
        ):
            reasons.add("ack_severity_lowered")
    reviewed = set(review["evidence"]) | set(review["control"])
    if not removed:
        reasons.add("no_effect")
    if set(removed) - reviewed:
        reasons.add("unreviewed_removed")
    lost = sorted((Counter(map(tuple, rows_a)) - Counter(map(tuple, rows_b))).elements(), key=repr)
    scope = _scope(added, items_a, removed, subjects, lost)
    in_scope = {i for s in scope.values() for i in s["removed"]}
    if set(removed) - in_scope:
        reasons.add("removed_outside_added_names")
    if lost:
        reasons.add("undecided_import_lost")
    control = sorted(set(removed) & set(review["control"]))
    if reasons:
        acceptance = "HOLD"
    else:
        acceptance = "CONTROL_ONLY" if control else "REVIEWABLE"
    new = sorted(set(items_b) - set(items_a))
    changed = sorted(i for i in items_a if i in items_b and items_a[i] != items_b[i])
    return {
        "acceptance": acceptance,
        "reasons": sorted(reasons),
        "gates": {
            g: ("HOLD" if any(GATE_OF[r] == g for r in reasons) else "PASS")
            for g in ("G0", "G1", "G2", "G3", "G5", "NC-18")
        },
        "added_names": added,
        "config_diff": {
            k: {"current": configs[0].get(k), "candidate": configs[1].get(k)}
            for k in sorted(set(configs[0]) | set(configs[1]), key=str)
            if configs[0].get(k) != configs[1].get(k)
        },
        "snapshots": {"current": a["self_digest"], "candidate": b["self_digest"]},
        "scope": scope,
        "removed": removed,
        "evidence": {i: review["evidence"][i] for i in removed if i in review["evidence"]},
        "control": {i: review["control"][i] for i in control},
        "disclosed": {"new": new, "changed": changed},
        "records": {
            "removed": [items_a[i] for i in removed],
            "new": [items_b[i] for i in new],
            "changed": [{"before": items_a[i], "after": items_b[i]} for i in changed],
        },
        "undecided_lost": lost,
        "unmeasured_files": sorted(unmeasured),
        "limits": list(LIMITS),
    }


def _config_gate(configs: Tuple[Dict[str, Any], Dict[str, Any]], reasons: Set[str]) -> List[str]:
    """G0: the name the candidate adds to the allowlist (all keys compared)."""
    old, new = configs
    for key in set(old) | set(new):
        if key != ALLOWLIST and old.get(key) != new.get(key):
            reasons.add("config_key_not_allowed")
    before = list(old.get(ALLOWLIST) or [])
    after = list(new.get(ALLOWLIST) or [])
    if set(before) - set(after):
        reasons.add("allowlist_entry_removed")
    added = sorted(set(after) - set(before))
    if any(not (isinstance(n, str) and n.isidentifier()) for n in added):
        reasons.add("allowlist_entry_not_top_level")
    if not added:
        reasons.add("no_added_name")
    if len(added) > 1:
        reasons.add("more_than_one_added_name")
    return added


def _same_project(
    before: Dict[str, Any],
    a: Dict[str, Any],
    b: Dict[str, Any],
    expected: Tuple[str, ...],
    reasons: Set[str],
) -> None:
    """G1."""
    if a["self_digest"] != before["self_digest"]:
        reasons.add("changed_since_review")
    if (a["measurement"]["fingerprint"], b["measurement"]["fingerprint"]) != tuple(expected):
        reasons.add("config_not_applied")
    bytes_a = {k: v["sha256"] for k, v in a["inventory"].items()}
    bytes_b = {k: v["sha256"] for k, v in b["inventory"].items()}
    if not all(
        isinstance(d, str) and _SHA256.fullmatch(d)
        for d in list(bytes_a.values()) + list(bytes_b.values())
    ):
        reasons.add("source_digest_invalid")
    same_run = (
        all(a["measurement"][k] == b["measurement"][k] for k in ("version", "engine"))
        and a["environment"] == b["environment"]
    )
    if bytes_a != bytes_b or not same_run:
        reasons.add("source_or_environment_differs")
    if a["tests"] != b["tests"]:
        reasons.add("tests_differ")
    if a["suppressions"] != b["suppressions"]:
        reasons.add("suppressions_differ")


def _file_state(entry: Dict[str, Any]) -> Tuple[Any, Any, Any]:
    return entry.get("language"), entry.get("measured"), entry.get("semantic")


def _unmeasured(entry: Dict[str, Any]) -> bool:
    return not entry.get("measured") or entry.get("semantic") == "UNMEASURED"


def _measured_alike(a: Dict[str, Any], b: Dict[str, Any], reasons: Set[str]) -> Set[str]:
    """G5; returns the files not fully measured in either scan."""
    if a["truncated"] or b["truncated"]:
        reasons.add("truncated")
    if a["excluded"] != b["excluded"]:
        reasons.add("exclusion_changed")
    for rel, entry in a["inventory"].items():
        other = b["inventory"].get(rel, {})
        if entry["measured"] and not other.get("measured"):
            reasons.add("measurement_lost")
        elif _file_state(entry) != _file_state(other):
            reasons.add("file_state_changed")
    if a["measurement"]["channels"] != b["measurement"]["channels"]:
        reasons.add("channels_changed")
    return {
        rel for snap in (a, b) for rel, entry in snap["inventory"].items() if _unmeasured(entry)
    }


def _scope(
    added: List[str],
    items_a: Dict[str, Dict[str, Any]],
    removed: List[str],
    subjects: Dict[str, Optional[str]],
    lost: List[tuple],
) -> Dict[str, Dict[str, Any]]:
    """Per added name: the findings attributed to it (subject's top-level name), which
    of them go, and the undecided import records under it that the candidate loses.
    A finding with no subject is attributed to no name."""
    gone = set(removed)
    scope = {}
    for name in added:
        under = sorted(
            i for i, s in subjects.items() if isinstance(s, str) and s.split(".")[0] == name
        )
        scope[name] = {
            "findings": under,
            "rules": sorted({items_a[i]["rule"] for i in under if i in items_a}),
            "removed": [i for i in under if i in gone],
            "kept": [i for i in under if i not in gone],
            "undecided_lost": [r for r in lost if str(r[2]).split(".")[0] == name],
        }
    return scope


def _scan(root: Path, config_path: Optional[Path]) -> Scan:
    """A read-only snapshot with exactly `config_path` (None: defaults), the undecided
    import records as rows (file, line, module, name, reason, the other fields as
    canonical JSON) and the subject of each import finding by id. Taken as `snapshot` takes
    one: G1 compares its digest with that of the reviewed snapshot."""
    from slop_detector.ai_report import item_id, report_root
    from slop_detector.report_view import build_report_view, short_path

    snap, result = scan_snapshot(root, config_path, config_resolved=True)
    rows = sorted(
        (
            (short_path(f.file_path, str(root)),)
            + tuple(r.get(k) for k in _ROW_FIELDS)
            + (
                json.dumps(
                    {k: v for k, v in r.items() if k not in _ROW_FIELDS},
                    sort_keys=True,
                    default=str,
                ),
            )
            for f in result.file_results
            for r in getattr(f, "unverified_imports", None) or []
        ),
        key=repr,
    )
    view = build_report_view(result)
    label = report_root(view)
    subjects = {item_id(i, label): i.subject for i in view.findings if i.rule in IMPORT_RULES}
    return snap, rows, subjects


def _config_digest(config: Dict[str, Any]) -> str:
    text = json.dumps(config, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
