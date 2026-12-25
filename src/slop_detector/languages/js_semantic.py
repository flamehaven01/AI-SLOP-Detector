"""The JS/TS hollow channel (3.21): review candidates kept out of the score.

It reads the tree the structural analysis already parsed and returns
(semantic_findings, semantic_coverage) in the Python channel's shapes
(semantic.SemanticFinding; coverage with a `state`). The states reuse the
existing vocabulary:

- MEASURED: the rules ran on this file.
- NOT_APPLICABLE (reason `test_file` or `generated_file`): a test, mock or fixture file
  (mocks and stubs look hollow on purpose), or generated code with a strong header.
  Out of scope, so not counted against the total. A benchmark is measured and marked
  (`role: benchmark`). The role is read from the path below the scan root, never from
  folders above the project (a single-file scan reads only the file name).
- UNMEASURED (reason `no_parser`, `parse_error`, `error`): the rules did not run. A
  tree with ERROR or missing nodes is not judged at all: an error outside a
  function can still change its bindings and boundaries.

A rule reads the module's shared facts (js_facts.module_facts, computed once per
file) and returns a RuleOutcome: its candidates and the functions it could not
decide, with the reason; R1-R4 register in RULES. Coverage counts three different
things: `functions` analyzed, `undecided_functions` (each function once, whatever
rules left it undecided) and `unknown_reasons` (events per `rule:reason`). No effect
state is reported before an effect analysis exists. With no rule the channel does not exist yet: no coverage at all, as in
3.20, never a measurement and never a state that changes a report.
The structural JSIssue list, its score and its file scope are never touched here.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from slop_detector.ast_index import source_lines
from slop_detector.finding_identity import fingerprint
from slop_detector.languages.js_facts import ModuleFacts, RuleOutcome, module_facts
from slop_detector.languages.js_rule_async import async_completion
from slop_detector.languages.js_rule_effect import effect_contract
from slop_detector.languages.js_rule_failure import failure_handling
from slop_detector.languages.js_rule_input import input_contract
from slop_detector.project_resolution import current_scan_root
from slop_detector.semantic import SemanticFinding

logger = logging.getLogger(__name__)


Rule = Callable[[ModuleFacts, str], RuleOutcome]
# R1-R4 (3.21)
RULES: List[Rule] = [failure_handling, async_completion, input_contract, effect_contract]
# The candidate kinds each rule reports. prove (3.23.1) accepts a gone candidate only
# when its rule decided its function again: coverage["decided"] is read by kind.
RULE_KINDS: Dict[str, Tuple[str, ...]] = {
    "failure_handling": ("failure_reported_as_success", "finally_return_hides_failure"),
    "async_completion": ("success_before_completion",),
    "input_contract": ("input_ignored_with_constant_result",),
    "effect_contract": ("success_without_effect",),
}

# Test conventions of JS/TS projects (the vitest and jest defaults).
_TEST_DIR = re.compile(r"(^|/)(__tests__|__mocks__|__fixtures__|tests?|spec)/", re.IGNORECASE)
_TEST_NAME = re.compile(r"\.(test|spec|test-d|spec-d)\.[cm]?[jt]sx?$", re.IGNORECASE)
_BENCH_NAME = re.compile(r"\.bench\.[cm]?[jt]sx?$", re.IGNORECASE)
# Strong generated-code evidence, read only in the comments before the first code.
# `@generated` as a directive: the first word of a comment line, not a mention in prose.
_GENERATED_TAG = re.compile(r"^\s*(?://+|/\*+|\*)?\s*@generated\b", re.IGNORECASE | re.MULTILINE)
# A generator named in the header (with a do-not-edit warning below), not the word alone.
_GENERATED_BY = re.compile(
    r"\b(auto-?generated|code generated|generated (by|from|with))\b", re.IGNORECASE
)
_DO_NOT_EDIT = re.compile(r"\b(do not|don't|must not) (edit|modify)\b", re.IGNORECASE)


def project_path(file_path: str) -> str:
    """The path below the scan root (`/`-separated), or the file name when the file is
    not under a scan root: the folders above a project say nothing about its files."""
    path = Path(file_path).resolve()
    root = current_scan_root()
    if root is not None and (root == path or root in path.parents):
        return path.relative_to(root).as_posix()
    return path.name


def is_test_path(file_path: str) -> bool:
    rel = project_path(file_path)
    return bool(_TEST_NAME.search(rel) or _TEST_DIR.search(rel))


def is_generated(root: Any, content: str) -> bool:
    """An `@generated` directive, or a named generator with a do-not-edit warning, in
    the comments that come before the first code of the file. Prose that only uses the
    words is not enough: a file wrongly taken as generated is never judged."""
    leading = []
    raw = content.encode("utf-8", errors="replace")  # the bytes tree-sitter parsed
    for child in root.children:
        if child.type != "comment":
            break
        leading.append(raw[child.start_byte : child.end_byte].decode("utf-8", "replace"))
    text = "\n".join(leading)
    return bool(
        _GENERATED_TAG.search(text) or (_GENERATED_BY.search(text) and _DO_NOT_EDIT.search(text))
    )


def hollow_channel(
    root: Optional[Any], file_path: str, content: str
) -> Tuple[List[SemanticFinding], Dict[str, Any]]:
    """(findings, coverage) for one file; `root` is None when no parser ran."""
    if not RULES:
        return [], {}
    if is_test_path(file_path):
        return [], {"state": "NOT_APPLICABLE", "reason": "test_file"}
    if root is None:
        return [], {"state": "UNMEASURED", "reason": "no_parser"}
    if is_generated(root, content):
        return [], {"state": "NOT_APPLICABLE", "reason": "generated_file"}
    if root.has_error:
        return [], {"state": "UNMEASURED", "reason": "parse_error"}
    findings: List[SemanticFinding] = []
    undecided: Set[int] = set()
    events: Counter = Counter()
    targets: Dict[str, int] = {}
    decided: Dict[str, List[List[int]]] = {}
    try:
        facts = module_facts(root)
        for rule in RULES:
            outcome = rule(facts, content)
            findings += outcome.findings
            targets[getattr(rule, "__name__", "rule")] = outcome.targets
            for function, reason in outcome.undecided:
                undecided.add(id(function))
                events[f"{getattr(rule, '__name__', 'rule')}:{reason}"] += 1
            _record_decided(decided, rule, outcome)
    except Exception as e:  # an analysis defect: say so, never "nothing found"
        logger.warning(f"JS/TS hollow channel failed: {e}")
        return [], {"state": "UNMEASURED", "reason": "error", "error_type": type(e).__name__}
    bind_semantic(findings, content)
    coverage: Dict[str, Any] = {
        "state": "MEASURED",
        "functions": len(facts.functions),
        "rule_targets": dict(sorted(targets.items())),
        "undecided_functions": len(undecided),
        "unknown_reasons": dict(sorted(events.items())),
        "decided": decided,
    }
    if _BENCH_NAME.search(project_path(file_path)):
        coverage["role"] = "benchmark"
    return sorted(findings, key=lambda f: (f.line, f.kind)), coverage


def _record_decided(decided: Dict[str, List[List[int]]], rule: Rule, outcome: Any) -> None:
    """[first, last] lines of each function the rule applied to and decided, under each
    kind it reports (RULE_KINDS): the functions where a gone candidate of that kind was
    judged again rather than left undecided, unjudged or out of the rule's reach."""
    skipped = {id(function) for function, _ in outcome.undecided}
    skipped |= {id(function) for function in getattr(outcome, "unjudged", ())}
    spans = sorted(
        {
            (f.node.start_point[0] + 1, f.node.end_point[0] + 1)
            for f in outcome.applied
            if id(f) not in skipped
        }
    )
    for kind in RULE_KINDS.get(getattr(rule, "__name__", ""), ()):
        decided[kind] = [list(s) for s in spans]


def bind_semantic(findings: List[SemanticFinding], content: str) -> None:
    """Address each candidate by its line text and line, as finding_identity.bind_lines
    does for the structural issues: one candidate of a kind on a line keeps L<line>,
    several are told apart by their order."""
    lines = source_lines(content)
    shared = Counter((f.kind, f.line) for f in findings)
    order: Counter = Counter()
    for f in findings:
        key = (f.kind, f.line)
        order[key] += 1
        f.fingerprint = fingerprint(lines, f.line)
        f.locator = f"L{f.line}" if shared[key] == 1 else f"L{f.line}#{order[key]}"
