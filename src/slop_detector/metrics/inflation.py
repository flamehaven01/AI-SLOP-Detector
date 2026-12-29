"""Buzzword-to-Code Ratio (BCR) calculator with context awareness."""

import ast
import io
import logging
import re
import tokenize
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from slop_detector.ast_index import hash_text_rows, source_lines, walk_nodes
from slop_detector.claims import NEGATION
from slop_detector.models import InflationResult

logger = logging.getLogger(__name__)

# Token types whose text is prose (a place a claim can be written). Python 3.12+
# splits f-strings (and 3.14 t-strings) into START/MIDDLE/END tokens.
_PROSE_TOKENS = frozenset(
    t
    for t in (
        tokenize.COMMENT,
        tokenize.STRING,
        getattr(tokenize, "FSTRING_MIDDLE", None),
        getattr(tokenize, "TSTRING_MIDDLE", None),
    )
    if t is not None
)

Spans = Dict[int, List[Tuple[int, int]]]

# Strong legal markers (matched case-insensitively, whitespace-normalized). The
# bare words "license" or "copyright" are not markers.
_LEGAL_MARKERS = tuple(
    marker.casefold()
    for marker in (
        "SPDX-License-Identifier:",
        "Copyright (c)",
        "Copyright \u00a9",
        "Licensed under the Apache License",
        "Permission is hereby granted",
        "General Public License",
        "Mozilla Public License",
        "Redistribution and use in source and binary forms",
    )
)
# License-notice wording that makes the NEXT paragraph part of the same notice
# (case-sensitive; only right after a legal paragraph).
_LEGAL_CONTINUATION = ("the License", "WARRANTY", "WARRANTIES", "applicable law", "licenses/")


def _legal_rows(tokens: List[tokenize.TokenInfo]) -> Set[int]:
    """Rows of legal paragraphs in the leading comments (claim-source boundary A2).

    Leading comments end at the first code token; a shebang or encoding cookie is
    a comment and does not end them. Paragraphs are separated by blank lines. A
    paragraph is legal when it carries a strong marker, or when it directly
    follows a legal paragraph and continues the notice.
    """
    paragraphs: List[List[tokenize.TokenInfo]] = []
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            if paragraphs and tok.start[0] == paragraphs[-1][-1].start[0] + 1:
                paragraphs[-1].append(tok)
            else:
                paragraphs.append([tok])
        elif tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.ENCODING):
            break
    rows: Set[int] = set()
    previous_legal = False
    for paragraph in paragraphs:
        text = " ".join(" ".join(tok.string.lstrip("#") for tok in paragraph).split())
        legal = any(marker in text.casefold() for marker in _LEGAL_MARKERS) or (
            previous_legal and any(word in text for word in _LEGAL_CONTINUATION)
        )
        if legal:
            rows.update(tok.start[0] for tok in paragraph)
        previous_legal = legal
    return rows


def _prose_spans(content: str) -> Tuple[Optional[Spans], List[str]]:
    """Line -> column ranges covered by comments and string literals, and the lines as a
    reader of those strings sees them (_read_escapes; a raw string and a comment have none).

    A jargon word only counts as a claim inside prose; in an import path,
    attribute path, or identifier it is code. Legal paragraphs in the leading
    comments are not claims either (_legal_rows). None when the source cannot be
    tokenized, in which case every match counts (the previous behaviour).
    """
    spans: Spans = {}
    lines = source_lines(content)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(content).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None, lines
    legal = _legal_rows(tokens)
    escaped: Spans = {}
    raw = [False]  # of the f-strings and t-strings around a token
    for tok in tokens:
        kind = tokenize.tok_name[tok.type]
        if kind.endswith("STRING_START"):
            raw.append(_RAW.match(tok.string) is not None)
        elif kind.endswith("STRING_END"):
            raw.pop()
        if tok.type not in _PROSE_TOKENS:
            continue
        if tok.type == tokenize.COMMENT and tok.start[0] in legal:
            continue
        is_raw = raw[-1] if kind.endswith("STRING_MIDDLE") else _RAW.match(tok.string)
        reads = kind != "COMMENT" and not is_raw
        (start_row, start_col), (end_row, end_col) = tok.start, tok.end
        for row in range(start_row, end_row + 1):
            width = len(lines[row - 1]) if row - 1 < len(lines) else 0
            first = start_col if row == start_row else 0
            last = end_col if row == end_row else width
            spans.setdefault(row, []).append((first, last))
            if reads:
                escaped.setdefault(row, []).append((first, last))
    for row, columns in escaped.items():
        line, read, end = lines[row - 1], [], 0
        for first, last in columns:
            read += [line[end:first], _read_escapes(line[first:last])]
            end = last
        lines[row - 1] = "".join(read) + line[end:]
    return spans, lines


# Strings whose role is metadata, not prose (claim-source boundary): entries of a dict,
# list, tuple or set literal (tables), and argparse help / description text.
_CLI_TEXT_CALLS = frozenset(
    {
        "ArgumentParser",
        "add_argument",
        "add_parser",
        "add_argument_group",
        "add_mutually_exclusive_group",
    }
)
_CLI_TEXT_KEYWORDS = frozenset({"help", "description", "epilog", "usage"})


def _char_col(line: str, byte_col: int) -> int:
    """AST columns count UTF-8 bytes; regex matches count characters."""
    return len(line.encode("utf-8")[:byte_col].decode("utf-8", errors="ignore"))


def _metadata_spans(tree: ast.AST, lines: List[str]) -> Spans:
    """Line -> column ranges of strings that are metadata rather than claims."""
    nodes: List[ast.expr] = []
    for node in walk_nodes(tree):
        if isinstance(node, ast.Dict):
            nodes.extend(entry for entry in [*node.keys, *node.values] if entry is not None)
        elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            nodes.extend(node.elts)
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name in _CLI_TEXT_CALLS:
                nodes.extend(kw.value for kw in node.keywords if kw.arg in _CLI_TEXT_KEYWORDS)
    spans: Spans = {}
    for node in nodes:
        is_text = isinstance(node, ast.JoinedStr) or (
            isinstance(node, ast.Constant) and isinstance(node.value, str)
        )
        end_row, end_col = node.end_lineno, node.end_col_offset
        if not is_text or end_row is None or end_col is None:
            continue
        for row in range(node.lineno, end_row + 1):
            line = lines[row - 1] if row - 1 < len(lines) else ""
            first = _char_col(line, node.col_offset) if row == node.lineno else 0
            last = _char_col(line, end_col) if row == end_row else len(line)
            spans.setdefault(row, []).append((first, last))
    return spans


def _in_prose(spans: Optional[Spans], row: int, start: int, end: int) -> bool:
    if spans is None:
        return True
    return any(first <= start and end <= last for first, last in spans.get(row, ()))


_CLAUSE_END = re.compile(r"[.,;:!?()]|\bbut\b", re.I)
_NOT_ONLY = re.compile(r"\bnot (?:only|just|merely|simply)\b", re.I)


_FIELD = re.compile(r"\{[^{}]*\}")  # of an f-string: its code is no part of the sentence
# A line that ends in one of these goes on below, also where that line opens with a capital.
# `no` is left out: "Cached: no" ends there.
_GOES_ON = re.compile(r"(?:\b(?:not|an?|the)|n't)$", re.I)
_LINE_OPENING = re.compile(r"""\s*(?:\#+\s*|[a-z]{0,2}["']+\s*)?""", re.I)
_ESCAPE = re.compile(r"\\(.)")
_RAW = re.compile(r"[bft]?r", re.I)


def _read_escapes(text: str) -> str:
    """Two signs that stand for a tab, a return or a line break hold no letter. A line break
    ends the clause, unless its last word asks for another."""
    text = _ESCAPE.sub(lambda m: "  " if m.group(1) in "tr" else m.group(), text)
    read, last = [], 0
    for m in _ESCAPE.finditer(text):
        if m.group(1) == "n":
            clause = text[last : m.start()]
            read += [clause, "  " if _GOES_ON.search(clause.rstrip()) else "; "]
            last = m.end()
    return "".join(read) + text[last:]


def _holding_string(tree: ast.AST, lines: List[str], row: int, start: int) -> Optional[ast.expr]:
    """The whole string literal around a position: adjacent parts and f-string fields too."""
    for node in walk_nodes(tree):  # outer nodes come first
        if isinstance(node, ast.JoinedStr) or (
            isinstance(node, ast.Constant) and isinstance(node.value, str)
        ):
            first = (node.lineno, _char_col(lines[node.lineno - 1], node.col_offset))
            last_row = node.end_lineno or node.lineno
            last = (last_row, _char_col(lines[last_row - 1], node.end_col_offset or 0))
            if first <= (row, start) < last:
                return node
    return None


def _is_negated(line: str, start: int, first: int, above: List[str]) -> bool:
    """Whether the word at `start` is denied: a negation before it in the same clause of
    the same comment or string ("not robust", not "not only robust"). `first` is where that
    text begins on the line, `above` holds its earlier lines."""
    text = line[first:start]
    clause = _CLAUSE_END.split(_FIELD.sub("", text))
    words = clause[-1]
    for previous in reversed(above):
        # A sentence goes on below when its next line opens with a small letter, or when
        # its own last word asks for another
        opening = _LINE_OPENING.match(line)
        rest = line[opening.end() if opening else 0 :]
        ended = previous.rstrip("\"' ")
        goes_on = rest[:1].islower() or (rest[:1].isupper() and _GOES_ON.search(ended))
        if len(clause) > 1 or not goes_on:
            break
        clause = _CLAUSE_END.split(_FIELD.sub("", ended))
        words = f"{clause[-1]} {words}"
        line = previous
        if not previous.strip():
            break
    return NEGATION.search(_NOT_ONLY.sub("", words)) is not None


# Code in backticks, and the value of a name: `mode='optimized'`, `mode=optimized`
_CODE_SPAN = re.compile(r"""(`+)[^`]+\1|\b[^\W\d]\w*=(?:(["'])[^\s"']+\2|[\w./:-]+)""", re.I)
_WORD_WITH_SIGNS = re.compile(r"""[^\s"'`()<>,;]+""")
_PATH = re.compile(r"^(?:\.{0,2}|~|[a-z]:)/|^[a-z]:\\|://|/$|[\\/].*\.[a-z]\w{0,4}$", re.I)


def _is_name(line: str, start: int, end: int) -> bool:
    """Whether a word is part of code in backticks, a value, a file path or a URL."""
    if any(m.start() < start and end <= m.end() for m in _CODE_SPAN.finditer(line)):
        return True
    for m in _WORD_WITH_SIGNS.finditer(line):
        if m.start() <= start and end <= m.end():
            return _PATH.search(m.group(0).rstrip(".:")) is not None
    return False


def _is_value(string: ast.expr) -> bool:
    """A string without a space is a key, a name or a path, not a sentence."""
    parts = string.values if isinstance(string, ast.JoinedStr) else [string]
    texts = [p.value for p in parts if isinstance(p, ast.Constant) and isinstance(p.value, str)]
    return not any(re.search(r"\s", text) for text in texts)


def _claims_nothing(
    lines: List[str], tree: ast.AST, docstrings: Set[int], row: int, start: int, end: int
) -> bool:
    """Whether a listed word in a comment or string is denied there, or only part of a name."""
    line = lines[row - 1]
    if _is_name(line, start, end):
        return True
    string = _holding_string(tree, lines, row, start)
    if string is not None:
        if id(string) not in docstrings and _is_value(string):
            return True
        above = lines[string.lineno - 1 : row - 1]
        column = _char_col(lines[string.lineno - 1], string.col_offset)
        if above:
            above[0] = above[0][column:]
        return _is_negated(line, start, 0 if above else column, above)
    first = line.rfind("#", 0, start)
    top = row - 1
    if not line[:first].strip():  # a comment of its own, which may go on from the line above
        while top > 0 and lines[top - 1].lstrip().startswith("#"):
            top -= 1
    return _is_negated(line, start, first, lines[top : row - 1])


# Decorators that are structural evidence of caching (and justify quality jargon).
CACHE_DECORATORS = frozenset({"cache", "lru_cache"})


def _import_aliases(tree: ast.AST) -> Dict[str, str]:
    """Local name -> top-level module, for every absolute import in the file."""
    aliases: Dict[str, str] = {}
    for node in walk_nodes(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                aliases[alias.asname or top] = top
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            top = node.module.split(".")[0]
            for alias in node.names:
                aliases[alias.asname or alias.name] = top
    return aliases


def cache_decorator_lines(tree: ast.AST) -> Set[int]:
    """Lines of `@cache` / `@lru_cache` decorators (bare, called, or qualified)."""
    lines: Set[int] = set()
    for node in walk_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
                if name in CACHE_DECORATORS:
                    lines.add(decorator.lineno)
    return lines


def justifier_lines(tree: ast.AST, modules: Mapping[str, Sequence[str]]) -> Dict[str, Set[int]]:
    """Per category, the lines where code structurally uses a justifying library.

    A library counts where the code references a name imported from it (aliases
    included: `import torch as T` ... `T.nn`). Quality is also justified by cache
    decorators and `.vectorize`. Comments, strings, identifier names, and the
    claim word itself are never evidence.
    """
    aliases = _import_aliases(tree)
    category_of = {module: category for category, mods in modules.items() for module in mods}
    found: Dict[str, Set[int]] = {category: set() for category in modules}
    for node in walk_nodes(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            category = category_of.get(aliases.get(node.id, ""))
            if category:
                found[category].add(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == "vectorize" and "quality" in found:
            found["quality"].add(node.lineno)
    if "quality" in found:
        found["quality"] |= cache_decorator_lines(tree)
    return found


try:
    from radon.complexity import cc_visit_ast

    RADON_AVAILABLE = True
except ImportError:
    RADON_AVAILABLE = False


class InflationCalculator:
    """Calculate Inflation (formerly BCR) with context-aware jargon detection."""

    # Claim words only: qualifiers that assert quality, scale or novelty, and
    # venue names. Technical nouns (embedding, transformer, neural, equation,
    # optimization, distributed, serverless, ...) name what the code works
    # with; measured on 17 repositories their hits were descriptions, not
    # claims, so they are not inflation.
    JARGON = {
        # Architecture claims
        "architecture": [
            "fault-tolerant",
            "fault tolerant",
            "scalable",
            "enterprise-grade",
            "enterprise grade",
            "production-ready",
            "production ready",
            "mission-critical",
            "mission critical",
            "cloud-native",
            "cloud native",
        ],
        # Quality claims
        "quality": [
            "robust",
            "resilient",
            "performant",
            "optimized",
            "state-of-the-art",
            "cutting-edge",
            "advanced algorithm",
            "sophisticated",
            "comprehensive",
            "holistic",
        ],
        # Paper references (venue/publication names only; math terms such as
        # proof, lemma, theorem or equation are domain vocabulary, not claims)
        "academic": [
            "neurips",
            "iclr",
            "icml",
            "cvpr",
            "spotlight",
        ],
    }

    # Libraries that justify jargon where the code uses them (justifier_lines).
    # Quality is also justified by cache decorators and `.vectorize` calls.
    JUSTIFICATIONS = {
        "architecture": ["multiprocessing", "concurrent", "asyncio"],
        "quality": ["numba", "cython"],
    }
    # The claims such a use is evidence of: concurrent, cached or compiled code can be
    # scalable or fast. It says nothing about robust, production-ready and the rest.
    SUPPORTABLE = frozenset({"scalable", "performant", "optimized"})

    def __init__(self, config):
        """Initialize with config."""
        self.config = config
        self.use_radon = config.use_radon() and RADON_AVAILABLE

    def calculate(self, file_path: str, content: str, tree: ast.AST) -> InflationResult:
        """Calculate Inflation with context awareness (v2.8.0 scoped formula)."""
        lines = source_lines(content)
        text_rows = hash_text_rows(tree, lines)
        logic_lines = sum(
            1
            for row, ln in enumerate(lines, 1)
            if ln.strip() and (row in text_rows or not ln.strip().startswith("#"))
        )
        avg_complexity = self._calculate_avg_complexity(content, tree)
        is_config_file = self._is_config_file(file_path, tree)

        jargon_found, justified_jargon, jargon_details = self._scan_jargon(content, tree)
        effective_jargon = max(0, len(jargon_found) - len(justified_jargon))
        inflation_score = self._compute_inflation_score(
            effective_jargon, logic_lines, avg_complexity, is_config_file
        )
        status = (
            "FAIL" if inflation_score > 1.0 else ("WARNING" if inflation_score > 0.5 else "PASS")
        )

        return InflationResult(
            jargon_count=len(jargon_found),
            avg_complexity=avg_complexity,
            inflation_score=inflation_score,
            status=status,
            jargon_found=jargon_found,
            jargon_details=jargon_details,
            justified_jargon=justified_jargon,
            is_config_file=is_config_file,
        )

    def _scan_jargon(self, content: str, tree: ast.AST):
        """Scan all lines for jargon hits, returning (found, justified, details)."""
        jargon_found: List[str] = []
        justified_jargon: List[str] = []
        jargon_details: List[dict] = []
        # Tokenized at most once per file, and only once a word is found: most files have
        # none, and tokenizing them dominated the cost.
        text = content.lower()
        if not any(lowered in text for _, _, lowered, _ in _WORD_PATTERNS):
            return jargon_found, justified_jargon, jargon_details
        prose, lines = _prose_spans(content)
        func_scopes = self._build_function_scopes(tree, lines)
        metadata = _metadata_spans(tree, lines)
        docstrings = {id(node.value) for node in walk_nodes(tree) if isinstance(node, ast.Expr)}
        justifiers = justifier_lines(tree, self.JUSTIFICATIONS)

        for line_idx, line in enumerate(lines, 1):
            line_lower = line.lower()
            for category, word, lowered, pattern in _WORD_PATTERNS:
                # A regex hit needs the word as a substring: skip the regex otherwise.
                if lowered not in line_lower:
                    continue
                for match in pattern.finditer(line_lower):
                    if not _in_prose(prose, line_idx, match.start(), match.end()):
                        continue  # import path, attribute, or identifier: code, not a claim
                    if metadata and _in_prose(metadata, line_idx, match.start(), match.end()):
                        continue  # table entry or CLI help text: metadata, not a claim
                    if _claims_nothing(
                        lines, tree, docstrings, line_idx, match.start(), match.end()
                    ):
                        continue  # "not robust", "robust/build.py"
                    jargon_found.append(word)
                    is_justified = word in self.SUPPORTABLE and self._is_jargon_justified_scoped(
                        category, line_idx, func_scopes, justifiers
                    )
                    if is_justified:
                        justified_jargon.append(word)
                    jargon_details.append(
                        {
                            "word": word,
                            "line": line_idx,
                            "category": category,
                            "justified": is_justified,
                        }
                    )
        return jargon_found, justified_jargon, jargon_details

    # Minimum denominator for jargon density: prevents single hits in tiny files
    # (e.g. a 7-line constants file) from producing disproportionately high scores.
    # Derived from the observation that files below this size produce unreliable
    # density signals — one hit in 7 lines scores the same as 2 hits in 14 lines.
    _MIN_DENSITY_LINES = 15

    def _compute_inflation_score(
        self, effective_jargon: int, logic_lines: int, avg_complexity: float, is_config_file: bool
    ) -> float:
        """Compute final inflation score using v2.8.0 density × complexity formula."""
        if is_config_file and self.config.is_config_file_exception_enabled():
            return 0.0
        if logic_lines == 0:
            # No logic lines: cap at max rather than using inf (which is invalid JSON).
            # A jargon-only file (no logic) is maximally inflated.
            return 10.0 if effective_jargon > 0 else 0.0
        effective_lines = max(logic_lines, self._MIN_DENSITY_LINES)
        jargon_density = effective_jargon / effective_lines
        # complexity_modifier >= 1.0: complex code pays premium for jargon.
        # Baseline cc=1.0 (simplest possible function); cc=3 was a free zone where
        # jargon carried no complexity penalty — corrected to cc=1 minimum.
        complexity_modifier = max(1.0, 1.0 + (avg_complexity - 1.0) / 10.0)
        return min(jargon_density * complexity_modifier * 10.0, 10.0)

    def _calculate_avg_complexity(self, content: str, tree: ast.AST) -> float:
        """Calculate average cyclomatic complexity using radon if available."""
        if self.use_radon:
            avg: float = 1.0  # safe default if radon fails
            try:
                # The core's tree of `content`: radon's cc_visit(content) is
                # cc_visit_ast(ast.parse(content)), a second parse of the file.
                results = cc_visit_ast(tree)
                if results:
                    avg = sum(r.complexity for r in results) / len(results)
            except Exception as exc:  # noqa: BLE001 — radon parse errors are unpredictable
                logger.debug("radon cc_visit failed, using default complexity=1.0: %s", exc)
            return avg

        # Fallback: simple AST-based complexity
        function_count = 0
        total_complexity = 0

        for node in walk_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                function_count += 1
                complexity = 1
                for child in ast.walk(node):
                    if isinstance(child, (ast.If, ast.For, ast.While, ast.ExceptHandler)):
                        complexity += 1
                    elif isinstance(child, ast.BoolOp):
                        complexity += len(child.values) - 1
                total_complexity += complexity

        return total_complexity / function_count if function_count > 0 else 1.0

    def _build_function_scopes(self, tree: ast.AST, lines: list) -> dict:
        """Build mapping of line_number -> (func_start, func_end) for each line.

        v2.8.0: Enables function-scoped justification check.
        Returns dict: line_idx (1-based) -> (start_line, end_line) or None.
        """
        # Collect all function ranges (include decorator lines in scope start)
        func_ranges = []
        for node in walk_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", node.lineno + 1)
                # Extend start to first decorator so @lru_cache etc. are in scope
                if node.decorator_list:
                    true_start = min(d.lineno for d in node.decorator_list)
                else:
                    true_start = node.lineno
                func_ranges.append((true_start, end))

        # Sort by start so inner functions are found after outer
        func_ranges.sort()

        # For each line, find the innermost enclosing function
        n_lines = len(lines)
        scope_map = {}
        for line_idx in range(1, n_lines + 1):
            enclosing = None
            for start, end in func_ranges:
                if start <= line_idx <= end:
                    # Prefer innermost (latest start that still contains the line)
                    if enclosing is None or start > enclosing[0]:
                        enclosing = (start, end)
            scope_map[line_idx] = enclosing
        return scope_map

    def _is_jargon_justified_scoped(
        self,
        category: str,
        line_idx: int,
        func_scopes: dict,
        justifiers: Mapping[str, Set[int]],
    ) -> bool:
        """Check if jargon is justified by structural use within its scope.

        v2.8.0: Function-scoped justification (measured at the minimum relevant scope).
        - If jargon is inside a function: the library must be used in that function
        - If jargon is module-level: the library may be used anywhere in the file
        """
        lines = justifiers.get(category, set())
        scope = func_scopes.get(line_idx)
        if scope is None:
            return bool(lines)
        start, end = scope
        return any(start <= line <= end for line in lines)

    def _is_config_file(self, file_path: str, tree: ast.AST) -> bool:
        """Check if file is a configuration file."""
        # Check filename patterns
        config_patterns = self.config.get("exceptions.config_files.patterns", [])
        for pattern in config_patterns:
            if Path(file_path).match(pattern):
                # Verify no functions
                function_count = sum(
                    1
                    for node in walk_nodes(tree)
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                )
                return function_count == 0

        return False


# (category, word, lowercase word, whole-word pattern) in JARGON order, compiled
# once: the scan used to escape and look up every pattern on every line. After a blank,
# a quote or the start of the line, `--word` is the name of an option, not a claim.
_WORD_PATTERNS = [
    (
        category,
        word,
        word.lower(),
        re.compile(r"(?<![\s\"'`]--)(?<!^--)\b" + re.escape(word.lower()) + r"\b"),
    )
    for category, words in InflationCalculator.JARGON.items()
    for word in words
]
