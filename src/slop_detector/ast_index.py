"""One walk per parsed module, and per function within one file's analysis.

Patterns and metrics each walked the whole module (`ast.walk(tree)`), about
forty walks per file; on a measured private codebase that was most of a cold scan. The
node list of a module is built once and shared. It is `ast.walk` order
(breadth first), so every reader sees exactly what it saw before. A module
root keeps its list on the node: analysis never changes a module's structure.

Functions and classes were walked again by complexity, naming, semantics and
the stub histogram. Their lists are shared only inside `shared_walks()` (one
file's analysis), keyed by the node itself and dropped when it ends: nothing is
stored on a function node, which clone identity deep-copies and rewrites (a
copy is a new node, never found in the scope).

Below the walks: what `if TYPE_CHECKING:` and `__all__` look like, read by the import
graph, the import rules, the connection evidence and DDC; how `# noqa` is written, read
by DDC and the lint suppression rule; and where a line ends, which line is a comment and
what raising NotImplementedError looks like, read by the metrics and the rules.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple, Union

# Bare as flake8 and ruff read it: the noqa word not followed by a colon,
# even with text after it.
NOQA_BARE = re.compile(r"#\s*noqa\b(?!\s*:)", re.IGNORECASE)
NOQA_SPECIFIC = re.compile(r"#\s*noqa\s*:\s*[\w,\s]+", re.IGNORECASE)

_ATTRIBUTE = "_slop_walk_nodes"
# abc's marks of an abstract method (the last three are its old spellings).
_ABSTRACT_MARKS = frozenset(
    {"abstractmethod", "abstractproperty", "abstractclassmethod", "abstractstaticmethod"}
)
_SHARED_KINDS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
# id(node) -> (node, its walk). Holding the node keeps its id from being reused.
_SCOPE: ContextVar[Optional[Dict[int, Tuple[ast.AST, List[ast.AST]]]]] = ContextVar(
    "slop_shared_walks", default=None
)


@contextmanager
def shared_walks() -> Iterator[None]:
    """Share function and class walks until the block ends (one file's analysis)."""
    token = _SCOPE.set({})
    try:
        yield
    finally:
        _SCOPE.reset(token)


def walk_nodes(tree: ast.AST) -> List[ast.AST]:
    """`list(ast.walk(tree))`, built once per parsed module, and once per function
    or class inside `shared_walks()`. Readers must not change the list."""
    if isinstance(tree, ast.Module):
        nodes = getattr(tree, _ATTRIBUTE, None)
        if nodes is None:
            nodes = list(ast.walk(tree))
            setattr(tree, _ATTRIBUTE, nodes)
        return nodes
    scope = _SCOPE.get()
    if scope is None or not isinstance(tree, _SHARED_KINDS):
        return list(ast.walk(tree))
    entry = scope.get(id(tree))
    if entry is None or entry[0] is not tree:
        entry = (tree, list(ast.walk(tree)))
        scope[id(tree)] = entry
    return entry[1]


def source_lines(content: str) -> List[str]:
    """The lines of a source as the syntax tree numbers them. `str.splitlines()` also
    breaks at a form feed and other separators, which moves every line after one."""
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return lines if lines[-1] else lines[:-1]


def comment_rows(lines: List[str]) -> Optional[Set[int]]:
    """Rows that hold a comment; None when the source cannot be tokenized."""
    source = io.StringIO("\n".join(lines) + "\n", newline="\n")
    try:
        tokens = tokenize.generate_tokens(source.readline)
        return {token.start[0] for token in tokens if token.type == tokenize.COMMENT}
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None


def hash_text_rows(tree: ast.AST, lines: List[str]) -> Set[int]:
    """Rows that start with `#` and are not a comment: text inside a string. A comment
    between two parts of one string is told apart by the tokenizer, which reads only a
    file with such a row."""
    rows: Set[int] = set()
    for node in walk_nodes(tree):
        if isinstance(node, ast.Constant) and (node.end_lineno or 0) > node.lineno:
            for row in range(node.lineno + 1, (node.end_lineno or 0) + 1):
                if lines[row - 1].lstrip().startswith("#"):
                    rows.add(row)
    comments = comment_rows(lines) if rows else None
    return rows - comments if comments is not None else set()


def raises_not_implemented(node: ast.AST) -> bool:
    """`raise NotImplementedError`, called or not."""
    if not isinstance(node, ast.Raise):
        return False
    raised = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
    return isinstance(raised, ast.Name) and raised.id == "NotImplementedError"


def methods_of(klass: ast.ClassDef) -> List[Union[ast.FunctionDef, ast.AsyncFunctionDef]]:
    return [n for n in klass.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def declares_a_method(klass: ast.ClassDef) -> bool:
    """Whether a class that names an abstract base says what a subclass must supply: it is
    a `Protocol`, or a method is marked abstract or raises NotImplementedError. Naming
    `ABC` alone asks a subclass for nothing."""
    if any(_last_name(base) == "Protocol" for base in klass.bases):
        return True
    return any(
        any(_last_name(mark) in _ABSTRACT_MARKS for mark in method.decorator_list)
        or any(raises_not_implemented(stmt) for stmt in method.body)
        for method in methods_of(klass)
    )


def _last_name(node: ast.AST) -> str:
    """`abc.ABC` -> ABC, `Protocol[T]` -> Protocol."""
    if isinstance(node, ast.Subscript):
        node = node.value
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def is_type_checking(test: ast.AST) -> bool:
    """`TYPE_CHECKING` or `typing.TYPE_CHECKING`, as the test of an `if`."""
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def module_level(tree: ast.Module) -> Iterable[ast.stmt]:
    """Top-level statements, including those inside top-level if/try blocks."""
    stack = list(tree.body)
    while stack:
        stmt = stack.pop(0)
        yield stmt
        if isinstance(stmt, (ast.If, ast.Try)):
            stack[:0] = [*stmt.body, *getattr(stmt, "handlers", ()), *stmt.orelse]
            stack[:0] = list(getattr(stmt, "finalbody", ()))
        elif isinstance(stmt, ast.ExceptHandler):
            stack[:0] = list(stmt.body)


def all_assignments(tree: ast.Module) -> Iterator[ast.stmt]:
    for stmt in module_level(tree):
        target = stmt.targets[0] if isinstance(stmt, ast.Assign) else getattr(stmt, "target", None)
        if isinstance(target, ast.Name) and target.id == "__all__":
            yield stmt


def dunder_all(tree: ast.Module) -> List[Tuple[str, int]]:
    """The names listed in `__all__` (`=`, `: list =` and `+=`), with the line of each."""
    names: List[Tuple[str, int]] = []
    for stmt in all_assignments(tree):
        value = getattr(stmt, "value", None)
        if isinstance(value, (ast.List, ast.Tuple)):
            names.extend(
                (elt.value, stmt.lineno)
                for elt in value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            )
    return names
