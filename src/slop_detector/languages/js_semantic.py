"""The JS/TS hollow channel (3.21): review candidates kept out of the score.

It reads the tree the structural analysis already parsed and returns
(semantic_findings, semantic_coverage) in the Python channel's shapes
(semantic.SemanticFinding; coverage with a `state`). The states reuse the
existing vocabulary:

- MEASURED: the rules ran on this file.
- NOT_APPLICABLE (reason `test_file`): a test file; mocks and stubs look hollow on
  purpose. Out of scope, so not counted against the total.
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
from typing import Any, Callable, Dict, List, Optional, Tuple

from slop_detector.finding_identity import fingerprint
from slop_detector.semantic import SemanticFinding

logger = logging.getLogger(__name__)

Rule = Callable[[Any, str], List[SemanticFinding]]
RULES: List[Rule] = []

# Test conventions of JS/TS projects; only these paths count as tests.
_TEST_PATH = re.compile(
    r"(^|/)(__tests__|__mocks__|__fixtures__|tests?|spec)/|\.(test|spec)\.[cm]?[jt]sx?$",
    re.IGNORECASE,
)


def is_test_path(file_path: str) -> bool:
    return bool(_TEST_PATH.search(file_path.replace("\\", "/")))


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
    return sorted(findings, key=lambda f: (f.line, f.kind)), {"state": "MEASURED"}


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
