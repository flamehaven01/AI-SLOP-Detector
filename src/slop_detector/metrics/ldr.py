"""Logic Density Ratio (LDR) calculator with improved accuracy."""

from __future__ import annotations

import ast
import builtins
import re
from typing import Iterator, Mapping

from slop_detector.ast_index import (
    ABSTRACT_MARKS,
    hash_text_rows,
    last_name,
    raises_not_implemented,
    source_lines,
    walk_nodes,
)
from slop_detector.models import LDRResult


def _is_docstring_stmt(node: ast.AST) -> bool:
    """A string expression statement (a docstring when it is a body's first statement)."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _is_ellipsis_stmt(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and node.value.value is Ellipsis
    )


def is_empty_function(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether a function is empty: only a docstring, pass, ..., or return None, also by
    way of a name (`x = None; return x`).

    Only the leading docstring and `...` are dropped as non-statements; any other
    expression statement (a call such as `register(x)`) is implementation.
    """
    body = list(func_node.body)
    if body and _is_docstring_stmt(body[0]):
        body = body[1:]
    body = [n for n in body if not isinstance(n, ast.Pass) and not _is_ellipsis_stmt(n)]

    if len(body) == 0:
        return True

    if len(body) == 1:
        stmt = body[0]
        if isinstance(stmt, ast.Return):
            if stmt.value is None:
                return True
            if isinstance(stmt.value, ast.Constant) and stmt.value.value is None:
                return True

    return len(body) == 2 and _returns_name_set_to_none(body[0], body[1])


def _returns_name_set_to_none(first: ast.stmt, last: ast.stmt) -> bool:
    if not isinstance(first, (ast.Assign, ast.AnnAssign)) or not isinstance(last, ast.Return):
        return False
    targets = first.targets if isinstance(first, ast.Assign) else [first.target]
    return (
        len(targets) == 1
        and isinstance(targets[0], ast.Name)
        and isinstance(last.value, ast.Name)
        and last.value.id == targets[0].id
        and isinstance(first.value, ast.Constant)
        and first.value.value is None
    )


# What a line may hold beside its placeholders: a comment, or the sign that it goes on.
_BESIDE = re.compile(r"[\s;\\]*(?:#.*)?")


def _no_code(line: str, placeholders: list[tuple[int, int]]) -> bool:
    """Whether a line holds nothing but the placeholders at these byte columns."""
    source = line.encode("utf-8")
    rest, last = [], 0
    for start, end in sorted(placeholders):
        rest.append(source[last:start])
        last = end
    return _BESIDE.fullmatch(b"".join([*rest, source[last:]]).decode("utf-8")) is not None


def placeholder_line_numbers(tree: ast.AST, lines: list[str]) -> set[int]:
    """Lines of the `pass` and `...` statements, and of a `raise NotImplementedError` that is
    all a function or module does, that share no line with other code (`if x: pass` is code; a comment
    beside the statement is not)."""
    from slop_detector.patterns.placeholder import stub_raise  # lazy: import cycle

    found: list[tuple[int, int]] = []  # first and last row of each
    beside: dict[int, list[tuple[int, int]]] = {}
    for item in walk_nodes(tree):
        node: ast.stmt | None = None
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
            node = stub_raise(item)
        elif isinstance(item, ast.stmt) and (isinstance(item, ast.Pass) or _is_ellipsis_stmt(item)):
            node = item
        if node is None:
            continue
        end, stop = node.end_lineno or node.lineno, node.end_col_offset or 0
        if end > node.lineno:
            if not _no_code(lines[end - 1], [(0, stop)]):
                continue
            stop = len(lines[node.lineno - 1].encode("utf-8"))
        found.append((node.lineno, end))
        beside.setdefault(node.lineno, []).append((node.col_offset, stop))
    clean = {row for row, places in beside.items() if _no_code(lines[row - 1], places)}
    rows: set[int] = set()
    for first, last in found:
        if first in clean:
            rows.update(range(first, last + 1))
    return rows


def _is_declaration_body(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether a body only declares: empty, or nothing but raise NotImplementedError."""
    if is_empty_function(func_node):
        return True
    body = [node for node in func_node.body if not _is_docstring_stmt(node)]
    return len(body) == 1 and raises_not_implemented(body[0])


def _module_statements(body: list[ast.stmt], top: bool = True) -> Iterator[tuple[ast.stmt, bool]]:
    """The statements that run in module scope, in order, and whether each is a direct
    statement of the module (not inside an if, try, with or loop)."""
    for stmt in body:
        yield stmt, top
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for part in ("body", "handlers", "orelse", "finalbody"):
            for item in getattr(stmt, part, []):
                nested = item.body if isinstance(item, ast.ExceptHandler) else [item]
                yield from _module_statements(nested, False)


def _bound_by(stmt: ast.stmt) -> set[str]:
    """The names a direct statement of the module gives another meaning."""
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {stmt.name}
    if isinstance(stmt, (ast.Import, ast.ImportFrom)):
        return {a.asname or a.name.split(".")[0] for a in stmt.names}
    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        nodes = (n for target in targets for n in ast.walk(target))
        return {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    return set()


class _ImportedName:
    """The names a module gives to one object of a standard module (typing.overload, ...),
    or to several that mean the same (the marks of `abc`).

    Only imports in module scope count: one inside another function names nothing here.
    A later direct statement that binds the name to something else ends it; one inside an
    `if` or `try` does not (`except ImportError: Protocol = object` is a fallback).
    """

    def __init__(self, tree: ast.AST, modules: set[str], *attrs: str) -> None:
        self.attrs = attrs
        self.names: set[str] = set()
        self.modules: set[str] = set()
        for stmt, top in _module_statements(getattr(tree, "body", [])):
            if top:
                other = _bound_by(stmt)
                self.names -= other
                self.modules -= other
            if isinstance(stmt, ast.ImportFrom) and stmt.module in modules and not stmt.level:
                self.names.update(a.asname or a.name for a in stmt.names if a.name in attrs)
                if stmt.names[0].name == "*":
                    self.names.update(attrs)
            elif isinstance(stmt, ast.Import):
                self.modules.update(a.asname or a.name for a in stmt.names if a.name in modules)

    def is_named(self, node: ast.expr) -> bool:
        """Whether an expression (subscripted or not) is that object."""
        node = node.value if isinstance(node, ast.Subscript) else node
        if isinstance(node, ast.Name):
            return node.id in self.names
        return (
            isinstance(node, ast.Attribute)
            and node.attr in self.attrs
            and isinstance(node.value, ast.Name)
            and node.value.id in self.modules
        )


class _AbstractClasses:
    """Which classes of a file can have ABCMeta as their metaclass.

    abstractmethod has no effect without it: the class can be instantiated and the empty
    body runs. A base or metaclass defined in the file is followed; a builtin and
    typing.Generic do not give it; one imported from elsewhere is taken to (its class is
    not in this file, and an abstract base in another module is the usual layout).
    """

    def __init__(self, tree: ast.AST) -> None:
        self.classes: Mapping[str, ast.ClassDef] = {
            stmt.name: stmt
            for stmt, _ in _module_statements(getattr(tree, "body", []))
            if isinstance(stmt, ast.ClassDef)
        }
        self.generic = _ImportedName(tree, {"typing", "typing_extensions"}, "Generic")

    def possible(self, node: ast.ClassDef, seen: frozenset[str] = frozenset()) -> bool:
        metaclasses = [k.value for k in node.keywords if k.arg == "metaclass"]
        for mark in node.decorator_list:  # @six.add_metaclass(ABCMeta)
            if isinstance(mark, ast.Call) and last_name(mark.func) == "add_metaclass":
                metaclasses += mark.args
        return any(self._gives(expr, seen) for expr in [*node.bases, *metaclasses])

    def _gives(self, expr: ast.expr, seen: frozenset[str]) -> bool:
        expr = expr.value if isinstance(expr, ast.Subscript) else expr
        if self.generic.is_named(expr):
            return False
        if not isinstance(expr, ast.Name):
            return True
        if expr.id in seen:
            return False
        if expr.id in self.classes:
            return self.possible(self.classes[expr.id], seen | {expr.id})
        return not hasattr(builtins, expr.id)


def _declared_methods(
    node: ast.ClassDef,
    abstract: _ImportedName,
    protocol: _ImportedName,
    abstract_classes: _AbstractClasses,
) -> list[ast.stmt]:
    """The methods of a class that only declare: of a Protocol, or abstract ones."""
    methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not any(protocol.is_named(base) for base in node.bases):
        if not abstract_classes.possible(node):
            return []
        methods = [m for m in methods if any(map(abstract.is_named, m.decorator_list))]
    return [m for m in methods if _is_declaration_body(m)]


def declared_line_numbers(tree: ast.AST) -> set[int]:
    """Lines of the signatures that only declare (3.24): abstract methods, methods of a
    Protocol, and overload signatures. The names must be those of abc and typing."""
    typing_modules = {"typing", "typing_extensions"}
    abstract = _ImportedName(tree, {"abc"}, *ABSTRACT_MARKS)
    protocol = _ImportedName(tree, typing_modules, "Protocol")
    overload = _ImportedName(tree, typing_modules, "overload")
    abstract_classes = _AbstractClasses(tree)
    rows: set[int] = set()
    for node in walk_nodes(tree):
        declared: list[ast.stmt] = []
        if isinstance(node, ast.ClassDef):
            declared = _declared_methods(node, abstract, protocol, abstract_classes)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(map(overload.is_named, node.decorator_list)) and _is_declaration_body(node):
                declared = [node]
        for item in declared:
            rows.update(range(item.lineno, (item.end_lineno or item.lineno) + 1))
    return rows


def docstring_line_numbers(tree: ast.AST) -> set[int]:
    """Line numbers of module, class, and function docstrings.

    Docstrings are prose: like comments, they are never logic lines (LDR and
    god_function both count with this).
    """
    rows: set[int] = set()
    for node in walk_nodes(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        if body and _is_docstring_stmt(body[0]):
            end = getattr(body[0], "end_lineno", None) or body[0].lineno
            rows.update(range(body[0].lineno, end + 1))
    return rows


class LDRCalculator:
    """Calculate Logic Density Ratio with smart exception handling."""

    def __init__(self, config):
        """Initialize with config."""
        self.config = config

    def calculate(self, file_path: str, content: str, tree: ast.AST) -> LDRResult:
        """Calculate LDR with improved empty function detection."""
        # P1: Empty __init__.py is a Python packaging convention, not slop.
        # Return perfect LDR so GQG is not penalised by ln(0).
        from pathlib import Path as _Path

        # Docstrings are prose, treated exactly like comments: they count neither
        # in the lines nor in the logic, so a docstring cannot change logic density.
        docstring_lines = docstring_line_numbers(tree)

        if _Path(file_path).name == "__init__.py":
            non_empty = [
                ln
                for i, ln in enumerate(source_lines(content), 1)
                if ln.strip() and not ln.strip().startswith("#") and i not in docstring_lines
            ]
            if len(non_empty) == 0:
                return LDRResult(
                    total_lines=0,
                    logic_lines=0,
                    empty_lines=0,
                    ldr_score=1.0,
                    grade="N/A",
                    is_packaging_init=True,
                )

        # Check for special file types
        is_abc_interface = self._is_abc_interface(content, tree)
        is_type_stub = file_path.endswith(".pyi")

        # Identify lines belonging to truly empty functions
        empty_func_lines: set[int] = set()
        for node in walk_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if self._is_truly_empty_function(node):
                    if (
                        hasattr(node, "lineno")
                        and hasattr(node, "end_lineno")
                        and node.end_lineno is not None
                    ):
                        empty_func_lines.update(range(node.lineno, node.end_lineno + 1))

        declared = declared_line_numbers(tree)
        total_lines = 0
        logic_lines = 0
        declaration_lines = 0

        # Use enumerate to get 1-based line numbers matching AST
        lines = source_lines(content)
        text_rows = hash_text_rows(tree, lines)
        empty_rows = empty_func_lines | placeholder_line_numbers(tree, lines)
        for i, line in enumerate(lines, 1):
            stripped = line.strip()

            # Skip empty lines, comment-only lines, and docstring lines
            comment = stripped.startswith("#") and i not in text_rows
            if not stripped or comment or i in docstring_lines:
                continue

            total_lines += 1

            if i in empty_rows:
                # An empty line; of these, some only declare.
                if is_type_stub or i in declared:
                    declaration_lines += 1
            else:
                logic_lines += 1

        empty_lines = total_lines - logic_lines
        ldr_score = logic_lines / total_lines if total_lines > 0 else 0.0

        # A declaration is not a missing body. It excuses its own lines only: an
        # empty function beside it in the same file stays empty.
        if declaration_lines and self.config.is_abc_exception_enabled():
            reduction = self.config.get("exceptions.abc_interface.penalty_reduction", 1.0)
            ldr_score = (logic_lines + declaration_lines * reduction) / total_lines

        # Determine grade
        thresholds = self.config.get_ldr_thresholds()
        grade = "F"
        for grade_name, threshold in sorted(thresholds.items(), key=lambda x: -x[1]):
            if ldr_score >= threshold:
                grade = grade_name
                break

        return LDRResult(
            total_lines=total_lines,
            logic_lines=logic_lines,
            empty_lines=empty_lines,
            ldr_score=ldr_score,
            grade=grade,
            is_abc_interface=is_abc_interface,
            is_type_stub=is_type_stub,
            declaration_lines=declaration_lines,
        )

    @staticmethod
    def _is_abc_base(base: ast.expr) -> bool:
        """Return True if an AST base node refers to ABC."""
        if isinstance(base, ast.Attribute) and base.attr == "ABC":
            return True
        if isinstance(base, ast.Name) and base.id == "ABC":
            return True
        return False

    @staticmethod
    def _is_abc_meta(value: ast.expr) -> bool:
        """Return True if a class's metaclass refers to ABCMeta."""
        return getattr(value, "attr", getattr(value, "id", "")) == "ABCMeta"

    @staticmethod
    def _has_abstract_decorator(
        func_node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> bool:
        """Return True if the function has an @abstractmethod decorator."""
        for decorator in func_node.decorator_list:
            if isinstance(decorator, ast.Name) and decorator.id == "abstractmethod":
                return True
            if isinstance(decorator, ast.Attribute) and decorator.attr == "abstractmethod":
                return True
        return False

    def _count_abc_class_methods(self, node: ast.ClassDef) -> tuple[int, int]:
        """Count (abstract_methods, total_methods) in an ABC class body."""
        abstract_count = 0
        total_count = 0
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                total_count += 1
                if self._has_abstract_decorator(item):
                    abstract_count += 1
        return abstract_count, total_count

    def _is_abc_interface(self, content: str, tree: ast.AST) -> bool:
        """Check if file is an ABC interface."""
        has_abc_import = (
            "abc.ABC" in content or "ABCMeta" in content or "from abc import" in content
        )
        if not has_abc_import:
            return False

        abstract_method_count = 0
        total_method_count = 0

        for node in walk_nodes(tree):
            if isinstance(node, ast.ClassDef):
                if any(self._is_abc_base(base) for base in node.bases) or any(
                    keyword.arg == "metaclass" and self._is_abc_meta(keyword.value)
                    for keyword in node.keywords
                ):
                    abstract, total = self._count_abc_class_methods(node)
                    abstract_method_count += abstract
                    total_method_count += total

        # If more than 50% of methods are abstract, it's an interface
        if total_method_count > 0 and abstract_method_count / total_method_count >= 0.5:
            return True
        return False

    def _is_truly_empty_function(self, func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        """Check if function is truly empty (see is_empty_function)."""
        return is_empty_function(func_node)
