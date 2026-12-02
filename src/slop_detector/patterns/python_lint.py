"""Lint/type suppression comment detection pattern."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path
from typing import List, Optional, Tuple

from slop_detector.ast_index import walk_nodes
from slop_detector.patterns.base import Axis, BasePattern, Issue, Severity

# Bare as flake8 and ruff read it: the noqa word not followed by a colon,
# even with text after it.
_NOQA_BARE = re.compile(r"#\s*noqa\b(?!\s*:)", re.IGNORECASE)
_NOQA_SPECIFIC = re.compile(r"#\s*noqa\s*:\s*[\w,\s]+", re.IGNORECASE)
# As mypy reads it: a comment that starts with the type-ignore words, whole word.
_TYPE_IGNORE = re.compile(r"#\s*type\s*:\s*ignore(?=$|[\s\[#])", re.IGNORECASE)
_PYLINT_DISABLE = re.compile(r"#\s*pylint\s*:\s*disable\s*=", re.IGNORECASE)
# Tokens that are not code: a comment after only these is a whole-line comment.
_NOT_CODE = {
    tokenize.COMMENT,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.ENDMARKER,
}


class LintEscapePattern(BasePattern):
    """Detect lint and type suppression comments used to silence tooling.

    Three signals:
      1. Bare ``# noqa``       — HIGH   (silences all warnings, no documentation)
      2. Specific ``# noqa: CODE`` — LOW (targeted; occasionally legitimate)
      3. ``# type: ignore`` / ``# pylint: disable=`` — MEDIUM
    """

    id = "lint_escape"
    severity = Severity.HIGH
    axis = Axis.QUALITY
    message = "Lint suppression comment hides potential issue"

    @staticmethod
    def _string_literal_lines(tree: ast.AST) -> set[int]:
        """Line numbers that fall inside a string/docstring literal (1-based)."""
        inside: set[int] = set()
        for node in walk_nodes(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                start = getattr(node, "lineno", None)
                end = getattr(node, "end_lineno", start)
                if start:
                    for ln in range(start, (end or start) + 1):
                        inside.add(ln)
        return inside

    @staticmethod
    def _trailing_comments(content: str) -> Optional[List[Tuple[int, int, str]]]:
        """(line, column, text) of every comment that follows code on its line,
        from the tokenizer: text inside a string is never a comment, and a line
        that is only a comment is left out. None when the source does not tokenize."""
        found: List[Tuple[int, int, str]] = []
        code_lines: set[int] = set()
        try:
            for token in tokenize.generate_tokens(io.StringIO(content).readline):
                if token.type == tokenize.COMMENT:
                    if token.start[0] in code_lines:
                        found.append((token.start[0], token.start[1], token.string))
                elif token.type not in _NOT_CODE:
                    code_lines.update(range(token.start[0], token.end[0] + 1))
        except (tokenize.TokenError, SyntaxError):
            return None
        return found

    def _candidate_lines(self, tree: ast.AST, content: str) -> List[Tuple[int, int, str]]:
        """(line, column, text to match) for each line a suppression may sit on."""
        comments = self._trailing_comments(content)
        if comments is not None:
            return comments
        # A source the tokenizer rejects: the 3.19 rule (lines with a string are skipped).
        string_lines = self._string_literal_lines(tree)
        candidates = []
        for lineno, raw in enumerate(content.splitlines(), start=1):
            stripped = raw.lstrip()
            if stripped and not stripped.startswith("#") and lineno not in string_lines:
                column = raw.find("#")
                candidates.append((lineno, column, raw[column:] if column >= 0 else ""))
        return candidates

    def check(self, tree: ast.AST, file: Path, content: str) -> list[Issue]:
        issues: list[Issue] = []

        for lineno, column, raw in self._candidate_lines(tree, content):
            if _NOQA_BARE.search(raw):
                issues.append(
                    self.create_issue(
                        file=file,
                        line=lineno,
                        column=column,
                        message="Bare '# noqa' suppresses ALL linter warnings on this line",
                        suggestion=(
                            "Fix the underlying lint error and remove the suppression. A "
                            "rule-specific '# noqa: <code>' is still reported as a "
                            "suppression to review."
                        ),
                        severity_override=Severity.HIGH,
                    )
                )
            elif _NOQA_SPECIFIC.search(raw):
                code_match = _NOQA_SPECIFIC.search(raw)
                code = code_match.group(0).split(":", 1)[-1].strip() if code_match else "?"
                issues.append(
                    self.create_issue(
                        file=file,
                        line=lineno,
                        column=column,
                        message=f"Lint suppression: # noqa: {code}",
                        suggestion=(
                            "Fix the underlying issue and remove the suppression. While it "
                            "stays it is reported; if it must stay, say why in the review."
                        ),
                        severity_override=Severity.LOW,
                    )
                )

            if _TYPE_IGNORE.match(raw):
                issues.append(
                    self.create_issue(
                        file=file,
                        line=lineno,
                        column=column,
                        message="Type error suppressed with '# type: ignore'",
                        suggestion=(
                            "Resolve the type error with a proper annotation or cast. "
                            "# type: ignore hides real bugs from static analysis."
                        ),
                        severity_override=Severity.MEDIUM,
                    )
                )

            if _PYLINT_DISABLE.search(raw):
                issues.append(
                    self.create_issue(
                        file=file,
                        line=lineno,
                        column=column,
                        message="Pylint check disabled inline",
                        suggestion=(
                            "Fix the pylint warning rather than disabling it. "
                            "Inline disables are harder to audit than .pylintrc entries."
                        ),
                        severity_override=Severity.MEDIUM,
                    )
                )

        return issues
