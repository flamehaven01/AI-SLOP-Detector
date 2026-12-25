"""
JavaScript / TypeScript Analyzer (v2.8.0)

Tree-sitter AST-based analysis with regex fallback.
Produces JSFileAnalysis compatible with slop detection pipeline.

Primary (AST mode, requires tree-sitter):
  - Exact function boundaries (no brace-counting approximation)
  - Cyclomatic complexity per function (McCabe)
  - God function detection (lines > threshold AND complexity > threshold)
  - Dead code: unreachable statements after return/throw/break
  - True nesting depth from AST scope chain

Fallback (regex mode, zero-dependency):
  - Line-level pattern matching
  - Approximate nesting depth via brace counting

Metrics:
  ldr_equivalent    : logic lines / total lines
  max_complexity    : highest cyclomatic complexity among functions
  god_function_count: functions exceeding size+complexity thresholds
  dead_code_count   : unreachable statement count
  any_type_count    : TypeScript 'any' usage (TS only)
  console_log_count : debug print density

Patterns detected (AST-precise):
  js_var_usage         : var declaration (modernization debt)
  js_console_log       : console.log/warn/error/info
  js_any_type          : TypeScript 'any' type (TS only)
  js_empty_arrow       : empty arrow function body
  js_double_equals     : loose equality (== instead of ===)
  js_god_function      : function exceeding size or complexity threshold
  js_dead_code         : unreachable statement after return/throw/break
  js_callback_hell     : nesting depth > GOD_DEPTH_THRESHOLD
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from slop_detector.ast_index import source_lines
from slop_detector.diagnostic_bands import classify_deficit
from slop_detector.finding_identity import bind_lines, read_source
from slop_detector.languages.code_view import code_lines
from slop_detector.languages.js_semantic import hollow_channel
from slop_detector.masking import FrameworkMasker
from slop_detector.models import MaskedIssue

logger = logging.getLogger(__name__)

# What the regex fallback cannot measure (tree-sitter AST only): it reports
# no god functions, no dead code and no cyclomatic complexity.
REGEX_FALLBACK_NOT_MEASURED: Tuple[str, ...] = ("js_dead_code", "js_god_function", "max_complexity")

# ------------------------------------------------------------------
# Tree-sitter availability (optional dependency)
# ------------------------------------------------------------------

_TS_AVAILABLE = False
_JS_LANG = None
_TS_LANG = None
_TSX_LANG = None

try:
    import tree_sitter_javascript as _tsjs
    import tree_sitter_typescript as _tsts
    from tree_sitter import Language

    _JS_LANG = Language(_tsjs.language())
    _TS_LANG = Language(_tsts.language_typescript())
    _TSX_LANG = Language(_tsts.language_tsx())
    _TS_AVAILABLE = True
except ImportError:  # pragma: no cover
    import logging as _logging

    _logging.getLogger(__name__).debug(
        "tree-sitter unavailable - JavaScript analysis will use regex fallback"
    )

# ------------------------------------------------------------------
# Thresholds
# ------------------------------------------------------------------

GOD_FUNCTION_LINES = 50  # lines in a single function
GOD_FUNCTION_COMPLEXITY = 10  # cyclomatic complexity
GOD_DEPTH_THRESHOLD = 4  # nesting depth for callback hell

# AST node types that contribute +1 to cyclomatic complexity
_COMPLEXITY_BRANCH_TYPES = frozenset(
    {
        "if_statement",
        "while_statement",
        "do_statement",
        "for_statement",
        "for_in_statement",
        "catch_clause",
        "switch_case",
        "ternary_expression",
    }
)

# Logical operators also add branches
_LOGICAL_OPS = frozenset({"&&", "||", "??"})

# Function node types in tree-sitter JS/TS grammar
_FUNCTION_NODE_TYPES = frozenset(
    {
        "function_declaration",
        "function_expression",
        "arrow_function",
        "method_definition",
        "generator_function_declaration",
        "generator_function",
    }
)

# Statement types that make subsequent code unreachable
_TERMINAL_STATEMENTS = frozenset(
    {
        "return_statement",
        "throw_statement",
        "break_statement",
        "continue_statement",
    }
)

# ------------------------------------------------------------------
# Data classes
# ------------------------------------------------------------------


@dataclass
class JSIssue:
    """A detected issue in a JS/TS file."""

    pattern_id: str
    severity: str  # critical | high | medium | low
    line: int
    column: int
    message: str
    suggestion: Optional[str] = None
    fingerprint: Optional[str] = None
    locator: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pattern_id": self.pattern_id,
            "severity": self.severity,
            "line": self.line,
            "column": self.column,
            "message": self.message,
            "suggestion": self.suggestion,
            "fingerprint": self.fingerprint,
            "locator": self.locator,
        }


@dataclass
class FunctionMetrics:
    """Per-function AST metrics."""

    name: str
    start_line: int
    end_line: int
    line_count: int
    complexity: int
    max_depth: int
    is_god_function: bool


@dataclass
class JSFileAnalysis:
    """Analysis result for a JS/TS file."""

    file_path: str
    language: str  # "javascript" | "typescript"
    total_lines: int
    code_lines: int
    comment_lines: int
    blank_lines: int
    ldr_equivalent: float
    issues: List[JSIssue] = field(default_factory=list)

    # Core metrics
    console_log_count: int = 0
    var_usage_count: int = 0
    any_type_count: int = 0
    double_equals_count: int = 0
    empty_arrow_count: int = 0
    max_nesting_depth: int = 0
    masked_issues: List[MaskedIssue] = field(default_factory=list)

    # v2.8.0: AST-derived metrics
    function_metrics: List[FunctionMetrics] = field(default_factory=list)
    max_complexity: int = 0
    god_function_count: int = 0
    dead_code_count: int = 0
    ast_mode: bool = False  # True if tree-sitter AST was used

    # Slop score (0-100, lower is better)
    slop_score: float = 0.0
    status: str = "clean"  # clean | suspicious | critical_deficit
    # SHA-256 of the bytes this result was computed from (finding_identity.read_source)
    source_sha256: str = ""
    content_origin: str = ""
    # 3.21 hollow channel (js_semantic): review candidates, never in `issues` or the score
    semantic_findings: List[Any] = field(default_factory=list)
    semantic_coverage: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_path": self.file_path,
            "language": self.language,
            "total_lines": self.total_lines,
            "code_lines": self.code_lines,
            "comment_lines": self.comment_lines,
            "blank_lines": self.blank_lines,
            "ldr_equivalent": self.ldr_equivalent,
            "console_log_count": self.console_log_count,
            "var_usage_count": self.var_usage_count,
            "any_type_count": self.any_type_count,
            "double_equals_count": self.double_equals_count,
            "empty_arrow_count": self.empty_arrow_count,
            "max_nesting_depth": self.max_nesting_depth,
            "masked_issues": [item.to_dict() for item in self.masked_issues],
            "max_complexity": self.max_complexity,
            "god_function_count": self.god_function_count,
            "dead_code_count": self.dead_code_count,
            "ast_mode": self.ast_mode,
            "slop_score": self.slop_score,
            "status": self.status,
            "issues": [i.to_dict() for i in self.issues],
            "source_sha256": self.source_sha256,
            "content_origin": self.content_origin,
            "function_metrics": [
                {
                    "name": f.name,
                    "start_line": f.start_line,
                    "end_line": f.end_line,
                    "line_count": f.line_count,
                    "complexity": f.complexity,
                    "max_depth": f.max_depth,
                    "is_god_function": f.is_god_function,
                }
                for f in self.function_metrics
            ],
            "semantic_findings": [f.to_dict() for f in self.semantic_findings],
            "semantic_coverage": dict(self.semantic_coverage),
        }


# ------------------------------------------------------------------
# Regex fallback patterns (used when tree-sitter unavailable)
# ------------------------------------------------------------------

_RE_SINGLE_COMMENT = re.compile(r"^\s*//")
_RE_BLANK = re.compile(r"^\s*$")
_RE_VAR = re.compile(r"\bvar\s+\w")
_RE_CONSOLE_LOG = re.compile(r"\bconsole\.(log|warn|error|info)\s*\(")
_RE_ANY_TYPE = re.compile(r":\s*any\b")
_RE_EMPTY_ARROW = re.compile(r"=>\s*\{\s*\}")
_RE_DOUBLE_EQUALS = re.compile(r"(?<![=!<>])==(?!=)")

# One fix text per rule, whichever parser (tree-sitter or the regex fallback)
# found the issue.
_JS_FIX = {
    "js_var_usage": "Replace var with let (mutable) or const (immutable)",
    "js_console_log": "Remove debug logs or use a proper logging library",
    "js_any_type": "Use a specific type or 'unknown' with type guards",
    "js_empty_arrow": "Implement the function body or remove it",
    "js_double_equals": "Replace == with ===",
    "js_callback_hell": "Refactor to async/await or flatten promise chains",
}
_RE_CONTROL_BLOCK_OPEN = re.compile(
    r"^\s*(?:if|else(?:\s+if)?|for|while|switch|try|catch|finally|do)\b[^{]*\{\s*$"
)
_RE_FUNCTION_BLOCK_OPEN = re.compile(
    r"(?:\bfunction\b[^{]*\{\s*$|=>\s*\{\s*$|^\s*(?!(?:if|else|for|while|switch|catch|try|finally|do)\b)(?:async\s+)?[A-Za-z_$][\w$]*\s*\([^)]*\)\s*\{\s*$)"
)
_RE_LEADING_CLOSES = re.compile(r"^\s*(\}+)")


# ------------------------------------------------------------------
# AST helpers
# ------------------------------------------------------------------


def _node_complexity(node: Any) -> int:
    """Recursively compute cyclomatic complexity additions within a node."""
    count = 0
    if node.type in _COMPLEXITY_BRANCH_TYPES:
        count += 1
    if node.type == "binary_expression":
        for child in node.children:
            if child.type in _LOGICAL_OPS:
                count += 1
    for child in node.children:
        count += _node_complexity(child)
    return count


def _node_max_depth(node: Any, current: int = 0) -> int:
    """Compute maximum scope nesting depth within a node."""
    if node.type == "statement_block":
        current += 1
    mx = current
    for child in node.children:
        mx = max(mx, _node_max_depth(child, current))
    return mx


def _regex_structural_open_count(line: str) -> int:
    """Approximate control-flow / callback nesting without counting literal braces."""
    stripped = line.strip()
    if not stripped or "{" not in stripped:
        return 0
    open_count = 0
    if _RE_CONTROL_BLOCK_OPEN.search(stripped):
        open_count += stripped.count("{")
    if _RE_FUNCTION_BLOCK_OPEN.search(stripped) and "=> (" not in stripped:
        open_count += stripped.count("{")
    return open_count


def _regex_leading_close_count(line: str) -> int:
    """Count block-closing braces that begin a line, ignoring inline object literals."""
    match = _RE_LEADING_CLOSES.match(line)
    return len(match.group(1)) if match else 0


def _find_dead_code(node: Any) -> List[Tuple[int, int]]:
    """
    Find unreachable statements (statements following a terminal statement
    within the same statement_block).

    Returns list of (row, col) for each dead statement.
    """
    dead = []
    if node.type == "statement_block":
        children = [c for c in node.children if c.is_named]
        found_terminal = False
        for child in children:
            if found_terminal and child.type not in ("comment",):
                dead.append((child.start_point[0] + 1, child.start_point[1]))
            if child.type in _TERMINAL_STATEMENTS:
                found_terminal = True
    for child in node.children:
        dead.extend(_find_dead_code(child))
    return dead


def _function_name(fn_node: Any) -> str:
    """The function's own name, or the variable it is assigned to
    (`const run = () => {}`); "(anonymous)" when the tree names neither."""
    name_node = fn_node.child_by_field_name("name")
    parent = fn_node.parent
    if name_node is None and parent is not None and parent.type == "variable_declarator":
        declared = parent.child_by_field_name("name")
        if declared is not None and declared.type == "identifier":
            name_node = declared
    return name_node.text.decode("utf-8", errors="replace") if name_node else "(anonymous)"


def _collect_functions(node: Any, depth: int = 0) -> List[Any]:
    """Collect all function nodes from AST, excluding nested (counted separately)."""
    fns = []
    if node.type in _FUNCTION_NODE_TYPES:
        fns.append(node)
        # Still recurse to find nested functions
    for child in node.children:
        fns.extend(_collect_functions(child, depth + 1))
    return fns


# ------------------------------------------------------------------
# Main analyzer
# ------------------------------------------------------------------


class JSAnalyzer:
    """
    Analyzes JavaScript/TypeScript files for slop indicators.

    v2.8.0: Tree-sitter AST primary mode with regex fallback.
    AST mode provides: exact function boundaries, cyclomatic complexity,
    god function detection, and dead code analysis.
    """

    SEVERITY_WEIGHTS = {
        "critical": 10.0,
        "high": 5.0,
        "medium": 2.0,
        "low": 1.0,
    }

    def __init__(self, hollow_enabled: bool = False) -> None:
        # advanced.js_hollow_enabled (3.21, opt-in): off is the 3.20 output, no channel.
        self.hollow_enabled = hollow_enabled

    def _hollow(self, root: Any, file_path: str, content: str):
        if not self.hollow_enabled:
            return [], {}
        return hollow_channel(root, file_path, content)

    def analyze(self, file_path: str) -> JSFileAnalysis:
        path = Path(file_path)
        content, digest = read_source(file_path)
        is_ts = path.suffix.lower() in {".ts", ".tsx"}
        is_tsx = path.suffix.lower() == ".tsx"
        language = "typescript" if is_ts else "javascript"

        if _TS_AVAILABLE:
            return bind_lines(
                self._analyze_ast(file_path, content, language, is_ts, is_tsx), content, digest
            )
        return bind_lines(self._analyze_regex(file_path, content, language, is_ts), content, digest)

    @staticmethod
    def _recount_visible_issues(issues: List[JSIssue]) -> Dict[str, int]:
        return {
            "console": sum(1 for issue in issues if issue.pattern_id == "js_console_log"),
            "var": sum(1 for issue in issues if issue.pattern_id == "js_var_usage"),
            "any": sum(1 for issue in issues if issue.pattern_id == "js_any_type"),
            "double_eq": sum(1 for issue in issues if issue.pattern_id == "js_double_equals"),
            "empty_arrow": sum(1 for issue in issues if issue.pattern_id == "js_empty_arrow"),
        }

    # ------------------------------------------------------------------
    # AST mode
    # ------------------------------------------------------------------

    def _analyze_ast(
        self, file_path: str, content: str, language: str, is_ts: bool, is_tsx: bool
    ) -> JSFileAnalysis:
        """Full AST analysis using tree-sitter."""
        from tree_sitter import Parser as TSParser

        lang = _TSX_LANG if is_tsx else (_TS_LANG if is_ts else _JS_LANG)
        root = TSParser(lang).parse(content.encode("utf-8", errors="replace")).root_node

        lines = source_lines(content)
        total = len(lines)
        blank_lines_set, comment_lines_set = self._classify_lines(root, lines)
        code_lines = sum(
            1 for i in range(total) if i not in blank_lines_set and i not in comment_lines_set
        )

        issues: List[JSIssue] = []
        counts = self._walk_inline_patterns(root, is_ts, issues)
        fn_metrics, fn_issues, god_count, max_complexity, max_depth = (
            self._collect_function_metrics(root)
        )
        issues.extend(fn_issues)
        issues.extend(self._detect_dead_code_issues(root))
        issues, masked_issues = FrameworkMasker.apply_js_masking(file_path, content, issues)
        counts = self._recount_visible_issues(issues)

        ldr_equiv = round(code_lines / max(total, 1), 4)
        pattern_penalty = min(sum(self.SEVERITY_WEIGHTS.get(i.severity, 1.0) for i in issues), 50.0)
        slop_score = round(min(max(0.0, (0.70 - ldr_equiv) * 50) + pattern_penalty, 100.0), 2)
        status = classify_deficit(slop_score).value
        semantic_findings, semantic_coverage = self._hollow(root, file_path, content)

        return JSFileAnalysis(
            file_path=file_path,
            language=language,
            total_lines=total,
            code_lines=code_lines,
            comment_lines=len(comment_lines_set),
            blank_lines=len(blank_lines_set),
            ldr_equivalent=ldr_equiv,
            issues=issues,
            console_log_count=counts["console"],
            var_usage_count=counts["var"],
            any_type_count=counts["any"],
            double_equals_count=counts["double_eq"],
            empty_arrow_count=counts["empty_arrow"],
            max_nesting_depth=max_depth,
            masked_issues=masked_issues,
            function_metrics=fn_metrics,
            max_complexity=max_complexity,
            god_function_count=god_count,
            dead_code_count=len([i for i in issues if i.pattern_id == "js_dead_code"]),
            ast_mode=True,
            slop_score=slop_score,
            status=status,
            semantic_findings=semantic_findings,
            semantic_coverage=semantic_coverage,
        )

    def _classify_lines(self, root: Any, lines: list) -> tuple:
        """Return (blank_lines_set, comment_lines_set) from AST."""
        blank_lines_set: set = {i for i, ln in enumerate(lines) if not ln.strip()}
        comment_lines_set: set = set()

        def _collect(node: Any) -> None:
            if node.type in ("comment", "block_comment"):
                for row in range(node.start_point[0], node.end_point[0] + 1):
                    comment_lines_set.add(row)
            for child in node.children:
                _collect(child)

        _collect(root)
        return blank_lines_set, comment_lines_set

    def _walk_inline_patterns(self, root: Any, is_ts: bool, issues: List[JSIssue]) -> dict:
        """Walk AST and collect inline pattern issues (var, console, any, ==, empty arrow)."""
        counts = {"console": 0, "var": 0, "any": 0, "double_eq": 0, "empty_arrow": 0}

        def _walk(node: Any) -> None:
            row, col = node.start_point[0] + 1, node.start_point[1]
            if node.type == "variable_declaration":
                text = (node.text or b"").decode("utf-8", errors="replace")
                if text.startswith("var "):
                    counts["var"] += 1
                    issues.append(
                        JSIssue(
                            "js_var_usage",
                            "medium",
                            row,
                            col,
                            "var declaration - use let or const",
                            _JS_FIX["js_var_usage"],
                        )
                    )
            elif node.type == "call_expression":
                fn = node.child_by_field_name("function")
                if fn and fn.type == "member_expression":
                    obj, prop = fn.child_by_field_name("object"), fn.child_by_field_name("property")
                    if (
                        obj
                        and obj.text == b"console"
                        and prop
                        and prop.text in (b"log", b"warn", b"error", b"info")
                    ):
                        counts["console"] += 1
                        issues.append(
                            JSIssue(
                                "js_console_log",
                                "low",
                                row,
                                col,
                                f"console.{prop.text.decode()} in production code",
                                _JS_FIX["js_console_log"],
                            )
                        )
            elif is_ts and node.type == "type_annotation":
                text = (node.text or b"").decode("utf-8", errors="replace")
                if ": any" in text or ":any" in text:
                    counts["any"] += 1
                    issues.append(
                        JSIssue(
                            "js_any_type",
                            "high",
                            row,
                            col,
                            "TypeScript 'any' type disables type safety",
                            _JS_FIX["js_any_type"],
                        )
                    )
            elif node.type == "arrow_function":
                body = node.child_by_field_name("body")
                if (
                    body
                    and body.type == "statement_block"
                    and not [c for c in body.children if c.is_named]
                ):
                    counts["empty_arrow"] += 1
                    issues.append(
                        JSIssue(
                            "js_empty_arrow",
                            "medium",
                            row,
                            col,
                            "Empty arrow function - placeholder not implemented",
                            _JS_FIX["js_empty_arrow"],
                        )
                    )
            elif node.type == "binary_expression":
                op = node.child_by_field_name("operator")
                if op and op.type == "==":
                    counts["double_eq"] += 1
                    issues.append(
                        JSIssue(
                            "js_double_equals",
                            "medium",
                            row,
                            op.start_point[1],
                            "Loose equality (==) - use strict === instead",
                            _JS_FIX["js_double_equals"],
                        )
                    )
            for child in node.children:
                _walk(child)

        _walk(root)
        return counts

    def _collect_function_metrics(self, root: Any) -> tuple:
        """Return (metrics, god_issues, god_count, max_complexity, max_depth)."""
        metrics: List[FunctionMetrics] = []
        god_issues: List[JSIssue] = []
        god_count = 0
        max_complexity = 0
        max_depth = 0
        deepest = (1, 0)  # where the maximum depth is first reached

        for fn_node in _collect_functions(root):
            fn_name = _function_name(fn_node)
            fn_start = fn_node.start_point[0] + 1
            fn_end = fn_node.end_point[0] + 1
            fn_lines = fn_end - fn_start + 1
            complexity = 1 + _node_complexity(fn_node)
            depth = _node_max_depth(fn_node)
            is_god = fn_lines > GOD_FUNCTION_LINES or complexity > GOD_FUNCTION_COMPLEXITY

            if is_god:
                god_count += 1
                god_issues.append(
                    JSIssue(
                        "js_god_function",
                        "high",
                        fn_start,
                        fn_node.start_point[1],
                        f"God function '{fn_name}': {fn_lines} lines, complexity={complexity}",
                        "Break into smaller single-responsibility functions",
                    )
                )
            max_complexity = max(max_complexity, complexity)
            if depth > max_depth:
                deepest = (fn_start, fn_node.start_point[1])
            max_depth = max(max_depth, depth)
            metrics.append(
                FunctionMetrics(fn_name, fn_start, fn_end, fn_lines, complexity, depth, is_god)
            )

        if max_depth > GOD_DEPTH_THRESHOLD:
            god_issues.append(
                JSIssue(
                    "js_callback_hell",
                    "high",
                    deepest[0],
                    deepest[1],
                    f"Max nesting depth {max_depth} - callback hell risk",
                    _JS_FIX["js_callback_hell"],
                )
            )
        return metrics, god_issues, god_count, max_complexity, max_depth

    def _detect_dead_code_issues(self, root: Any) -> List[JSIssue]:
        """Return dead code issues from AST."""
        return [
            JSIssue(
                "js_dead_code",
                "medium",
                row,
                col,
                "Unreachable code after return/throw/break",
                "Remove dead code",
            )
            for row, col in _find_dead_code(root)
        ]

    # ------------------------------------------------------------------
    # Regex fallback mode
    # ------------------------------------------------------------------

    def _analyze_regex(
        self, file_path: str, content: str, language: str, is_ts: bool
    ) -> JSFileAnalysis:
        """Regex-based fallback when tree-sitter is unavailable."""
        lines = source_lines(content)
        total = len(lines)
        blank = 0
        comment = 0
        code = 0
        depth = 0
        max_depth = 0
        deepest_line = 1  # the first line at the maximum counted depth
        issues: List[JSIssue] = []
        in_block_comment = False
        # Rules judge code: string and comment text is blanked (code_view).
        view = code_lines(content, "js")

        for i, line in enumerate(lines, start=1):
            if "/*" in line:
                in_block_comment = True
            if "*/" in line:
                in_block_comment = False
                comment += 1
                continue
            if in_block_comment:
                comment += 1
                continue
            if _RE_BLANK.match(line):
                blank += 1
                continue
            if _RE_SINGLE_COMMENT.match(line):
                comment += 1
                continue

            code += 1
            depth = max(0, depth - _regex_leading_close_count(line))
            depth += _regex_structural_open_count(line)
            if depth > max_depth:
                deepest_line = i
            max_depth = max(max_depth, depth)

            text = view[i - 1]
            mv = _RE_VAR.search(text)
            if mv:
                issues.append(
                    JSIssue(
                        "js_var_usage",
                        "medium",
                        i,
                        mv.start(),
                        "var declaration - use let or const",
                        _JS_FIX["js_var_usage"],
                    )
                )
            m = _RE_CONSOLE_LOG.search(text)
            if m:
                issues.append(
                    JSIssue(
                        "js_console_log",
                        "low",
                        i,
                        m.start(),
                        f"console.{m.group(1)} in production code",
                        _JS_FIX["js_console_log"],
                    )
                )
            if is_ts:
                m2 = _RE_ANY_TYPE.search(text)
                if m2:
                    issues.append(
                        JSIssue(
                            "js_any_type",
                            "high",
                            i,
                            m2.start(),
                            "TypeScript 'any' type disables type safety",
                            _JS_FIX["js_any_type"],
                        )
                    )
            m3 = _RE_EMPTY_ARROW.search(text)
            if m3:
                issues.append(
                    JSIssue(
                        "js_empty_arrow",
                        "medium",
                        i,
                        m3.start(),
                        "Empty arrow function - placeholder",
                        _JS_FIX["js_empty_arrow"],
                    )
                )
            m4 = _RE_DOUBLE_EQUALS.search(text)
            if m4:
                issues.append(
                    JSIssue(
                        "js_double_equals",
                        "medium",
                        i,
                        m4.start(),
                        "Loose equality (==)",
                        _JS_FIX["js_double_equals"],
                    )
                )

        if max_depth > GOD_DEPTH_THRESHOLD:
            issues.append(
                JSIssue(
                    "js_callback_hell",
                    "high",
                    deepest_line,
                    0,
                    f"Max nesting depth {max_depth} - callback hell risk",
                    _JS_FIX["js_callback_hell"],
                )
            )

        issues, masked_issues = FrameworkMasker.apply_js_masking(file_path, content, issues)
        counts = self._recount_visible_issues(issues)

        ldr_equiv = round(code / max(total, 1), 4)
        pattern_penalty = min(sum(self.SEVERITY_WEIGHTS.get(i.severity, 1.0) for i in issues), 50.0)
        ldr_deficit = max(0.0, (0.70 - ldr_equiv) * 50)
        slop_score = round(min(ldr_deficit + pattern_penalty, 100.0), 2)
        status = classify_deficit(slop_score).value

        return JSFileAnalysis(
            file_path=file_path,
            language=language,
            total_lines=total,
            code_lines=code,
            comment_lines=comment,
            blank_lines=blank,
            ldr_equivalent=ldr_equiv,
            issues=issues,
            console_log_count=counts["console"],
            var_usage_count=counts["var"],
            any_type_count=counts["any"],
            double_equals_count=counts["double_eq"],
            empty_arrow_count=counts["empty_arrow"],
            max_nesting_depth=max_depth,
            masked_issues=masked_issues,
            ast_mode=False,
            slop_score=slop_score,
            status=status,
            semantic_coverage=self._hollow(None, file_path, content)[1],
        )

    def analyze_directory(
        self,
        directory: str,
        extensions: tuple = (".js", ".jsx", ".ts", ".tsx"),
        exclude_dirs: tuple = ("node_modules", ".git", "dist", "build", ".venv"),
    ) -> List[JSFileAnalysis]:
        """Analyze all JS/TS files in a directory."""
        root = Path(directory)
        results = []
        for path in root.rglob("*"):
            if path.suffix.lower() not in extensions:
                continue
            if any(part in exclude_dirs for part in path.parts):
                continue
            try:
                results.append(self.analyze(str(path)))
            except Exception as e:
                logger.debug("JS analysis failed for %s: %s", path, e)
        return results
