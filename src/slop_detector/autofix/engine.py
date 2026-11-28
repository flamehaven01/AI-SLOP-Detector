"""
Auto-Fix Engine for detected slop patterns.

Strategy: Each pattern has a registered Patcher.
The engine applies patches to source lines and returns
FixResult with the modified content and a change log.

Deprecated (3.19): the edits are line rewrites, never verified. An edit set
that does not parse, or a file that does not decode as UTF-8, is refused and
the file is left as it was; an edit keeps the line ending of its line.
`bare_except` has no patch: a rewrite of the line cannot keep its body.

Supported patterns (auto-fixable):
  mutable_default_arg  -> None default + guard
  pass_placeholder     -> raise NotImplementedError
  ellipsis_placeholder -> raise NotImplementedError
  js_push              -> .append(
  csharp_length        -> len(...)
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple


@dataclass
class FixChange:
    """A single line-level fix applied to source."""

    pattern_id: str
    line: int  # 1-based
    original: str
    replacement: str
    confidence: float  # 0.0-1.0


@dataclass
class FixResult:
    """Result of applying auto-fixes to a file."""

    file_path: str
    original_content: str
    fixed_content: str
    changes: List[FixChange] = field(default_factory=list)
    unfixable: List[str] = field(default_factory=list)  # pattern_ids not auto-fixed
    refused: str = ""  # why no edit was made (the file is left as it was)

    @property
    def changed(self) -> bool:
        return self.original_content != self.fixed_content

    @property
    def change_count(self) -> int:
        return len(self.changes)

    def summary(self) -> str:
        lines = [f"File: {self.file_path}"]
        lines.append(f"  Unverified edits: {self.change_count}")
        if self.refused:
            lines.append(f"  Refused: {self.refused}")
        for ch in self.changes:
            lines.append(
                f"  [L{ch.line}] {ch.pattern_id}: {ch.original.strip()!r} -> {ch.replacement.strip()!r}"
            )
        if self.unfixable:
            lines.append(f"  Unfixable (manual): {', '.join(self.unfixable)}")
        return "\n".join(lines)


# ------------------------------------------------------------------
# Patcher functions
# Each patcher: (lines: List[str], line_idx: int, issue) -> Optional[FixChange]
# ------------------------------------------------------------------

Patcher = Callable[[List[str], int, object], Optional[FixChange]]

_PATCHERS: Dict[str, Patcher] = {}


def _register(pattern_id: str):
    def decorator(fn: Patcher) -> Patcher:
        _PATCHERS[pattern_id] = fn
        return fn

    return decorator


@_register("mutable_default_arg")
def _fix_mutable_default_arg(lines: List[str], idx: int, issue) -> Optional[FixChange]:
    line = lines[idx]
    # Replace =[] with =None, =dict() with =None, ={} with =None
    new_line = re.sub(r"=\s*(\[\]|\{\}|dict\(\)|list\(\)|set\(\))", "=None", line)
    if new_line != line:
        return FixChange(
            pattern_id="mutable_default_arg",
            line=idx + 1,
            original=line,
            replacement=new_line,
            confidence=0.85,
        )
    return None


@_register("pass_placeholder")
def _fix_pass_placeholder(lines: List[str], idx: int, issue) -> Optional[FixChange]:
    # Find the 'pass' line inside the function and replace with NotImplementedError
    line = lines[idx]
    stripped = line.strip()
    if stripped == "pass":
        indent = len(line) - len(line.lstrip())
        replacement = " " * indent + "raise NotImplementedError\n"
        return FixChange(
            pattern_id="pass_placeholder",
            line=idx + 1,
            original=line,
            replacement=replacement,
            confidence=0.80,
        )
    return None


@_register("ellipsis_placeholder")
def _fix_ellipsis_placeholder(lines: List[str], idx: int, issue) -> Optional[FixChange]:
    line = lines[idx]
    stripped = line.strip()
    if stripped == "...":
        indent = len(line) - len(line.lstrip())
        replacement = " " * indent + "raise NotImplementedError\n"
        return FixChange(
            pattern_id="ellipsis_placeholder",
            line=idx + 1,
            original=line,
            replacement=replacement,
            confidence=0.80,
        )
    return None


@_register("js_push")
def _fix_js_push(lines: List[str], idx: int, issue) -> Optional[FixChange]:
    # Only the reported call: the finding's column is where its receiver starts.
    line = lines[idx]
    at = line.find(".push(", getattr(issue, "column", 0))
    if at < 0:
        return None
    new_line = line[:at] + ".append(" + line[at + len(".push(") :]
    if new_line != line:
        return FixChange(
            pattern_id="js_push",
            line=idx + 1,
            original=line,
            replacement=new_line,
            confidence=0.92,
        )
    return None


_LENGTH_AT = re.compile(r"(\w+)\.Length\b")


@_register("csharp_length")
def _fix_csharp_length(lines: List[str], idx: int, issue) -> Optional[FixChange]:
    # Only the reported attribute, whose receiver name starts at the finding's column.
    line = lines[idx]
    match = _LENGTH_AT.match(line, getattr(issue, "column", 0))
    if match is None:
        return None
    new_line = line[: match.start()] + f"len({match.group(1)})" + line[match.end() :]
    if new_line != line:
        return FixChange(
            pattern_id="csharp_length",
            line=idx + 1,
            original=line,
            replacement=new_line,
            confidence=0.85,
        )
    return None


def _keep_ending(line: str, replacement: str) -> str:
    """The replacement with the line ending of the line it replaces."""
    body = line.rstrip("\r\n")
    return replacement.rstrip("\r\n") + line[len(body) :]


def _syntax_refusal(content: str) -> str:
    """Why the edited content is refused, or "" when it parses."""
    try:
        ast.parse(content)
    except SyntaxError as exc:
        return f"the edits break the syntax (line {exc.lineno})"
    return ""


# ------------------------------------------------------------------
# Engine
# ------------------------------------------------------------------


class FixEngine:
    """
    Applies auto-fixes to a file based on detected pattern Issues.

    Usage:
        engine = FixEngine()
        result = engine.fix_file(file_path, issues, dry_run=True)
        if result.changed:
            engine.apply(result)
    """

    UNFIXABLE_PATTERNS = {
        "star_import",
        "global_statement",
        "todo_comment",
        "fixme_comment",
        "hack_comment",
    }

    def fix_file(
        self,
        file_path: str,
        issues: list,
        dry_run: bool = True,
    ) -> FixResult:
        """
        Compute fixes for all issues in a file.

        Args:
            file_path: Path to the Python file.
            issues:    List of Issue objects from pattern detection.
            dry_run:   If True, do not write changes to disk.

        Returns:
            FixResult with original + fixed content and change log.
        """
        path = Path(file_path)
        raw = path.read_bytes()
        try:
            original = raw.decode("utf-8")
        except UnicodeDecodeError:
            return FixResult(file_path, "", "", refused="the file does not decode as UTF-8")
        lines = original.splitlines(keepends=True)

        changes: List[FixChange] = []
        unfixable: List[str] = []

        # Sort issues by line descending to apply bottom-up (preserves line numbers)
        sorted_issues = sorted(issues, key=lambda i: getattr(i, "line", 0), reverse=True)

        for issue in sorted_issues:
            pattern_id = getattr(issue, "pattern_id", "")
            unpatched = pattern_id in self.UNFIXABLE_PATTERNS
            patcher = None if unpatched else _PATCHERS.get(pattern_id)
            if patcher is None:
                if pattern_id not in unfixable:
                    unfixable.append(pattern_id)
                continue

            line_1based = getattr(issue, "line", 0)
            if line_1based < 1 or line_1based > len(lines):
                continue

            idx = line_1based - 1
            change = patcher(lines, idx, issue)
            if change:
                change.replacement = _keep_ending(lines[idx], change.replacement)
                lines[idx] = change.replacement
                changes.append(change)

        fixed_content = "".join(lines)
        refused = _syntax_refusal(fixed_content) if changes else ""
        if refused:
            changes, fixed_content = [], original
        result = FixResult(
            file_path=file_path,
            original_content=original,
            fixed_content=fixed_content,
            changes=sorted(changes, key=lambda c: c.line),
            unfixable=unfixable,
            refused=refused,
        )

        if not dry_run and result.changed:
            path.write_bytes(fixed_content.encode("utf-8"))

        return result

    def fix_project(
        self,
        file_analyses: List[Tuple[str, list]],
        dry_run: bool = True,
    ) -> List[FixResult]:
        """
        Apply fixes across all files in a project.

        Args:
            file_analyses: List of (file_path, issues) tuples.
            dry_run:       If True, do not write to disk.

        Returns:
            List of FixResult for each file that had fixable issues.
        """
        results = []
        for file_path, issues in file_analyses:
            fixable = [
                i for i in issues if getattr(i, "pattern_id", "") not in self.UNFIXABLE_PATTERNS
            ]
            if not fixable:
                continue
            result = self.fix_file(file_path, fixable, dry_run=dry_run)
            if result.changed or result.unfixable or result.refused:
                results.append(result)
        return results
