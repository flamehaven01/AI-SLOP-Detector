"""
Go Analyzer

With the [go] extra (tree-sitter-go, Python 3.10+) a file is read from its
syntax tree (languages.go_ast, since 3.23.2); without it, or for a file the
parser reports a syntax error in, the regex reader of 3.23.1 reads it and the
result says why (fallback_reason).
Detects AI slop patterns in .go files.

Metrics:
  ldr_equivalent      : logic lines / total lines
  god_function_count  : functions exceeding GOD_FUNCTION_LINES
  empty_func_count    : empty function bodies (stub pattern)
  panic_count         : panic() calls (error-handling evasion)
  fmt_print_count     : fmt.Println/Printf debug prints
  ignored_error_count : `_ = expr` error suppression

Patterns detected:
  go_empty_func     : empty function body (stub)
  go_panic          : panic() used as primary error path
  go_fmt_print      : debug print via fmt.Println/Printf/Print
  go_ignored_error  : blank-identifier error suppression (_ = err)
  go_todo_comment   : TODO / FIXME / HACK comment
  go_god_function   : function exceeding size threshold
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from slop_detector.ast_index import source_lines
from slop_detector.diagnostic_bands import classify_deficit
from slop_detector.finding_identity import bind_lines, read_source
from slop_detector.languages import go_ast
from slop_detector.languages.code_view import views
from slop_detector.languages.go_ast import ast_rules

logger = logging.getLogger(__name__)

# The regex reader reports every Go rule too (its reading is narrower: see
# go_ast), so a fallback leaves no rule unmeasured.
REGEX_FALLBACK_NOT_MEASURED: tuple = ()
_TS_AVAILABLE = go_ast.AVAILABLE

# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------

GOD_FUNCTION_LINES = 60
PANIC_SEVERITY_THRESHOLD = 3  # panics >= this → critical

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

_RE_BLANK = re.compile(r"^\s*$")
_RE_FUNC_START = re.compile(r"^\s*func\s+(\([^)]*\)\s+)?(\w+)\s*\(")
_RE_EMPTY_FUNC = re.compile(r"^\s*func\s+[^{]+\{\s*\}")
_RE_FMT_PRINT = re.compile(r"\bfmt\.(Print|Println|Printf|Fprintf|Fprintln)\s*\(")
_RE_PANIC = re.compile(r"\bpanic\s*\(")
_RE_IGNORED_ERR = re.compile(r"\b_\s*=\s*\w")
_RE_TODO = re.compile(r"//\s*(TODO|FIXME|HACK|XXX)\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class GoIssue:
    """A detected issue in a Go file."""

    pattern_id: str
    severity: str  # critical | high | medium | low
    line: int
    message: str
    suggestion: Optional[str] = None
    fingerprint: Optional[str] = None
    locator: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pattern_id": self.pattern_id,
            "severity": self.severity,
            "line": self.line,
            "message": self.message,
            "suggestion": self.suggestion,
            "fingerprint": self.fingerprint,
            "locator": self.locator,
        }


@dataclass
class GoFileAnalysis:
    """Analysis result for a .go file."""

    file_path: str
    total_lines: int
    code_lines: int
    comment_lines: int
    blank_lines: int
    ldr_equivalent: float
    issues: List[GoIssue] = field(default_factory=list)

    # Metric counters
    god_function_count: int = 0
    empty_func_count: int = 0
    panic_count: int = 0
    fmt_print_count: int = 0
    ignored_error_count: int = 0
    max_function_lines: int = 0

    ast_mode: bool = False
    # why the regex reader read the file: parser_unavailable | syntax_error (None: AST)
    fallback_reason: Optional[str] = None
    slop_score: float = 0.0
    status: str = "clean"  # clean | suspicious | critical_deficit
    # SHA-256 of the bytes this result was computed from (finding_identity.read_source)
    source_sha256: str = ""
    content_origin: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_path": self.file_path,
            "total_lines": self.total_lines,
            "code_lines": self.code_lines,
            "comment_lines": self.comment_lines,
            "blank_lines": self.blank_lines,
            "ldr_equivalent": round(self.ldr_equivalent, 4),
            "god_function_count": self.god_function_count,
            "empty_func_count": self.empty_func_count,
            "panic_count": self.panic_count,
            "fmt_print_count": self.fmt_print_count,
            "ignored_error_count": self.ignored_error_count,
            "max_function_lines": self.max_function_lines,
            "ast_mode": self.ast_mode,
            "fallback_reason": self.fallback_reason,
            "slop_score": round(self.slop_score, 2),
            "status": self.status,
            "issues": [i.to_dict() for i in self.issues],
            "source_sha256": self.source_sha256,
            "content_origin": self.content_origin,
        }


# ---------------------------------------------------------------------------
# Shared by both readers
# ---------------------------------------------------------------------------

# the order of a line's issues (both readers report a line's rules in this order)
_RULE_ORDER = {
    "go_todo_comment": 0,
    "go_empty_func": 1,
    "go_god_function": 2,
    "go_fmt_print": 3,
    "go_panic": 4,
    "go_ignored_error": 5,
}
# rule id -> severities, the default first; a panic escalates (from the third panic
# line of a file on, critical)
RULE_SEVERITIES = {
    "go_todo_comment": ("low",),
    "go_empty_func": ("high",),
    "go_god_function": ("high",),
    "go_fmt_print": ("medium",),
    "go_panic": ("medium", "critical"),
    "go_ignored_error": ("high",),
}
_MESSAGES = {
    "go_empty_func": (
        "Empty function body - likely a stub",
        "Implement the function body, or remove the function if nothing needs it",
    ),
    "go_fmt_print": (
        "Print to standard output - review whether it is leftover debug output",
        "Remove a debug print, or write through a logger or an explicit writer",
    ),
    "go_panic": ("panic() used - prefer returning errors", "Return an error value instead"),
    "go_ignored_error": (
        "A call result is explicitly discarded with the blank identifier; whether the "
        "discarded value is an error is not established by syntax-only analysis",
        "If the value is an error, handle or return it",
    ),
}


def _line_class(raw: str, text: str, note: str, in_block_comment: bool) -> str:
    """blank, comment or code: the code view (strings and comments blanked) and the
    comment view of one line (code_view.views)."""
    if _RE_BLANK.match(raw):
        return "comment" if in_block_comment else "blank"
    if not text.strip() and note.strip():
        return "comment"
    return "code"


def _todo_issue(line: int, raw: str) -> GoIssue:
    return GoIssue(
        "go_todo_comment",
        RULE_SEVERITIES["go_todo_comment"][0],
        line,
        f"Unresolved marker: {raw.strip()}",
        "Resolve the marker or track it in an issue",
    )


def _god_issue(line: int, length: int) -> GoIssue:
    return GoIssue(
        "go_god_function",
        RULE_SEVERITIES["go_god_function"][0],
        line,
        f"Function is {length} lines (threshold {GOD_FUNCTION_LINES})",
        "Break into smaller functions",
    )


# The regex reader reports by text match: `{}` may be a struct{} in a signature,
# `_ = x` need not be a call, `fmt.Fprintf(w, ...)` need not write to stdout and
# `panic(` need not be the built-in. Its messages say only that.
_TEXT_MESSAGES = {
    **_MESSAGES,
    "go_empty_func": (
        "Text match (no syntax tree): a func line with `{}`; an empty body is not "
        "established (`{}` can be a struct{} or interface{} type in the signature)",
        _MESSAGES["go_empty_func"][1],
    ),
    "go_fmt_print": (
        "Text match (no syntax tree): a fmt print call; whether it writes to standard "
        "output is not established",
        _MESSAGES["go_fmt_print"][1],
    ),
    "go_panic": (
        "Text match (no syntax tree): `panic(`; whether it is the built-in panic is "
        "not established",
        _MESSAGES["go_panic"][1],
    ),
    "go_ignored_error": (
        "Text match (no syntax tree): an assignment to the blank identifier; whether "
        "a call result or an error is discarded is not established",
        _MESSAGES["go_ignored_error"][1],
    ),
}


def _rule_issue(rule: str, line: int, panics: int, messages: Dict = _MESSAGES) -> GoIssue:
    """The issue of a rule at a line; `panics` is the panic line's order in the
    file (from the third on, critical: the severity depends on that order)."""
    severities = RULE_SEVERITIES[rule]
    escalated = rule == "go_panic" and panics >= PANIC_SEVERITY_THRESHOLD
    return GoIssue(rule, severities[-1] if escalated else severities[0], line, *messages[rule])


# ---------------------------------------------------------------------------
# Analyzer
# ---------------------------------------------------------------------------


class GoAnalyzer:
    """Analyzes .go files for AI-slop patterns."""

    def analyze(self, file_path: str) -> GoFileAnalysis:
        """Analyze a single .go file and return GoFileAnalysis."""
        try:
            content, digest = read_source(file_path)
        except OSError as exc:
            logger.error(f"Cannot read {file_path}: {exc}")
            return GoFileAnalysis(
                file_path=file_path,
                total_lines=0,
                code_lines=0,
                comment_lines=0,
                blank_lines=0,
                ldr_equivalent=0.0,
            )

        if _TS_AVAILABLE:
            data = content.encode("utf-8", errors="replace")
            root = go_ast.parse(data)
            if root is not None:
                return bind_lines(
                    self._analyze_ast(file_path, content, root, data), content, digest
                )
            reason = "syntax_error"
        else:
            reason = "parser_unavailable"
        result = self._analyze_regex(file_path, content)
        result.fallback_reason = reason
        return bind_lines(result, content, digest)

    # ------------------------------------------------------------------
    # Syntax tree analysis ([go] extra)
    # ------------------------------------------------------------------

    def _analyze_ast(self, file_path: str, content: str, root: Any, data: bytes) -> GoFileAnalysis:
        lines = source_lines(content)
        view, notes, ends_in_comment = views(content, "go")
        blank = comment = 0
        issues: List[GoIssue] = []
        for i, raw in enumerate(lines, start=1):
            kind = _line_class(raw, view[i - 1], notes[i - 1], ends_in_comment[i - 1])
            blank += kind == "blank"
            comment += kind == "comment"
            if kind == "comment" and _RE_TODO.search(notes[i - 1]):
                issues.append(_todo_issue(i, raw))
        hits, functions = ast_rules(root, data)
        panics = 0
        for rule, line in sorted(hits, key=lambda hit: (hit[1], _RULE_ORDER[hit[0]])):
            panics += rule == "go_panic"
            issues.append(_rule_issue(rule, line, panics))
        god = [(start, span) for start, span in functions if span > GOD_FUNCTION_LINES]
        issues.extend(_god_issue(start, span) for start, span in god)
        issues.sort(key=lambda issue: (issue.line, _RULE_ORDER[issue.pattern_id]))
        count = {rule: sum(1 for i in issues if i.pattern_id == rule) for rule in _RULE_ORDER}
        total = len(lines)
        code = total - blank - comment
        ldr = code / total if total > 0 else 0.0
        slop_score = self._calc_slop_score(
            ldr,
            count["go_empty_func"],
            count["go_panic"],
            count["go_fmt_print"],
            count["go_ignored_error"],
            len(god),
            total,
        )
        return GoFileAnalysis(
            file_path=file_path,
            total_lines=total,
            code_lines=code,
            comment_lines=comment,
            blank_lines=blank,
            ldr_equivalent=ldr,
            issues=issues,
            god_function_count=len(god),
            empty_func_count=count["go_empty_func"],
            panic_count=count["go_panic"],
            fmt_print_count=count["go_fmt_print"],
            ignored_error_count=count["go_ignored_error"],
            max_function_lines=max((span for _, span in functions), default=0),
            ast_mode=True,
            slop_score=slop_score,
            status=classify_deficit(slop_score).value,
        )

    # ------------------------------------------------------------------
    # Regex analysis (always available)
    # ------------------------------------------------------------------

    def _analyze_regex(self, file_path: str, content: str) -> GoFileAnalysis:
        lines = source_lines(content)
        total = len(lines)
        blank = comment = 0
        issues: List[GoIssue] = []

        # Counters
        empty_func = panic = fmt_print = ignored_err = 0

        # Function-boundary tracking
        func_start_line: Optional[int] = None
        brace_depth = 0
        func_lines_list: List[int] = []

        # Lines are read through code_view: the code view (string and comment text
        # blanked) for code rules, empty functions and function bounds; the comment
        # view (only comment text) for comment lines and TODO markers. Text in a
        # string is neither code nor a comment.
        view, notes, ends_in_comment = views(content, "go")

        for i, raw in enumerate(lines, start=1):
            line = raw
            text, note = view[i - 1], notes[i - 1]

            kind = _line_class(line, text, note, ends_in_comment[i - 1])
            if kind == "blank":
                blank += 1
                continue
            if kind == "comment":
                comment += 1
                # TODO/FIXME in a comment (a blank line has no comment text)
                if _RE_TODO.search(note):
                    issues.append(_todo_issue(i, line))
                continue

            # Single-line empty func: func foo() {}
            if _RE_EMPTY_FUNC.match(text):
                empty_func += 1
                issues.append(_rule_issue("go_empty_func", i, 0, _TEXT_MESSAGES))

            # Function start for multi-line tracking
            if _RE_FUNC_START.match(text) and "{" in text and not _RE_EMPTY_FUNC.match(text):
                func_start_line = i
                brace_depth = text.count("{") - text.count("}")

            elif func_start_line is not None:
                brace_depth += text.count("{") - text.count("}")
                if brace_depth <= 0:
                    func_len = i - func_start_line + 1
                    func_lines_list.append(func_len)
                    if func_len > GOD_FUNCTION_LINES:
                        issues.append(_god_issue(func_start_line, func_len))
                    func_start_line = None
                    brace_depth = 0

            # Pattern checks on code lines
            if _RE_FMT_PRINT.search(text):
                fmt_print += 1
                issues.append(_rule_issue("go_fmt_print", i, 0, _TEXT_MESSAGES))

            if _RE_PANIC.search(text):
                panic += 1
                issues.append(_rule_issue("go_panic", i, panic, _TEXT_MESSAGES))

            if _RE_IGNORED_ERR.search(text):
                ignored_err += 1
                issues.append(_rule_issue("go_ignored_error", i, 0, _TEXT_MESSAGES))

        code = total - blank - comment
        ldr = code / total if total > 0 else 0.0
        god_count = sum(1 for fl in func_lines_list if fl > GOD_FUNCTION_LINES)
        max_fl = max(func_lines_list, default=0)

        slop_score = self._calc_slop_score(
            ldr, empty_func, panic, fmt_print, ignored_err, god_count, total
        )
        status = classify_deficit(slop_score).value

        return GoFileAnalysis(
            file_path=file_path,
            total_lines=total,
            code_lines=code,
            comment_lines=comment,
            blank_lines=blank,
            ldr_equivalent=ldr,
            issues=issues,
            god_function_count=god_count,
            empty_func_count=empty_func,
            panic_count=panic,
            fmt_print_count=fmt_print,
            ignored_error_count=ignored_err,
            max_function_lines=max_fl,
            ast_mode=False,
            slop_score=slop_score,
            status=status,
        )

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------

    @staticmethod
    def _calc_slop_score(
        ldr: float,
        empty_func: int,
        panic: int,
        fmt_print: int,
        ignored_err: int,
        god_count: int,
        total_lines: int,
    ) -> float:
        """Compute a 0–100 slop score for a Go file."""
        if total_lines == 0:
            return 0.0

        per_100 = 100 / max(total_lines, 1)
        score = 0.0

        # Low LDR penalty (empty/comment-heavy file)
        if ldr < 0.20:
            score += 40.0
        elif ldr < 0.40:
            score += 20.0

        score += empty_func * 25.0 * per_100
        score += panic * 10.0 * per_100
        score += fmt_print * 5.0 * per_100
        score += ignored_err * 15.0 * per_100
        score += god_count * 10.0

        return min(score, 100.0)
