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

A rule takes (root, content) and returns SemanticFinding objects; R1-R4 register
in RULES. With no rule the channel does not exist yet: no coverage at all, as in
3.20, never a measurement and never a state that changes a report.
The structural JSIssue list, its score and its file scope are never touched here.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from slop_detector.finding_identity import fingerprint
from slop_detector.project_resolution import current_scan_root
from slop_detector.semantic import SemanticFinding

logger = logging.getLogger(__name__)

Rule = Callable[[Any, str], List[SemanticFinding]]
RULES: List[Rule] = []

# Test conventions of JS/TS projects (vitest and jest defaults; knip models the same).
_TEST_DIR = re.compile(r"(^|/)(__tests__|__mocks__|__fixtures__|tests?|spec)/", re.IGNORECASE)
_TEST_NAME = re.compile(r"\.(test|spec|test-d|spec-d)\.[cm]?[jt]sx?$", re.IGNORECASE)
_BENCH_NAME = re.compile(r"\.bench\.[cm]?[jt]sx?$", re.IGNORECASE)
# Strong generated-code evidence, read only in the comments before the first code.
_GENERATED_TAG = re.compile(r"@generated\b", re.IGNORECASE)
_GENERATED_BY = re.compile(r"\bgenerated\b", re.IGNORECASE)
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
    """`@generated`, or `generated` with a do-not-edit warning, in the comments that
    come before the first code of the file."""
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
    try:
        for rule in RULES:
            findings += rule(root, content)
    except Exception as e:  # an analysis defect: say so, never "nothing found"
        logger.warning(f"JS/TS hollow channel failed: {e}")
        return [], {"state": "UNMEASURED", "reason": "error", "error_type": type(e).__name__}
    bind_semantic(findings, content)
    coverage: Dict[str, Any] = {"state": "MEASURED"}
    if _BENCH_NAME.search(project_path(file_path)):
        coverage["role"] = "benchmark"
    return sorted(findings, key=lambda f: (f.line, f.kind)), coverage


def bind_semantic(findings: List[SemanticFinding], content: str) -> None:
    """Address each candidate by its line text and line, as finding_identity.bind_lines
    does for the structural issues: one candidate of a kind on a line keeps L<line>,
    several are told apart by their order."""
    lines = content.splitlines()
    shared = Counter((f.kind, f.line) for f in findings)
    order: Counter = Counter()
    for f in findings:
        key = (f.kind, f.line)
        order[key] += 1
        f.fingerprint = fingerprint(lines, f.line)
        f.locator = f"L{f.line}" if shared[key] == 1 else f"L{f.line}#{order[key]}"
