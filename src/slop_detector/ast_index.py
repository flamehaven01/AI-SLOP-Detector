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
"""

from __future__ import annotations

import ast
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Dict, Iterator, List, Optional, Tuple

_ATTRIBUTE = "_slop_walk_nodes"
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
