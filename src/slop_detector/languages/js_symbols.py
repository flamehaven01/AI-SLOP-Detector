"""Qualified function and class names of a JS/TS file and their lines, for `prove`
(3.23.1).

A name is the chain of the named functions, classes and object literals that hold
it, joined by dots (`Orders.save`, `outer.save`, `api.save`); a function or object
with no name of its own takes the name it is assigned to, or `<anonymous>`. Each
definition keeps its node kind: a declaration rewritten as an arrow function is
another function. The names are read with the grammar the
analyzer uses for the file, from the bytes whose SHA-256 is given: no names (None)
when the parser is missing, the file does not parse cleanly, or the bytes on disk
are not the ones measured.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from slop_detector.finding_identity import MODULE, read_source
from slop_detector.languages import js_analyzer
from slop_detector.languages.js_facts import FUNCTION_TYPES, _assigned_name

Spans = Dict[str, List[List[Any]]]  # name -> [[first line, last line, node kind], ...]

_CLASSES = frozenset({"class_declaration", "class", "abstract_class_declaration"})


def symbol_spans(path: Path, sha256: str) -> Optional[Spans]:
    """Qualified name -> [[first line, last line, node kind], ...], one per definition."""
    root = read_root(path, sha256)
    return None if root is None else _spans(root)


def read_root(path: Path, sha256: str) -> Optional[Any]:
    """The syntax tree of the measured bytes; None without a parser, for other bytes and
    for a file that does not parse cleanly."""
    try:
        content, digest = read_source(str(path))
    except OSError:
        return None
    return parse(path, content) if digest == sha256 else None


def parse(path: Path, content: str) -> Optional[Any]:
    """read_root for a text that is not on disk; `path` tells the grammar."""
    if not js_analyzer._TS_AVAILABLE:
        return None
    from tree_sitter import Parser

    root = Parser(_language(Path(path))).parse(content.encode("utf-8", errors="replace")).root_node
    return None if root.has_error else root


def _language(path: Path) -> Any:
    """The grammar JSAnalyzer.analyze picks for the file (.ts, .tsx; else JavaScript)."""
    suffix = path.suffix.lower()
    if suffix == ".tsx":
        return js_analyzer._TSX_LANG
    return js_analyzer._TS_LANG if suffix == ".ts" else js_analyzer._JS_LANG


def definitions(root: Any) -> Iterator[Tuple[str, Any]]:
    """(qualified name, node) of each function and class."""
    stack: List[tuple] = [(root, "")]
    while stack:
        node, prefix = stack.pop()
        for child in node.named_children:
            if child.type in FUNCTION_TYPES or child.type in _CLASSES:
                name = prefix + _name(child)
                yield name, child
                stack.append((child, name + "."))
            elif child.type == "object":
                stack.append((child, prefix + _assigned_name(child) + "."))
            else:
                stack.append((child, prefix))


def _spans(root: Any) -> Spans:
    spans: Spans = {}
    for name, node in definitions(root):
        first, last = node.start_point[0] + 1, node.end_point[0] + 1
        spans.setdefault(name, []).append([first, last, node.type])
    for entries in spans.values():
        entries.sort()
    return spans


def _name(node: Any) -> str:
    named = node.child_by_field_name("name")
    if named is not None:
        return named.text.decode("utf-8", errors="replace")
    return _assigned_name(node)


def enclosing(spans: Spans, line: int) -> Optional[str]:
    """The innermost name whose span holds `line` (MODULE for none); None when two
    definitions hold it equally (the same first and last line)."""
    holding = [
        (first, -last, name)
        for name, entries in spans.items()
        for first, last, _ in entries
        if first <= line <= last
    ]
    if not holding:
        return MODULE
    holding.sort()
    inner = holding[-1]
    if len(holding) > 1 and holding[-2][:2] == inner[:2]:
        return None
    return inner[2]
