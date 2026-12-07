"""Compare a candidate configuration with the current one on the same bytes.

A proposal is REVIEWABLE only when every gate passes:

- G0  the effective configurations differ only by top-level names added to
      `phantom_import_allowlist`;
- G1  the project is the reviewed one (a fresh scan with the current
      configuration has the reviewed snapshot's digest), each scan used the
      configuration it was given, and both scans read the same bytes in the same
      environment;
- G2  no ACK finding disappears or loses severity;
- G3  every finding that disappears has a reviewed FALSE_POSITIVE decision;
- G4  new and changed findings are listed (not a hold by themselves);
- G5  nothing is truncated, excluded, unmeasured or measured differently;
- NC-18  everything that disappears lies under an added name, and no undecided
      import record under it is lost.

Removals covered by `agent_dev` / `synthetic` decisions make it CONTROL_ONLY: the
mechanism ran, but nothing a person reviewed backs it. Nothing is written.
"""

from __future__ import annotations

import ast
import os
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
    "changed_since_review": "G1",
    "config_not_applied": "G1",
    "source_or_environment_differs": "G1",
    "ack_removed": "G2",
    "ack_severity_lowered": "G2",
    "unreviewed_removed": "G3",
    "no_effect": "G3",
    "truncated": "G5",
    "exclusion_changed": "G5",
    "measurement_lost": "G5",
    "channels_changed": "G5",
    "removed_outside_added_names": "NC-18",
    "undecided_import_lost": "NC-18",
}
LIMITS = [
    "A snapshot does not prove who owns the project or who wrote a decision.",
    "Another directory with the same relative paths and bytes is compared as this project.",
    "decided_by is what the record says; it is not authenticated.",
    "This compares two configurations on the same bytes; it does not measure detection accuracy.",
]
_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}


def compare_candidate(
    target: Path,
    before_path: Path,
    decisions_path: Path,
    candidate_config: Path,
    current_config: Optional[Path] = None,
) -> Dict[str, Any]:
    """Scan `target` with the current and the candidate configuration (read-only) and
    judge the candidate against the reviewed snapshot and its verify record."""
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
        configs = [
            Config(str(p) if p else None, read_environment=False)
            for p in (current, candidate_config)
        ]
    except ConfigError as exc:
        raise ProposalInputError(f"configuration not usable: {exc}") from exc
    expected = tuple(measurement_provenance(c, root).measurement_fingerprint for c in configs)
    scans = [_scan(root, p) for p in (current, candidate_config)]
    tops = {
        r["id"]: _import_tops(root, r) for r in scans[0][0]["items"] if r["rule"] in IMPORT_RULES
    }
    verdict = judge(
        before, review, scans[0], scans[1], (configs[0].config, configs[1].config), expected, tops
    )
    verdict["inputs"] = {
        "project": str(root),
        "before_snapshot_sha256": before["self_digest"],
        "decisions_sha256": review["sha256"],
        "current_config": str(current) if current else None,
        "candidate_config": str(candidate_config),
        "fingerprints": {"current": expected[0], "candidate": expected[1]},
    }
    return verdict


def judge(
    before: Dict[str, Any],
    review: Dict[str, Any],
    current: Tuple[Dict[str, Any], List[list]],
    candidate: Tuple[Dict[str, Any], List[list]],
    configs: Tuple[Dict[str, Any], Dict[str, Any]],
    expected: Tuple[str, ...],
    tops: Dict[str, Set[str]],
) -> Dict[str, Any]:
    """The gates on two scans already taken: (snapshot, undecided import rows) each."""
    (a, rows_a), (b, rows_b) = current, candidate
    reasons: Set[str] = set()
    added = _config_gate(configs, reasons)
    _same_project(before, a, b, expected, reasons)
    _measured_alike(a, b, reasons)
    items_a = {r["id"]: r for r in a["items"]}
    items_b = {r["id"]: r for r in b["items"]}
    removed = sorted(set(items_a) - set(items_b))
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
    scope = _scope(added, items_a, removed, tops, rows_a, rows_b)
    in_scope = {i for s in scope.values() for i in s["removed"]}
    if set(removed) - in_scope:
        reasons.add("removed_outside_added_names")
    if any(s["undecided_lost"] for s in scope.values()):
        reasons.add("undecided_import_lost")
    control = sorted(set(removed) & set(review["control"]))
    if reasons:
        acceptance = "HOLD"
    else:
        acceptance = "CONTROL_ONLY" if control else "REVIEWABLE"
    return {
        "acceptance": acceptance,
        "reasons": sorted(reasons),
        "gates": {
            g: ("HOLD" if any(GATE_OF[r] == g for r in reasons) else "PASS")
            for g in ("G0", "G1", "G2", "G3", "G5", "NC-18")
        },
        "added_names": added,
        "scope": scope,
        "removed": removed,
        "evidence": {i: review["evidence"][i] for i in removed if i in review["evidence"]},
        "control": {i: review["control"][i] for i in control},
        "disclosed": {
            "new": sorted(set(items_b) - set(items_a)),
            "changed": sorted(i for i in items_a if i in items_b and items_a[i] != items_b[i]),
        },
        "limits": list(LIMITS),
    }


def _config_gate(configs: Tuple[Dict[str, Any], Dict[str, Any]], reasons: Set[str]) -> List[str]:
    """G0: the names the candidate adds to the allowlist (all keys compared)."""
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
    same_run = (
        all(a["measurement"][k] == b["measurement"][k] for k in ("version", "engine"))
        and a["environment"] == b["environment"]
    )
    if bytes_a != bytes_b or not same_run:
        reasons.add("source_or_environment_differs")


def _measured_alike(a: Dict[str, Any], b: Dict[str, Any], reasons: Set[str]) -> None:
    """G5."""
    if a["truncated"] or b["truncated"]:
        reasons.add("truncated")
    if a["excluded"] != b["excluded"]:
        reasons.add("exclusion_changed")
    if any(
        v["measured"] and not b["inventory"].get(k, {}).get("measured")
        for k, v in a["inventory"].items()
    ):
        reasons.add("measurement_lost")
    if a["measurement"]["channels"] != b["measurement"]["channels"]:
        reasons.add("channels_changed")


def _scope(
    added: List[str],
    items_a: Dict[str, Dict[str, Any]],
    removed: List[str],
    tops: Dict[str, Set[str]],
    rows_a: List[list],
    rows_b: List[list],
) -> Dict[str, Dict[str, Any]]:
    """Per added name: the findings under it (by the import at their line), which of
    them go, and the undecided import records under it that the candidate loses."""
    gone = set(removed)
    lost = [r for r in rows_a if r not in rows_b]
    scope = {}
    for name in added:
        under = sorted(i for i, t in tops.items() if name in t)
        scope[name] = {
            "findings": under,
            "rules": sorted({items_a[i]["rule"] for i in under}),
            "removed": [i for i in under if i in gone],
            "kept": [i for i in under if i not in gone],
            "undecided_lost": [r for r in lost if str(r[2]).split(".")[0] == name],
        }
    return scope


def _scan(root: Path, config_path: Optional[Path]) -> Tuple[Dict[str, Any], List[list]]:
    """A read-only snapshot with exactly `config_path` (None: defaults) and the
    undecided import records: [file, line, module, name, reason]."""
    from slop_detector.report_view import short_path

    snap, result = scan_snapshot(root, config_path, config_resolved=True)
    rows = sorted(
        (
            [
                short_path(f.file_path, str(root)),
                r.get("line"),
                r.get("requested_module"),
                r.get("requested_name"),
                r.get("reason"),
            ]
            for f in result.file_results
            for r in getattr(f, "unverified_imports", None) or []
        ),
        key=repr,
    )
    return snap, rows


def _import_tops(root: Path, item: Dict[str, Any]) -> Set[str]:
    """Top-level names imported by the statement at the item's line (none when the
    file does not parse or no import starts there)."""
    try:
        tree = ast.parse((root / item["file"]).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError, UnicodeDecodeError):
        return set()
    names: Set[str] = set()
    for node in ast.walk(tree):
        if getattr(node, "lineno", None) != item["line"]:
            continue
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names
