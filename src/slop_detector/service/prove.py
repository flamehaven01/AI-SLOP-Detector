"""Remediation proof: a snapshot before a fix, a receipt after it.

A finding that disappeared is not proof of a fix. `prove` re-scans the target and
compares it with the snapshot item by item (ai_report.prove_state), and tells a real
fix from a suppression, a deleted or renamed function, a different measurement (a
rule disabled, a file excluded or added, another environment), an unparsable file,
a change that adds findings and a change made without the verify step.

Nothing here analyzes code: the scan is ScanService (read-only), the items are the
AI report /1 records. Nothing in the target is changed or run. REVIEWABLE means a
candidate a person should review; the tool never says a fix is accepted.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import ValidationError

from slop_detector.service.origin_check import NOT_IN_ORIGINAL, Origin
from slop_detector.service.score_check import contradictions, score_shape, weights_shape

SNAPSHOT_SCHEMA = "ai-slop-proof-snapshot/2"
_OLD_SNAPSHOT_SCHEMA = "ai-slop-proof-snapshot/1"  # no score, inputs or weights
VERIFY_SCHEMA = "ai-slop-verify-record/1"
RECEIPT_SCHEMA = "ai-slop-prove-receipt/1"
_SNAPSHOT_KEYS = frozenset(
    {
        "schema",
        "truncated",
        "items",
        "inventory",
        "excluded",
        "measurement",
        "environment",
        "tests",
        "suppressions",
        "self_digest",
    }
)
_SNAPSHOT_TYPES = {
    "items": list,
    "inventory": dict,
    "excluded": list,
    "measurement": dict,
    "environment": dict,
    "tests": dict,
    "suppressions": dict,
}
_DECISIONS = frozenset({"ACK", "REJECT", "UNSURE"})
_PARSERS = (
    "tree_sitter_javascript",
    "tree_sitter_typescript",
    "tree_sitter_go",
    "tree_sitter_rust",
)
_SKIP_DIRS = frozenset(
    {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "build", "dist"}
)
_TEST_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs")
LIMITS = [
    "self_digest checks that the snapshot is intact, not who made it",
    "the scores of a snapshot are computed again for Python files only",
    "an item with origin NOT_CHECKED was not confirmed in the original file: git does not have "
    "that version, the file is not Python, or its rule reads more than the file",
    "a snapshot of another directory with the same file paths is compared as this project",
    "tests are not run: behavior and final acceptance are decided outside the tool",
    "a test file that changed is held for review; a weakened assertion is not judged",
    "an item that persists is not compared by its measured values: a worse metric shows only in a new scan",
    "an item held as measurement_changed carries `comparison`, the result its comparison gives "
    "when the two measurements are read as equal: advisory only, never a fix candidate, an "
    "acceptance or an exit code",
]
# Each reason a receipt can give; the receipt carries the meaning of the ones it uses.
REASONS = {
    "finding_gone": "the finding is gone from code that changed, measured the same way",
    "same_id": "the finding is still there",
    "moved": "the finding is still there, at another place",
    "suppressed": (
        "a new suppression comment or @slop.ignore covers it, its function still "
        "suppresses the same rule, or its function or class was newly made an interface "
        "(ABC, Protocol, @abstractmethod, a subclass that overrides it), which the rules "
        "exempt"
    ),
    "fp_declared_pending_review": "a new fp: declaration covers it; a person decides",
    "symbol_removed": (
        "its function or class was deleted or renamed (JS/TS: also moved into another "
        "function, class or object, or rewritten as another kind of function; Go: also "
        "moved to another file or another receiver type)"
    ),
    "symbol_unverifiable": (
        "a finding is gone, but whether its function still exists cannot be checked "
        "(Rust; JS/TS and Go without a parser, unreadable, a snapshot without names, or "
        "an anonymous function or one in an unnamed object)"
    ),
    "rule_not_decided": (
        "a JS/TS review candidate is gone, but its rule no longer applies to its "
        "function or could not decide it now"
    ),
    "symbol_ambiguous": (
        "a finding is gone, but its function is one of several with the same name (Python: "
        "and one of them is gone too), or shares its lines with another function (JS/TS, Go)"
    ),
    "not_measured": (
        "a file measured before, a new one or a changed one could not be fully measured now "
        "(it does not parse, or a rule or channel failed on it)"
    ),
    "file_unchanged": "the finding is gone but its file did not change",
    "not_in_original": (
        "the original file, read from git by its SHA-256, does not have this finding: "
        "nothing was fixed"
    ),
    "measurement_changed": "the configuration, the analyzed files or the environment changed",
    "reworded": "the same violation is still there, reworded",
    "ambiguous": "which copy of the finding went is unknown",
    "no_fix": "no item became FIXED_CANDIDATE",
    "regression": "the change added findings (new_items)",
    "tests_changed": "a test file changed: a person checks it",
    "rejected_but_changed": (
        "the file of an item decided REJECT changed (checked per file: a fix elsewhere "
        "in that file holds it too)"
    ),
    "unverified_change": "an item changed without a decision",
    "unrelated_change": "a file with no ACKed item changed",
    "unsure": "an item is decided UNSURE: a person decides it",
}


class ProveInputError(Exception):
    """An input `prove` refuses: no receipt is written."""


def _digest(body: Dict[str, Any]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _test_files(root: Path) -> Dict[str, str]:
    """Test files of the project (path facts), path -> SHA-256. The walk is the scan's own
    bounded walk: a link (symlink, junction) that leads outside the project is not followed."""
    from slop_detector.path_boundary import bounded_walk, walk_boundary
    from slop_detector.path_facts import facts_for

    found: Dict[str, str] = {}
    for current, dirs, files in bounded_walk(root, walk_boundary(root)):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            path = Path(current) / name
            if path.suffix in _TEST_SUFFIXES and facts_for(path, root).is_test:
                found[path.relative_to(root).as_posix()] = _sha256(path)
    return found


def _environment(root: Path) -> Dict[str, Any]:
    from slop_detector.import_providers import find_target_environment

    target = find_target_environment((root,))
    return {
        "parsers": {name: importlib.util.find_spec(name) is not None for name in _PARSERS},
        "target_environment": target.fingerprint if target is not None else None,
        "target_python": target.python_version if target is not None else None,
    }


def _inventory_entry(f: Any, language: str, parse_error: bool) -> Dict[str, Any]:
    """One analyzed file. Measured as core.py counts it for the cache: parsed, no rule
    raised, the semantic channel not UNMEASURED, the claim channel fully measured (a
    channel that failed hides what it would find). The JS/TS hollow channel (3.21) is
    left out of `measured`: it does not run without a parser or on a parse error, which
    says nothing about the structural findings; its own candidates are held by
    `semantic` instead (_candidate_unmeasured)."""
    from slop_detector.claim_findings import fully_measured

    semantic = (getattr(f, "semantic_coverage", None) or {}).get("state")
    measured = (
        not parse_error
        and not getattr(f, "pattern_errors", None)
        and (language != "python" or semantic != "UNMEASURED")
        and fully_measured(getattr(f, "claim_coverage", None) or {})
    )
    entry = {
        "sha256": getattr(f, "source_sha256", "") or "",
        "language": language,
        "measured": measured,
        "semantic": semantic,
    }
    return entry


def _score_entry(f: Any, root: Path) -> Dict[str, Any]:
    """The score of a Python file, the values it was computed from, and the ids of the
    findings that add no penalty, for service.score_check to compute it again."""
    from slop_detector.ai_report import item_id
    from slop_detector.core_scoring import scored_usage_ratio
    from slop_detector.report_view import uncounted_items

    return {
        "value": f.deficit_score,
        "ldr": f.ldr.ldr_score,
        "inflation": f.inflation.inflation_score,
        "ddc": scored_usage_ratio(f.ddc),
        "skipped": sorted(f.skipped_metrics),
        "uncounted": sorted(item_id(item, str(root)) for item in uncounted_items(f)),
    }


def _js_decided(f: Any, language: str) -> Dict[str, Any]:
    """Where each JS/TS rule decided a function (3.23.1, _js_rule_decided)."""
    decided = (getattr(f, "semantic_coverage", None) or {}).get("decided")
    if language == "javascript" and decided is not None:
        return {"decided": decided}
    return {}


def _suppression_entry(f: Any) -> Optional[Dict[str, Any]]:
    """The file's suppressions: ledger entries (rule, the function they sit in, fp:) and
    @slop.ignore functions. By function, not by count per file: a suppression moved from
    one function to another is a new one where it lands."""
    entries = getattr(f, "suppression_ledger", None) or []
    spans = _symbols(Path(f.file_path)) if entries else None
    ledger = [
        [e.pattern_id, _enclosing(spans, e.suppressed_line), bool(e.declared_false_positive)]
        for e in entries
    ]
    ignored = sorted(i.name for i in getattr(f, "ignored_functions", None) or [])
    return {"ledger": sorted(ledger), "ignored": ignored} if ledger or ignored else None


def take_snapshot(
    target: Path, config_path: Optional[Path] = None, config_resolved: bool = False
) -> Dict[str, Any]:
    """The full, read-only state a later `prove` compares with. `config_path` is the
    scan's (ScanRequest): SLOP_CONFIG beats it, it beats the project's .slopconfig.yaml;
    config_resolved: the caller already chose it (ScanRequest.config_resolved)."""
    snap = scan_snapshot(target, config_path, config_resolved)[0]
    _refuse_contradictions(snap)  # found now, not after the code it is of has changed
    return snap


def scan_snapshot(
    target: Path,
    config_path: Optional[Path] = None,
    config_resolved: bool = False,
    names: bool = True,
    decided: bool = False,
) -> Tuple[Dict[str, Any], Any]:
    """take_snapshot, with the project scan result it was built from. names: the JS/TS
    and Go names a later prove reads from the snapshot (_add_symbols); decided: where each
    JS/TS rule decided a function, which prove reads from its own re-scan only
    (_js_rule_decided)."""
    from slop_detector.ai_report import build_records, validate
    from slop_detector.core_project import is_parse_error
    from slop_detector.history import measurement_provenance
    from slop_detector.language_registry import language_results
    from slop_detector.report_view import build_report_view, short_path
    from slop_detector.service.scan import ScanRequest, ScanService, WritePolicy

    root = Path(target).resolve()
    outcome = ScanService().run(
        ScanRequest(
            target=root,
            mode="project",
            config_path=config_path,
            config_resolved=config_resolved,
            writes=WritePolicy.READ_ONLY,
        )
    )
    result: Any = outcome.result  # a project scan: a ProjectAnalysis
    records = build_records(build_report_view(result))
    validate(records)
    header = records[0]
    inventory: Dict[str, Dict[str, Any]] = {}
    suppressions: Dict[str, Dict[str, Any]] = {}
    groups = [("python", result.file_results)] + [
        (item.name, files) for item, files in language_results(result)
    ]
    for language, files in groups:
        for f in files:
            rel = short_path(f.file_path, str(root))
            inventory[rel] = _inventory_entry(f, language, is_parse_error(f))
            if language == "python" and not is_parse_error(f):
                inventory[rel]["score"] = _score_entry(f, root)
            if decided:
                inventory[rel].update(_js_decided(f, language))
            hidden = _suppression_entry(f)
            if hidden:
                suppressions[rel] = hidden
    if names:
        _add_symbols(root, inventory, records[1:])
        _add_definitions(root, inventory, records[1:])
    excluded = (getattr(result, "scan_coverage", None) or {}).get("excluded", {})
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "truncated": header["truncated"],
        "items": records[1:],
        "inventory": inventory,
        "excluded": sorted(str(p) for p in excluded.get("files", [])),
        "measurement": {
            "fingerprint": measurement_provenance(outcome.config, root).measurement_fingerprint,
            "version": header["version"],
            "engine": header["engine"],
            "channels": header["measurement"],
            "weights": dict(outcome.config.get_weights()),
        },
        "environment": _environment(root),
        "tests": _test_files(root),
        "suppressions": suppressions,
    }
    snapshot["self_digest"] = _digest(snapshot)
    return snapshot, result


def _span_reader(language: Optional[str]) -> Any:
    """The symbol_spans of a language whose functions prove finds again, else None."""
    from slop_detector.languages import go_symbols, js_symbols

    readers = {"javascript": js_symbols.symbol_spans, "go": go_symbols.symbol_spans}
    return readers.get(language or "")


def _add_symbols(
    root: Path, inventory: Dict[str, Dict[str, Any]], items: List[Dict[str, Any]]
) -> None:
    """The qualified function names of each JS/TS and Go file with findings, read from
    the bytes the scan measured (_span_reader); absent when they cannot be read.
    Only the names prove can read are kept (_holding_names)."""
    lines: Dict[str, Set[int]] = {}
    for item in items:
        lines.setdefault(item["file"], set()).add(item["line"])
    for rel in sorted(lines):
        entry = inventory.get(rel)
        read = _span_reader(entry["language"]) if entry is not None else None
        if entry is None or read is None:
            continue
        spans = read(root / rel, entry["sha256"])
        if spans is not None:
            entry["symbols"] = _holding_names(spans, lines[rel])


def _add_definitions(
    root: Path, inventory: Dict[str, Dict[str, Any]], items: List[Dict[str, Any]]
) -> None:
    """What the function or class of each Python item is defined as, once per definition
    of that name (_python_symbol_held), and which of them are an interface
    (_newly_interface)."""
    symbols: Dict[str, Set[str]] = {}
    for item in items:
        if item["file"].endswith(".py"):
            symbols.setdefault(item["file"], set()).add(item["symbol"])
    for rel in sorted(symbols):
        names = _symbols(root / rel) or {}
        found = {name: _kinds(names[name]) for name in sorted(symbols[rel]) if name in names}
        if rel in inventory and found:
            inventory[rel]["definitions"] = found
            inventory[rel]["interfaces"] = sorted(set(found) & _interfaces(root / rel))


def _kinds(definitions: List[tuple]) -> List[str]:
    return sorted(kind for _, _, kind in definitions)


def _holding_names(spans: Dict[str, List[List[Any]]], lines: Set[int]) -> Dict[str, Any]:
    """Every definition of each name with a definition holding one of `lines`. prove
    reads the snapshot's names only through the line of an item (js_symbols.enclosing,
    which looks only at definitions holding that line) and the definitions of the name
    found there (duplicates, node kind), so the result of each is the same as with all
    the file's names."""
    return {
        name: defs
        for name, defs in spans.items()
        if any(first <= line <= last for first, last, _ in defs for line in lines)
    }


def _refuse_contradictions(snap: Dict[str, Any]) -> None:
    problems = contradictions(snap)
    if problems:
        rel, problem = problems[0]
        more = f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""
        raise ProveInputError(f"the snapshot does not add up: {rel}: {problem}{more}")


def _check_shape(snap: Any) -> None:
    """Schema, keys, self_digest, not truncated, field types; ProveInputError otherwise."""
    if isinstance(snap, dict) and snap.get("schema") == _OLD_SNAPSHOT_SCHEMA:
        raise ProveInputError(
            f"an {_OLD_SNAPSHOT_SCHEMA} snapshot is from before 3.25.0 and cannot be checked: "
            "take the snapshot again with this version, from the code before the fix"
        )
    if not isinstance(snap, dict) or snap.get("schema") != SNAPSHOT_SCHEMA:
        raise ProveInputError(f"not an {SNAPSHOT_SCHEMA} snapshot")
    if set(snap) != _SNAPSHOT_KEYS:
        raise ProveInputError("the snapshot does not have the snapshot keys")
    if snap["self_digest"] != _digest({k: v for k, v in snap.items() if k != "self_digest"}):
        raise ProveInputError("the snapshot does not match its self_digest")
    if snap["truncated"]:
        raise ProveInputError("the snapshot is truncated")
    if not all(isinstance(snap[k], t) for k, t in _SNAPSHOT_TYPES.items()) or not _fields_used(
        snap
    ):
        raise ProveInputError("a snapshot field has the wrong type")


def _fields_used(snap: Dict[str, Any]) -> bool:
    """The nested values `prove` reads have the types it reads them as."""
    inventory = all(_inventory_entry_shape(v) for v in snap["inventory"].values())
    hidden = all(
        isinstance(v, dict) and _suppression_entry_shape(v) for v in snap["suppressions"].values()
    )
    tests = all(isinstance(v, str) for v in snap["tests"].values())
    measurement = snap["measurement"]
    return (
        inventory
        and hidden
        and tests
        and isinstance(measurement.get("fingerprint"), str)
        and weights_shape(measurement.get("weights"))
    )


def _inventory_entry_shape(v: Any) -> bool:
    optional = {
        "symbols": _symbols_shape,
        "decided": _decided_shape,
        "definitions": _definitions_shape,
        "interfaces": _names_shape,
        "score": score_shape,
    }
    return (
        isinstance(v, dict)
        and isinstance(v.get("sha256"), str)
        and isinstance(v.get("measured"), bool)
        and all(shape(v[field]) for field, shape in optional.items() if field in v)
    )


def _definitions_shape(definitions: Any) -> bool:
    """name -> [kind, ...] (_add_definitions)."""
    return isinstance(definitions, dict) and all(
        isinstance(kinds, list) and all(isinstance(kind, str) for kind in kinds)
        for kinds in definitions.values()
    )


def _names_shape(names: Any) -> bool:
    return isinstance(names, list) and all(isinstance(name, str) for name in names)


def _symbols_shape(symbols: Any) -> bool:
    """name -> [[first, last, node kind], ...] (languages.js_symbols)."""
    return _lines_shape(symbols, 3) and all(
        isinstance(s[2], str) for spans in symbols.values() for s in spans
    )


def _decided_shape(decided: Any) -> bool:
    """kind -> [[first, last], ...] (languages.js_semantic coverage "decided")."""
    return _lines_shape(decided, 2)


def _lines_shape(table: Any, width: int) -> bool:
    return isinstance(table, dict) and all(
        isinstance(key, str)
        and isinstance(spans, list)
        and all(
            isinstance(s, list)
            and len(s) == width
            and isinstance(s[0], int)
            and isinstance(s[1], int)
            for s in spans
        )
        for key, spans in table.items()
    )


def _suppression_entry_shape(entry: Dict[str, Any]) -> bool:
    """ledger: [rule, function, fp] lists of str, str, bool; ignored: function names."""
    ledger, ignored = entry.get("ledger", []), entry.get("ignored", [])
    return (
        isinstance(ledger, list)
        and isinstance(ignored, list)
        and all(isinstance(name, str) for name in ignored)
        and all(
            isinstance(e, list)
            and len(e) == 3
            and isinstance(e[0], str)
            and isinstance(e[1], str)
            and isinstance(e[2], bool)
            for e in ledger
        )
    )


def check_output(path: Path, before: Optional[Path] = None) -> None:
    """Refuse to overwrite an existing file that is not a snapshot or a receipt (told by its
    form: the schema, or the receipt heading), so a mistyped -o never replaces source or
    configuration; and the snapshot `before` a receipt is made from, which cannot be taken
    again once the code changed."""
    target = Path(path)
    if before is not None and target.resolve() == Path(before).resolve():
        raise ProveInputError(f"{target} is the snapshot to compare with; not overwritten")
    if not target.exists():
        return
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ProveInputError(f"{target} exists and is not a snapshot or receipt: {exc}") from exc
    if text.startswith("# Prove receipt:"):
        return
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not (isinstance(data, dict) and data.get("schema") in (SNAPSHOT_SCHEMA, RECEIPT_SCHEMA)):
        raise ProveInputError(f"{target} exists and is not a snapshot or receipt; not overwritten")


def load_snapshot(path: Path) -> Dict[str, Any]:
    """A snapshot, or ProveInputError when it cannot be compared with."""
    from slop_detector.ai_report import Record

    try:
        snap = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProveInputError(f"snapshot not readable: {exc}") from exc
    _check_shape(snap)
    try:
        for record in snap["items"]:
            Record.model_validate(record)
    except ValidationError as exc:
        raise ProveInputError(f"a snapshot item failed its schema: {exc.error_count()}") from exc
    ids = [r["id"] for r in snap["items"]]
    if len(set(ids)) != len(ids):
        raise ProveInputError("the snapshot has two items with one id")
    _refuse_contradictions(snap)
    return snap


def load_decisions(path: Path, before: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """id -> decision of a verify record bound to `before`, or ProveInputError."""
    try:
        record = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProveInputError(f"verify record not readable: {exc}") from exc
    return bind_decisions(record, before)


def bind_decisions(record: Any, before: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """id -> decision of a parsed verify record bound to `before`, or ProveInputError."""
    if not isinstance(record, dict) or record.get("schema") != VERIFY_SCHEMA:
        raise ProveInputError(f"not an {VERIFY_SCHEMA} record")
    if record.get("before_snapshot_sha256") != before["self_digest"]:
        raise ProveInputError("the verify record is for another snapshot")
    known = {r["id"] for r in before["items"]}
    decisions: Dict[str, Dict[str, str]] = {}
    entries = record.get("decisions")
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ProveInputError("decisions must be a list of {id, decision, reason}")
    for entry in entries:
        _check_decision(entry, known, decisions)
        decisions[entry["id"]] = entry
    return decisions


def _check_decision(entry: Dict[str, Any], known: Set[str], seen: Dict[str, Any]) -> None:
    item_id = entry.get("id")
    if not isinstance(item_id, str):
        raise ProveInputError("a decision needs an item id (a string)")
    if item_id in seen:
        raise ProveInputError(f"two decisions for {item_id}")
    if item_id not in known:
        raise ProveInputError(f"{item_id} is not an item of the snapshot")
    decision = entry.get("decision")
    if (
        not isinstance(decision, str)
        or decision not in _DECISIONS
        or not str(entry.get("reason") or "").strip()
    ):
        raise ProveInputError(f"{item_id}: a decision needs ACK, REJECT or UNSURE and a reason")


def _tree(path: Path) -> Optional[ast.Module]:
    try:
        return ast.parse(path.read_bytes().decode("utf-8-sig", errors="ignore"))
    except (OSError, SyntaxError, ValueError):
        return None


def _interfaces(path: Path) -> Set[str]:
    from slop_detector.ast_index import source_lines
    from slop_detector.patterns.declared_intent import declared_interfaces

    tree = _tree(path)
    if tree is None:
        return set()
    text = path.read_bytes().decode("utf-8-sig", errors="ignore")
    return declared_interfaces(tree, source_lines(text))


def _symbols(path: Path) -> Optional[Dict[str, List[tuple]]]:
    """Qualified function and class names of a Python file -> (first, last line, kind) of
    each definition (a property has one per accessor); None when unparsable. Decoded as
    the scan does (core)."""
    tree = _tree(path)
    if tree is None:
        return None
    names: Dict[str, List[tuple]] = {}
    stack: List[tuple] = [(tree, "")]
    while stack:
        node, prefix = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                first = min([child.lineno] + [d.lineno for d in child.decorator_list])
                last = getattr(child, "end_lineno", None) or child.lineno
                kind = "class" if isinstance(child, ast.ClassDef) else "function"
                names.setdefault(prefix + child.name, []).append((first, last, kind))
                stack.append((child, prefix + child.name + "."))
            else:
                stack.append((child, prefix))
    return names


def _enclosing(spans: Optional[Dict[str, List[tuple]]], line: int) -> str:
    """The innermost function or class holding `line` (`<module>` for none)."""
    holding = [
        (first, name)
        for name, definitions in (spans or {}).items()
        for first, last, _ in definitions
        if first <= line <= last
    ]
    return max(holding)[1] if holding else "<module>"


def _comparable(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    """What makes the two measurements different (empty: comparable)."""
    changes = []
    if before["measurement"]["fingerprint"] != after["measurement"]["fingerprint"]:
        changes.append("configuration, detector or engine")
    if set(before["inventory"]) != set(after["inventory"]):
        changes.append("analyzed files")
    if before["environment"] != after["environment"]:
        changes.append("environment")
    return changes


def _suppressed(
    rec: Dict[str, Any], before: Dict[str, Any], after: Dict[str, Any]
) -> Optional[str]:
    """`suppressed` when the re-scan newly ignores the item's function, or one around it
    (@slop.ignore works by the bare name of the decorated function). Suppression comments
    are judged once the finding is gone (_gone_unless_suppressed)."""

    def ignored(snap):
        return set(snap["suppressions"].get(rec["file"], {}).get("ignored", []))

    if set(rec["symbol"].split(".")) & (ignored(after) - ignored(before)):
        return "suppressed"
    return None


def _not_comparable_item(rec, before, after, root) -> Optional[str]:
    """Why the item cannot be compared at all: not measured, hidden, or no symbol."""
    now = after["inventory"].get(rec["file"])
    if now is None or not now["measured"]:
        return "not_measured"
    hidden = _suppressed(rec, before, after)
    if hidden:
        return hidden
    if not rec["file"].endswith(".py"):
        return None  # compared below; only a finding that is gone needs its symbol
    names = _symbols(root / rec["file"])
    if names is None or (rec["symbol"] != "<module>" and rec["symbol"] not in names):
        return "symbol_removed"
    return None


def _candidate_unmeasured(rec, after) -> Optional[str]:
    """A JS/TS review candidate whose hollow channel did not measure the file now (no
    parser, a parse error, a test file, no rule at all) is not compared: gone is not
    fixed. Python candidates keep the file rule (_inventory_entry)."""
    if rec.get("kind") != "REVIEW_CANDIDATE":
        return None
    now = after["inventory"].get(rec["file"]) or {}
    if now.get("language", "python") != "python" and now.get("semantic") != "MEASURED":
        return "not_measured"
    return None


def _item_state(rec, before, after, root, changes, read_now):
    from slop_detector.ai_report import prove_state

    blocked = _not_comparable_item(rec, before, after, root) or _candidate_unmeasured(rec, after)
    if blocked:
        return "HOLD", blocked
    rel = rec["file"]
    now = after["inventory"][rel]
    state = prove_state(before["items"], after["items"], rec["id"], True)
    if state != "PERSISTS":
        # a finding that is gone is a fix candidate only when its function is found
        # again; Rust is not checked; one still there is PERSISTS
        held = (
            _python_symbol_held(rec, before, root)
            if rel.endswith(".py")
            else _span_symbol_held(rec, before, now, read_now)
        )
        if held:
            return "HOLD", held
    if state == "PERSISTS":
        moved = rec["id"] not in {r["id"] for r in after["items"]}
        return "PERSISTS", "moved" if moved else "same_id"
    if state == "HOLD":
        reworded = any(r["cause_key"] == rec["cause_key"] for r in after["items"])
        return "HOLD", "reworded" if reworded else "ambiguous"
    if before["inventory"].get(rel, {}).get("sha256") == now["sha256"]:
        return "HOLD", "file_unchanged"
    if changes:
        return "HOLD", "measurement_changed"
    return _gone_unless_suppressed(rec, after)


def _python_symbol_held(rec, before, root) -> Optional[str]:
    """Why the definition a gone Python finding sat in is not shown to be there still, or
    None. A name can have several (a property, a branch per platform): when fewer are
    left, the one that went may be the one with the finding. A snapshot without
    definitions (before 3.24.1) is of another measurement, so its items are HOLD anyway."""
    was = before["inventory"].get(rec["file"], {}).get("definitions", {}).get(rec["symbol"])
    if not was:
        return None
    now = _kinds((_symbols(root / rec["file"]) or {}).get(rec["symbol"], []))
    if len(now) < len(was):
        return "symbol_ambiguous"
    if Counter(was) - Counter(now):
        return "symbol_removed"
    return "suppressed" if _newly_interface(rec, before, root) else None


def _newly_interface(rec, before, root) -> bool:
    """Whether the function or class of a gone Python finding was made an interface by
    the change. The rules exempt an interface, so the finding may have gone for that and
    not for a fix: held, even when the code was fixed too. A snapshot without the field
    (before 3.24.2) is of another measurement, so its items are HOLD anyway."""
    was = before["inventory"][rec["file"]].get("interfaces")
    if was is None or rec["symbol"] in was:
        return False
    return rec["symbol"] in _interfaces(root / rec["file"])


def _span_symbol_held(rec, before, now, read_now) -> Optional[str]:
    """Why the function a gone JS/TS or Go finding sat in is not shown to be there still,
    or None. The function is the innermost one holding the finding's line in the snapshot's
    names (_span_reader); it must be the one the finding names, named (not
    anonymous), defined once, and defined once again, of the same kind, in the
    re-scanned bytes, which must parse even for a finding outside any function. A
    review candidate also needs its rule to have decided that function again. read_now:
    the names of a file in the re-scanned bytes (_span_reader), read once."""
    from slop_detector.finding_identity import MODULE

    name, held = _snapshot_enclosing(rec, before)
    if held or name is None:
        return held or "symbol_unverifiable"
    found = read_now(rec["file"], now)
    if found is None:
        return "symbol_unverifiable"
    if name == MODULE:
        return None
    spans = before["inventory"][rec["file"]]["symbols"]
    return _same_function(spans[name][0], found.get(name)) or _js_rule_decided(
        rec, now, found[name][0], found
    )


def _snapshot_enclosing(rec, before) -> Tuple[Optional[str], Optional[str]]:
    """(the qualified name of the function holding the finding in the snapshot, MODULE
    outside any, None) or (None, why it cannot be placed)."""
    from slop_detector.finding_identity import MODULE
    from slop_detector.languages.js_symbols import enclosing

    entry = before["inventory"].get(rec["file"]) or {}
    spans = entry.get("symbols")
    if _span_reader(entry.get("language")) is None or spans is None:
        return None, "symbol_unverifiable"
    name = enclosing(spans, rec["line"])
    if name is None or (name != MODULE and len(spans[name]) > 1):
        return None, "symbol_ambiguous"
    if rec["symbol"] != MODULE and name.split(".")[-1] != rec["symbol"]:
        return None, "symbol_unverifiable"  # the names do not place it in its function
    if "<anonymous>" in name.split("."):
        return None, "symbol_unverifiable"  # nothing names it: one is not an identity
    return name, None


def _same_function(was: List[Any], now: Optional[List[List[Any]]]) -> Optional[str]:
    """The definition found again: once, and of the same node kind."""
    if not now:
        return "symbol_removed"
    if len(now) > 1:
        return "symbol_ambiguous"
    return "symbol_removed" if now[0][2] != was[2] else None


def _js_rule_decided(rec, now, span: List[Any], found: Dict[str, Any]) -> Optional[str]:
    """A gone review candidate counts only where its rule decided its function again
    (inventory "decided", from the hollow channel): a rule that no longer applies there,
    or could not decide it, has not shown the problem gone. A decision is kept by lines,
    so another function on the same lines makes it ambiguous whose it is."""
    if rec.get("kind") != "REVIEW_CANDIDATE":
        return None
    if sum(s[:2] == span[:2] for spans in found.values() for s in spans) > 1:
        return "symbol_ambiguous"
    decided = (now.get("decided") or {}).get(rec["rule"]) or []
    return None if span[:2] in decided else "rule_not_decided"


def _receipt_item(rec, state: str, reason: str, after) -> Dict[str, Any]:
    """One receipt item; one held only by measurement_changed keeps its comparison."""
    item = {
        "id": rec["id"],
        "rule": rec["rule"],
        "file": rec["file"],
        "symbol": rec["symbol"],
        "state": state,
        "reason": reason,
    }
    if reason == "measurement_changed":
        item["comparison"] = _advisory_comparison(rec, after)
    return item


def _origin(root: Path, config_path: Optional[Path], config_resolved: bool) -> Origin:
    """The original files, analyzed with the configuration of the re-scan."""
    from slop_detector.service.scan import ScanRequest, WritePolicy, detector_for

    request = ScanRequest(
        target=root,
        mode="project",
        config_path=config_path,
        config_resolved=config_resolved,
        writes=WritePolicy.READ_ONLY,
    )
    return Origin(root, detector_for(request))


def _names_reader(root: Path):
    """The names of a re-scanned file, read once per file and digest in one prove."""
    read: Dict[Tuple[str, str], Any] = {}

    def read_now(rel: str, entry: Dict[str, Any]):
        key = (rel, entry["sha256"])
        if key not in read:
            spans = _span_reader(entry["language"])
            read[key] = spans(root / rel, entry["sha256"]) if spans is not None else None
        return read[key]

    return read_now


def _advisory_comparison(rec, after) -> Dict[str, Any]:
    """What an item held only by measurement_changed would be if the two measurements
    were the same: every other check has passed (_item_state returns measurement_changed
    last). Advisory: the item stays HOLD and nothing counts it."""
    state, reason = _gone_unless_suppressed(rec, after)
    return {
        "state": state,
        "reason": reason,
        "authority": "ADVISORY_ONLY",
        "measurement_comparable": False,
    }


def _item_reasons(items) -> Set[str]:
    """The reasons of the items and of their advisory comparisons."""
    return {i["reason"] for i in items} | {
        i["comparison"]["reason"] for i in items if "comparison" in i
    }


def _gone_unless_suppressed(rec, after) -> tuple:
    """A finding that is gone while its function still suppresses the same rule: the
    suppression may be the one that hides it (moved within the function, the count kept),
    which the ledger cannot tell apart, so it is held."""
    entry = after["suppressions"].get(rec["file"], {})
    kept = [
        fp
        for rule, symbol, fp in entry.get("ledger", [])
        if (rule, symbol) == (rec["rule"], rec["symbol"])
    ]
    if kept:
        return "HOLD", "fp_declared_pending_review" if any(kept) else "suppressed"
    return "FIXED_CANDIDATE", "finding_gone"


def _newly_unmeasured(before, after) -> List[str]:
    """Files the re-scan did not fully measure that were measured before, are new, or
    changed (a change to a file nothing can measure was not looked at). An unmeasured file
    that did not change holds nothing."""

    def unseen(rel, entry):
        was = before["inventory"].get(rel)
        return was is None or was["measured"] or was["sha256"] != entry["sha256"]

    return sorted(
        rel
        for rel, entry in after["inventory"].items()
        if not entry["measured"] and unseen(rel, entry)
    )


def _changed_files(before, after) -> Set[str]:
    files = set(before["inventory"]) | set(after["inventory"])
    return {
        f
        for f in files
        if before["inventory"].get(f, {}).get("sha256")
        != after["inventory"].get(f, {}).get("sha256")
    }


def _decision_reasons(items, decisions, before, changed) -> tuple:
    """What the decisions hold, by reason: the item ids (the files for unrelated_change)."""
    held: Dict[str, List[str]] = {}
    rejected = []
    acked_files = {
        r["file"] for r in before["items"] if decisions.get(r["id"], {}).get("decision") == "ACK"
    }
    for rec in before["items"]:
        decision = decisions.get(rec["id"], {}).get("decision")
        if decision == "REJECT":
            if rec["file"] in changed:
                held.setdefault("rejected_but_changed", []).append(rec["id"])
            else:
                rejected.append(rec["id"])
        elif decision == "UNSURE":
            held.setdefault("unsure", []).append(rec["id"])
        elif decision is None and items[rec["id"]]["state"] != "PERSISTS":
            held.setdefault("unverified_change", []).append(rec["id"])
    if changed - acked_files:
        held["unrelated_change"] = sorted(changed - acked_files)
    return held, sorted(rejected)


def _changed(items: List[Dict[str, Any]], new_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """What the fix changed, read off the receipt's own items: counts by state, the
    ids of the items that changed (all but PERSISTS same_id, in item order; a finding
    that moved is listed), the number of new findings (the sum of the new_items
    counts). A summary to find them by; the full items stay in the receipt."""
    states = [i["state"] for i in items]
    return {
        "counts": {state: states.count(state) for state in sorted(set(states))},
        "ids": [i["id"] for i in items if (i["state"], i["reason"]) != ("PERSISTS", "same_id")],
        "new_findings": sum(n["count"] for n in new_items),
    }


def prove(
    target: Path,
    before_path: Path,
    decisions_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
    config_resolved: bool = False,
) -> Dict[str, Any]:
    """The receipt of a re-scan of `target` (with `config_path`, as take_snapshot)
    against the snapshot at `before_path`."""
    return prove_scan(target, before_path, decisions_path, config_path, config_resolved)[0]


def inventory_files(snapshot: Dict[str, Any]) -> Dict[str, str]:
    """Path -> SHA-256 of the files a snapshot measured (evidence_binding.generation)."""
    return {rel: entry["sha256"] for rel, entry in snapshot["inventory"].items()}


def prove_scan(
    target: Path,
    before_path: Path,
    decisions_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
    config_resolved: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any], Any]:
    """prove, with the state and the result of the re-scan it compared (scan_snapshot)."""
    from slop_detector.evidence_binding import generation

    root = Path(target).resolve()
    before = load_snapshot(before_path)
    decisions = load_decisions(decisions_path, before) if decisions_path is not None else None
    after, result = scan_snapshot(root, config_path, config_resolved, names=False, decided=True)
    if before["inventory"] and not set(before["inventory"]) & set(after["inventory"]):
        raise ProveInputError("the snapshot is of another project (no analyzed file in common)")
    changes = _comparable(before, after)
    read_now = _names_reader(root)
    origin = _origin(root, config_path, config_resolved)
    items = {}
    for rec in before["items"]:
        state, reason = _item_state(rec, before, after, root, changes, read_now)
        seen = None
        if state == "FIXED_CANDIDATE":
            seen = origin.state(rec, before["inventory"][rec["file"]]["sha256"])
            if seen == NOT_IN_ORIGINAL:
                state, reason, seen = "HOLD", NOT_IN_ORIGINAL, None
        items[rec["id"]] = _receipt_item(rec, state, reason, after)
        if seen is not None:
            items[rec["id"]]["origin"] = seen
    count_before = Counter(r["semantic_key"] for r in before["items"])
    count_after = Counter(r["semantic_key"] for r in after["items"])
    sample = {r["semantic_key"]: r for r in after["items"]}
    new_items = [
        {
            "semantic_key": k,
            "rule": sample[k]["rule"],
            "file": sample[k]["file"],
            "count": n - count_before[k],
        }
        for k, n in sorted(count_after.items())
        if n > count_before[k]
    ]
    reasons: List[str] = []
    if not any(i["state"] == "FIXED_CANDIDATE" for i in items.values()):
        reasons.append("no_fix")
    reasons += [i["reason"] for i in items.values() if i["state"] == "HOLD"]
    if new_items:
        reasons.append("regression")
    if changes:
        reasons.append("measurement_changed")
    if _newly_unmeasured(before, after):
        reasons.append("not_measured")  # what the change added there was not looked at
    if before["tests"] != after["tests"]:
        reasons.append("tests_changed")
    rejected: List[str] = []
    held: Dict[str, List[str]] = {}
    if decisions is not None:
        held, rejected = _decision_reasons(items, decisions, before, _changed_files(before, after))
        reasons += list(held)
    reasons = sorted(set(reasons))
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "before_sha256": before["self_digest"],
        # the analyzed files each side measured, by path and SHA-256
        "generations": {
            "before": generation(inventory_files(before)),
            "after": generation(inventory_files(after)),
        },
        "acceptance": "HOLD" if reasons else "REVIEWABLE",
        "reasons": reasons,
        "reason_meanings": {
            code: REASONS[code] for code in sorted(set(reasons) | _item_reasons(items.values()))
        },
        "items": list(items.values()),
        "changed": _changed(list(items.values()), new_items),
        "new_items": new_items,
        "measurement_changes": changes,
        "rejected": rejected,
        "held_by_decision": held,
        "tests": "NOT_MEASURED",
        "limits": LIMITS,
    }
    return receipt, after, result
