"""Whether Python code does anything, for `prove`.

A rule that reports empty code reads one spelling of it, so its finding goes when the
spelling changes: `pass` becomes a docstring, `y = x` or `if True: pass`. This reads the
code after a change and says which functions and exception handlers still do nothing. It
is not a rule: nothing is reported or scored from it.

A call, a `yield`, a `raise`, a returned value and a change to something others can see do
something. What a call does is not known here, so `str(x)` alone counts as something.
"""

from __future__ import annotations

import ast
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple, Union

from slop_detector.metrics.ddc import (
    _COMPREHENSIONS,
    _captured,
    _names_inside,
    _own_nodes,
    _stored_names,
)

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_ENDS = (ast.Return, ast.Raise, ast.Break, ast.Continue)
_ACTS = (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)
# what does nothing in a file, by qualified name: [first, last] of each function (or class),
# and [line, what was called ("" in Python)] of each place that drops an error
Places = Tuple[Dict[str, List[List[int]]], Dict[str, List[List[Any]]]]
Definition = Union[ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef]


class UnreadError(Exception):
    """Whether code does nothing hangs on a statement whose kind is not known here."""


def answer(idle: bool, unread: bool) -> bool:
    if idle and unread:
        raise UnreadError
    return idle


def _reached(body: Iterable[ast.stmt]) -> Iterator[ast.stmt]:
    """The statements that can run: a constant condition takes one branch, and nothing runs
    after a `return` or `raise`, or after an `if` that ends so in both branches."""
    for stmt in (taken for given in body for taken in _taken(given)):
        yield stmt
        if _ends(stmt):
            return


def _taken(stmt: ast.stmt) -> Iterable[ast.stmt]:
    """What runs of an `if` or `while` with a constant condition; else the statement."""
    if not isinstance(stmt, (ast.If, ast.While)) or not isinstance(stmt.test, ast.Constant):
        return [stmt]
    if not stmt.test.value:
        return _reached(stmt.orelse)
    return _reached(stmt.body) if isinstance(stmt, ast.If) else [stmt]


def _ends(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.If):
        return all(any(_ends(s) for s in _reached(b)) for b in (stmt.body, stmt.orelse))
    return isinstance(stmt, _ENDS)


def _evaluated(node: Optional[ast.AST]) -> Iterator[ast.AST]:
    """The nodes of an expression that run when it does: the body of a lambda does not, but
    for one called where it is written."""
    stack: List[ast.AST] = [node] if node is not None else []
    while stack:
        current = stack.pop()
        yield current
        if isinstance(current, ast.Call) and isinstance(current.func, ast.Lambda):
            stack.append(current.func.body)
        stack.extend(
            ast.iter_child_nodes(current.args if isinstance(current, ast.Lambda) else current)
        )


class _Reader:
    """`seen`: the names whose value other code reads, so setting one does something; None
    when that is every name (module and class level). `returned`: the names that hold only
    None, for a function; None in a handler, where every way out of it is a decision.
    `unread`: a statement whose kind is not known here was met."""

    def __init__(self, seen: Optional[Set[str]], returned: Optional[Set[str]]) -> None:
        self.seen = seen
        self.returned = returned
        self.unread = False

    def idle(self, body: Iterable[ast.stmt]) -> bool:
        return all(self._idle_statement(stmt) for stmt in _reached(body))

    def _hidden(self, names: Iterable[str]) -> bool:
        return self.seen is not None and not self.seen & set(names)

    def _still(self, *nodes: Optional[ast.AST]) -> bool:
        """The expressions neither act nor set a name that is seen."""
        for node in (n for given in nodes for n in _evaluated(given)):
            here = isinstance(node, ast.Call) and isinstance(node.func, ast.Lambda)
            if isinstance(node, _ACTS) and not here:
                return False
            if type(node).__name__ == "NamedExpr" and not self._hidden([node.target.id]):  # type: ignore[attr-defined]
                return False
        return True

    def _sets_nothing_seen(self, targets: Iterable[ast.AST]) -> bool:
        for target in targets:
            for node in ast.walk(target):
                if isinstance(node, (ast.Attribute, ast.Subscript)):
                    return False
                if isinstance(node, ast.Name) and not self._hidden([node.id]):
                    return False
        return True

    def _idle_statement(self, stmt: ast.stmt) -> bool:
        if isinstance(stmt, (ast.Pass, ast.Global, ast.Nonlocal)):
            return True
        if isinstance(stmt, ast.Expr):
            return self._still(stmt.value)
        if isinstance(stmt, (ast.Assign, ast.Delete)):
            value = stmt.value if isinstance(stmt, ast.Assign) else None
            return self._still(value) and self._sets_nothing_seen(stmt.targets)
        if isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            return self._still(stmt.value) and self._sets_nothing_seen([stmt.target])
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            return self._hidden(a.asname or a.name.split(".")[0] for a in stmt.names)
        if isinstance(stmt, (*_FUNCTIONS, ast.ClassDef)):
            return self._idle_definition(stmt)
        if type(stmt).__name__ == "TypeAlias":  # its value runs when it is asked for
            return self._hidden([stmt.name.id])  # type: ignore[attr-defined]
        if isinstance(stmt, ast.Raise):
            return False
        if isinstance(stmt, ast.Assert):  # one that names nothing always holds, or never
            constant = isinstance(stmt.test, ast.Constant)
            named = any(isinstance(n, (ast.Name, *_ACTS)) for n in ast.walk(stmt.test))
            return bool(stmt.test.value) if constant else not named  # type: ignore[attr-defined]
        if isinstance(stmt, ast.Return):
            return self._returns_nothing(stmt.value)
        if isinstance(stmt, (ast.Break, ast.Continue)):
            return self.returned is not None
        return self._idle_block(stmt)

    def _returns_nothing(self, value: Optional[ast.expr]) -> bool:
        if self.returned is None:
            return False
        if isinstance(value, ast.Name):
            return value.id in self.returned
        if isinstance(value, ast.IfExp):
            given = [value.body, value.orelse]
            return self._still(value.test) and all(map(self._returns_nothing, given))
        if isinstance(value, ast.BoolOp):
            return all(map(self._returns_nothing, value.values))
        return value is None or (isinstance(value, ast.Constant) and value.value is None)

    def _idle_definition(self, stmt: Definition) -> bool:
        """A function or class nobody is handed: defining it does nothing."""
        if stmt.decorator_list or not self._hidden([stmt.name]):
            return False
        if isinstance(stmt, ast.ClassDef):
            return not stmt.bases and not stmt.keywords and self.idle(stmt.body)
        return self._still(stmt.args)

    def _idle_block(self, stmt: ast.stmt) -> bool:
        if isinstance(stmt, (ast.If, ast.While)):
            return self._still(stmt.test) and self.idle(stmt.body) and self.idle(stmt.orelse)
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            return (
                self._still(stmt.iter)
                and self._sets_nothing_seen([stmt.target])
                and self.idle(stmt.body)
                and self.idle(stmt.orelse)
            )
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            used = [item.context_expr for item in stmt.items]
            targets = [item.optional_vars for item in stmt.items if item.optional_vars]
            return self._still(*used) and self._sets_nothing_seen(targets) and self.idle(stmt.body)
        if type(stmt).__name__ in ("Try", "TryStar"):
            block: Any = stmt
            parts = [block.body, block.orelse, block.finalbody]
            return all(self.idle(p) for p in parts + [h.body for h in block.handlers])
        if type(stmt).__name__ == "Match":
            match: Any = stmt
            bound = {
                name
                for case in match.cases
                for node in ast.walk(case.pattern)
                for name in (getattr(node, "name", None), getattr(node, "rest", None))
                if name
            }
            return (
                self._still(match.subject, *(case.guard for case in match.cases))
                and (not bound or self._hidden(bound))
                and all(self.idle(case.body) for case in match.cases)
            )
        self.unread = True
        return self._still(stmt)


def _shared(function: ast.AST) -> Set[str]:
    """The names a function declares global or nonlocal for itself."""
    return {
        name
        for item in _own_nodes(function)
        if isinstance(item, (ast.Global, ast.Nonlocal))
        for name in item.names
    }


def _only_none(function: ast.AST) -> Set[str]:
    """The names a function sets to None and to nothing else."""
    nodes = list(_own_nodes(function))
    to_none: List[ast.expr] = []
    other = {n.arg for n in ast.walk(function.args) if isinstance(n, ast.arg)}  # type: ignore[attr-defined]
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            if isinstance(node.value, ast.Constant) and node.value.value is None:
                to_none += node.targets if isinstance(node, ast.Assign) else [node.target]
        other |= _captured(node)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            other.update(a.asname or a.name.split(".")[0] for a in node.names)
        elif isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
            other.add(node.name)  # what is in it sets nothing until it is called
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            if not any(node is target for target in to_none):
                other.add(node.id)
    return {t.id for t in to_none if isinstance(t, ast.Name)} - other


def _read_names(scope: ast.AST, handler: ast.AST) -> Set[str]:
    """The names of a function that code outside `handler` reads; one a function inside it,
    a lambda or a comprehension has for itself is another name."""
    found: Set[str] = set()
    stack: List[Tuple[ast.AST, FrozenSet[str]]] = [(scope, frozenset())]
    while stack:
        node, own = stack.pop()
        if node is handler:
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in own:
            found.add(node.id)
        inner = own
        if node is not scope and isinstance(node, (*_FUNCTIONS, ast.Lambda)):
            inner = (own | _names_inside(node, set(), {})[0]) - _shared(node)
        elif isinstance(node, _COMPREHENSIONS):
            stack.append((node.generators[0].iter, own))  # read around it
            inner = own | _stored_names(n for g in node.generators for n in ast.walk(g.target))
        stack.extend((child, inner) for child in ast.iter_child_nodes(node))
    return found


def does_nothing(node: Definition) -> bool:
    """A function that does nothing, or a class with methods that all do nothing."""
    if isinstance(node, ast.ClassDef):
        methods = [n for n in node.body if isinstance(n, _FUNCTIONS)]
        return bool(methods) and all(does_nothing(m) for m in methods)
    reader = _Reader(_shared(node), _only_none(node))
    return answer(reader.idle(node.body), reader.unread)


def _drops_the_error(handler: ast.ExceptHandler, scope: Optional[ast.AST]) -> bool:
    """A handler that does nothing with the error: a name it sets counts only when other
    code of the function reads it. At module and class level any name can be read."""
    seen = None if scope is None else _shared(scope) | _read_names(scope, handler)
    reader = _Reader(seen, None)
    return answer(reader.idle(handler.body), reader.unread)


def _suppress_names(tree: ast.AST) -> FrozenSet[str]:
    """The names the file gives to contextlib.suppress."""
    return frozenset(
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "contextlib"
        for alias in node.names
        if alias.name == "suppress"
    )


def _suppresses(node: ast.AST, names: FrozenSet[str]) -> bool:
    """`with suppress(OSError):` drops the error as `except OSError: pass` does."""
    if not isinstance(node, (ast.With, ast.AsyncWith)):
        return False
    called = [i.context_expr.func for i in node.items if isinstance(i.context_expr, ast.Call)]
    return any(
        (isinstance(f, ast.Name) and f.id in names)
        or (isinstance(f, ast.Attribute) and f.attr == "suppress")
        for f in called
    )


def idle_places(tree: ast.AST, module: str) -> Places:
    """What does nothing in a Python file; `module` names what is outside any function."""
    definitions: Dict[str, List[List[int]]] = {}
    silent: Dict[str, List[List[Any]]] = {}
    names = _suppress_names(tree)
    stack: List[Tuple[ast.AST, str, Optional[ast.AST]]] = [(tree, "", None)]
    while stack:
        node, name, scope = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (*_FUNCTIONS, ast.ClassDef)):
                inner = f"{name}.{child.name}" if name else child.name
                if does_nothing(child):
                    first = min([child.lineno] + [d.lineno for d in child.decorator_list])
                    last = child.end_lineno or child.lineno
                    definitions.setdefault(inner, []).append([first, last])
                stack.append((child, inner, child if isinstance(child, _FUNCTIONS) else None))
                continue
            dropped = isinstance(child, ast.ExceptHandler) and _drops_the_error(child, scope)
            if dropped or _suppresses(child, names):
                silent.setdefault(name or module, []).append([child.lineno, ""])  # type: ignore[attr-defined]
            stack.append((child, name, scope))
    return definitions, silent


def still_idle(gone: Iterable[int], before: List[List[int]], now: List[List[int]]) -> bool:
    """Whether a function of the name of a gone finding does nothing after the change.
    `before`, `now`: the ranges that did and do nothing under the name; `gone`: the lines of
    the findings that went there. Each range one of them was in had to stop being one;
    which range is left is not known, so all of them are held."""
    lines = set(gone)
    freed = [place for place in before if any(place[0] <= n <= place[1] for n in lines)]
    return len(now) > len(before) - len(freed)


def still_dropped(
    line: int, gone: Iterable[int], before: List[List[Any]], now: List[List[Any]]
) -> bool:
    """The same for the error dropped at `line`: of the places that drop the same thing, one
    for each finding that went had to go."""
    what = next((called for at, called in before if at == line), "")
    same = [at for at, called in before if called == what]
    freed = set(gone) & set(same)
    return sum(called == what for _, called in now) > len(same) - len(freed)
