"""Function and method names of a Go file and their lines, for `prove` (3.24.2).

A method is named by its receiver type and its name (`Store.Close`), without the
pointer and the type parameters (`(l *List[T]) Push` is `List.Push`). A function
literal belongs to the declared function around it; one outside any is
`<anonymous>`. The spans have the form languages.js_symbols gives, and as there no
names (None) are read when the parser is missing, the file does not parse cleanly,
or the bytes on disk are not the ones measured.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator, List, Optional, Tuple

from slop_detector.finding_identity import read_source
from slop_detector.languages import go_ast
from slop_detector.languages.js_symbols import Spans

_ANONYMOUS = "<anonymous>"
_WRAPPERS = ("pointer_type", "parenthesized_type", "generic_type")


def symbol_spans(path: Path, sha256: str) -> Optional[Spans]:
    """Name -> [[first line, last line, node kind], ...], one per definition."""
    root = read_root(path, sha256)
    return None if root is None else _spans(root)


def read_root(path: Path, sha256: str) -> Optional[Any]:
    """The syntax tree of the measured bytes, as js_symbols.read_root."""
    try:
        content, digest = read_source(str(path))
    except OSError:
        return None
    return parse(path, content) if digest == sha256 else None


def parse(path: Path, content: str) -> Optional[Any]:
    """read_root for a text that is not on disk, as js_symbols.parse."""
    if not go_ast.AVAILABLE:
        return None
    return go_ast.parse(content.encode("utf-8", errors="replace"))


def definitions(root: Any) -> Iterator[Tuple[str, Any]]:
    """(name, node) of each function and method; literals only outside any."""
    stack: List[Any] = [root]
    while stack:
        node = stack.pop()
        if node.type in go_ast._FUNCTIONS:
            yield _name(node), node
        else:
            stack.extend(node.named_children)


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
    if named is None:
        return _ANONYMOUS
    name = _decoded(named)
    receiver = node.child_by_field_name("receiver")
    return name if receiver is None else f"{_receiver_type(receiver)}.{name}"


def _receiver_type(receiver: Any) -> str:
    """The name of the receiver's type: `*List[T]` is `List`."""
    declared = [c for c in receiver.named_children if c.type == "parameter_declaration"]
    node = declared[0].child_by_field_name("type") if declared else None
    while node is not None and node.type in _WRAPPERS:
        node = node.named_children[0] if node.named_children else None
    return _ANONYMOUS if node is None else _decoded(node)


def _decoded(node: Any) -> str:
    return node.text.decode("utf-8", errors="replace")
