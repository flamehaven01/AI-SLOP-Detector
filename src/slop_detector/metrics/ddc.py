"""Deep Dependency Check (DDC) calculator with type hint awareness."""

from __future__ import annotations

import ast
from typing import Iterable, Iterator, List, Set

from slop_detector.ast_index import (
    NOQA_BARE,
    NOQA_SPECIFIC,
    dunder_all,
    is_type_checking,
    source_lines,
    walk_nodes,
)
from slop_detector.models import DDCResult

# Modules that exist purely for type annotations and are never referenced at
# runtime (with PEP-563 `from __future__ import annotations` in effect all
# annotations are lazily evaluated strings, so their imports are invisible to
# a runtime usage scan).  Treating these like TYPE_CHECKING-guarded imports
# eliminates a systematic false-positive in the DDC usage ratio.
_ANNOTATION_ONLY_MODULES: frozenset[str] = frozenset(
    {
        "__future__",  # from __future__ import annotations
        "typing",  # Optional, Dict, List, Tuple, Any, Union, ...
        "typing_extensions",  # Annotated, Protocol, TypeAlias, ...
    }
)


_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda) + _COMPREHENSIONS


def _silences_unused_import(line: str) -> bool:
    specific = NOQA_SPECIFIC.search(line)
    return bool(NOQA_BARE.search(line) or (specific and "F401" in specific.group(0).upper()))


class DDCCalculator:
    """Calculate DDC with improved usage detection."""

    HEAVYWEIGHT_LIBS = {
        "torch",
        "tensorflow",
        "keras",
        "jax",
        "transformers",
        "sklearn",
        "scipy",
        "pandas",
        "numpy",
        "cv2",
        "PIL",
    }

    def __init__(self, config):
        """Initialize with config."""
        self.config = config

    def calculate(self, file_path: str, content: str, tree: ast.AST) -> DDCResult:
        """Calculate DDC with type hint, noqa, __all__, and TYPE_CHECKING awareness."""
        # Collect imports (alias -> library)
        imports_map, type_checking_imports = self._collect_imports(tree, content)

        # Imports that need no reader here: never flagged unused
        marked = self._collect_marked_imports(tree, content)
        marked |= self._collect_all_members(tree, imports_map)

        # All imported libraries
        all_imported_libs = set(imports_map.values())

        # Collect actual usage + annotation-only usage
        used_names, annotation_names = self._collect_usage(tree)

        # Annotation-only libs: imported and used only in type hints
        annotation_only_libs: Set[str] = set()
        for name in annotation_names:
            if name in imports_map:
                lib = imports_map[name]
                # Only exclude if NOT also used at runtime
                if lib not in {imports_map.get(n) for n in used_names}:
                    annotation_only_libs.add(lib)

        # Determine actually used libraries based on used aliases
        actually_used = set()
        for name in used_names:
            if name in imports_map:
                actually_used.add(imports_map[name])

        # A mark excuses an import nobody reads; one the code uses is counted as used
        type_checking_imports |= marked - actually_used

        # Calculate metrics
        actually_used_list = sorted(list(actually_used))
        excluded = type_checking_imports | annotation_only_libs
        unused = sorted(all_imported_libs - set(actually_used_list) - excluded)
        fake_imports = sorted(
            self.HEAVYWEIGHT_LIBS & all_imported_libs - set(actually_used_list) - excluded
        )

        # usage_ratio: fraction of runtime-expected imports that are actually used.
        # Imports that are excluded (type-checking / annotation-only / marked)
        # are excluded from BOTH numerator and denominator — they are not "unused",
        # they are simply not expected to have a runtime footprint.
        runtime_imports = all_imported_libs - excluded
        runtime_used = actually_used & runtime_imports
        total_runtime = len(runtime_imports)
        usage_ratio = len(runtime_used) / total_runtime if total_runtime > 0 else 1.0

        # Determine grade
        if usage_ratio >= 0.90:
            grade = "EXCELLENT"
        elif usage_ratio >= 0.70:
            grade = "GOOD"
        elif usage_ratio >= 0.50:
            grade = "ACCEPTABLE"
        else:
            grade = "SUSPICIOUS"

        return DDCResult(
            imported=sorted(list(all_imported_libs)),
            actually_used=actually_used_list,
            unused=unused,
            fake_imports=fake_imports,
            type_checking_imports=sorted(list(type_checking_imports)),
            usage_ratio=usage_ratio,
            grade=grade,
            runtime_import_count=total_runtime,
        )

    def _collect_imports(self, tree: ast.AST, content: str) -> tuple[dict[str, str], Set[str]]:
        """Collect imports mapping alias->lib, separating TYPE_CHECKING imports."""
        imports_map = {}
        type_checking_imports = set()

        # Check if we're inside TYPE_CHECKING block
        for node in walk_nodes(tree):
            # Detect TYPE_CHECKING block
            if isinstance(node, ast.If):
                if is_type_checking(node.test):
                    # Collect imports from TYPE_CHECKING block (its else branch runs)
                    for item in (n for stmt in node.body for n in ast.walk(stmt)):
                        if isinstance(item, ast.Import):
                            for alias in item.names:
                                type_checking_imports.add(alias.name.split(".")[0])
                        elif isinstance(item, ast.ImportFrom):
                            if item.module:
                                type_checking_imports.add(item.module.split(".")[0])
                    continue

            # Regular imports
            if isinstance(node, ast.Import):
                for alias in node.names:
                    lib = alias.name.split(".")[0]
                    if lib in _ANNOTATION_ONLY_MODULES:
                        type_checking_imports.add(lib)
                        continue
                    name_to_use = alias.asname or alias.name.split(".")[0]

                    if lib not in type_checking_imports:
                        imports_map[name_to_use] = lib

            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    lib = node.module.split(".")[0]
                    if lib in _ANNOTATION_ONLY_MODULES:
                        type_checking_imports.add(lib)
                    else:
                        for alias in node.names:
                            name_to_use = alias.asname or alias.name
                            if alias.name == "*":
                                name_to_use = f"{node.module}.*"  # no name of its own
                            if lib not in type_checking_imports:
                                imports_map[name_to_use] = lib

        return imports_map, type_checking_imports

    @staticmethod
    def _collect_marked_imports(tree: ast.AST, content: str) -> Set[str]:
        """Return libs whose import says that nobody has to read it here: `# noqa` for F401
        or for every rule, on any line of the statement; a name renamed to itself
        (`x as x`), which re-exports it; and `*`, whose names this file does not show."""
        marked: Set[str] = set()
        lines = source_lines(content)
        for node in walk_nodes(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            silenced = any(map(_silences_unused_import, lines[node.lineno - 1 : node.end_lineno]))
            for alias in node.names:
                if silenced or alias.name in ("*", alias.asname):
                    module = alias.name if isinstance(node, ast.Import) else node.module or ""
                    marked.add(module.split(".")[0])
        return marked

    @staticmethod
    def _collect_all_members(tree: ast.AST, imports_map: dict[str, str]) -> Set[str]:
        """Return libs whose alias is listed in __all__ (re-exported)."""
        if not isinstance(tree, ast.Module):
            return set()
        return {imports_map[name] for name, _ in dunder_all(tree) if name in imports_map}

    def _collect_usage(self, tree: ast.AST) -> tuple[Set[str], Set[str]]:
        """Collect actual library usage and annotation-only usage.

        Returns:
            (used, annotation_used) — names used at runtime vs only in annotations.
        """
        visitor = UsageCollector()
        visitor.visit(tree)
        return visitor.used, visitor.annotation_used


def _type_arguments(function: str, call: ast.Call) -> List[ast.expr]:
    """The arguments of a call to `typing` that are types, so a string there names one."""
    if function == "cast":
        return call.args[:1]
    if function == "NewType":
        return call.args[1:]
    if function == "TypeVar":
        named = [k.value for k in call.keywords if k.arg in ("bound", "default")]
        return call.args[1:] + named
    fields = call.args[1] if len(call.args) > 1 else None
    if function == "TypedDict" and isinstance(fields, ast.Dict):
        return fields.values
    if function == "NamedTuple" and isinstance(fields, (ast.List, ast.Tuple)):
        return [f.elts[1] for f in fields.elts if isinstance(f, ast.Tuple) and len(f.elts) == 2]
    return []


def _is_index(node: ast.AST) -> bool:
    return type(node).__name__ == "Index"  # Python 3.8 wraps the subscript in one


def _branch_statements(branch: List[ast.stmt]) -> Iterator[ast.stmt]:
    """The statements of one branch, those of an `if` or `try` inside it included."""
    for stmt in branch:
        yield stmt
        if isinstance(stmt, (ast.If, ast.Try)):
            for inner in _branches(stmt):
                yield from _branch_statements(inner)


def _branches(node: ast.stmt) -> List[List[ast.stmt]]:
    if isinstance(node, ast.If):
        return [node.body, node.orelse]
    if isinstance(node, ast.Try):
        return [node.body + node.orelse] + [handler.body for handler in node.handlers]
    return []


def _fallback_names(node: ast.stmt) -> Set[str]:
    """Names that one branch of an `if` or `try` imports and another defines."""
    imported: List[Set[str]] = []
    defined: List[Set[str]] = []
    for branch in _branches(node):
        imported.append(set())
        defined.append(set())
        for stmt in _branch_statements(branch):
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                imported[-1].update(a.asname or a.name.split(".")[0] for a in stmt.names)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined[-1].add(stmt.name)
    return {
        name
        for i, names in enumerate(imported)
        for j, others in enumerate(defined)
        if i != j
        for name in names & others
    }


def _own_nodes(function: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a function's body that share its scope."""
    body = getattr(function, "body", [])
    stack = list(body) if isinstance(body, list) else [body]
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, _SCOPES):
            stack.extend(ast.iter_child_nodes(node))


def _stored_names(nodes: Iterable[ast.AST]) -> Set[str]:
    return {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def _hidden_in(function: ast.AST, hidden: Set[str]) -> Set[str]:
    """The names that inside a function are not those of the module, given the ones hidden
    around it: its parameters and what it binds, unless it imports them or declares them
    global."""
    args = function.args  # type: ignore[attr-defined]
    local = {a.arg for a in getattr(args, "posonlyargs", []) + args.args + args.kwonlyargs}
    local.update(a.arg for a in (args.vararg, args.kwarg) if a)
    nodes = list(_own_nodes(function))
    local |= _stored_names(nodes)
    module: Set[str] = set()
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            local.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            local.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            module.update(a.asname or a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.Global):
            module.update(node.names)
    return (hidden | local) - module


class UsageCollector(ast.NodeVisitor):
    """Visitor to collect name usage excluding type annotations."""

    def __init__(self):
        self.used = set()
        self.annotation_used: Set[str] = set()  # names used only in annotations
        self.in_annotation = False
        self.strings_are_types = False
        self.typing_names: dict[str, str] = {}  # name here -> name in typing
        self.typing_modules: Set[str] = set()
        self.hidden: Set[str] = set()  # names of the enclosing functions, not the module's

    def _visit_as(self, node, in_annotation: bool, strings_are_types: bool):
        if node is None:
            return
        outer = self.in_annotation, self.strings_are_types
        self.in_annotation, self.strings_are_types = in_annotation, strings_are_types
        self.visit(node)
        self.in_annotation, self.strings_are_types = outer

    def _visit_annotation(self, node):
        self._visit_as(node, True, True)

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name in ("typing", "typing_extensions"):
                self.typing_modules.add(alias.asname or alias.name)

    def visit_ImportFrom(self, node):
        if node.module in ("typing", "typing_extensions"):
            self.typing_names.update({a.asname or a.name: a.name for a in node.names})

    def _typing_name(self, node) -> str:
        """The name in `typing` that an expression refers to, or ""."""
        if isinstance(node, ast.Name):
            return self.typing_names.get(node.id, "")
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            return node.attr if node.value.id in self.typing_modules else ""
        return ""

    def _visit_branches(self, node):
        """A function or class that stands in for a failed import is the same offer of an
        optional name as `yaml = None`."""
        self.used |= _fallback_names(node)
        self.generic_visit(node)

    visit_If = visit_Try = _visit_branches  # noqa: N815

    def _visit_hiding(self, hidden: Set[str], nodes: Iterable[ast.AST]):
        outer, self.hidden = self.hidden, hidden
        for node in nodes:
            self.visit(node)
        self.hidden = outer

    def visit_FunctionDef(self, node):
        """Everything of a function but its annotations runs: decorators, defaults, body.
        Only the body sees its parameters."""
        self._visit_annotation(node.returns)
        for child in [node.args, *node.decorator_list, *getattr(node, "type_params", [])]:
            self.visit(child)
        self._visit_hiding(_hidden_in(node, self.hidden), node.body)

    def visit_Lambda(self, node):
        self.visit(node.args)
        self._visit_hiding(_hidden_in(node, self.hidden), [node.body])

    def _visit_comprehension(self, node):
        """The first iterable is read outside; the targets are seen only inside."""
        self.visit(node.generators[0].iter)
        targets = _stored_names(n for g in node.generators for n in ast.walk(g.target))
        parts = [n for g in node.generators for n in [g.target, g.iter, *g.ifs]]
        results = [getattr(node, f) for f in ("elt", "key", "value") if hasattr(node, f)]
        self._visit_hiding(self.hidden | targets, parts + results)

    visit_ListComp = _visit_comprehension  # noqa: N815
    visit_SetComp = _visit_comprehension  # noqa: N815
    visit_DictComp = _visit_comprehension  # noqa: N815
    visit_GeneratorExp = _visit_comprehension  # noqa: N815

    def visit_AsyncFunctionDef(self, node):  # noqa: N815
        """Visit async function definition (same as regular function)."""
        return self.visit_FunctionDef(node)

    def visit_arg(self, node):
        self._visit_annotation(node.annotation)

    def visit_AnnAssign(self, node):
        self._visit_annotation(node.annotation)
        self.visit(node.target)
        is_type = self._typing_name(node.annotation) == "TypeAlias"
        self._visit_as(node.value, self.in_annotation, is_type)

    def visit_TypeVar(self, node):
        """`def f[T: os.PathLike]` (Python 3.12): a bound is evaluated only when asked for."""
        self._visit_annotation(node.bound)
        self._visit_annotation(getattr(node, "default_value", None))

    def visit_TypeAlias(self, node):
        """`type P = os.PathLike`: nor is its value."""
        for child in [node.name, *node.type_params]:
            self.visit(child)
        self._visit_annotation(node.value)

    def visit_Constant(self, node):
        """A type written as a string: `p: "os.PathLike"`, `TypeVar("T", bound="os.PathLike")`."""
        if self.strings_are_types and isinstance(node.value, str):
            try:
                self._visit_annotation(ast.parse(node.value, mode="eval"))
            except (SyntaxError, ValueError):
                pass  # text, not a type

    def visit_Subscript(self, node):
        base = node.value
        name = self._typing_name(base)
        types = self.strings_are_types or bool(name)
        if self.in_annotation and not name:
            name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
        elif not name:
            return self.generic_visit(node)  # an item, `data["os"]`
        self.visit(base)
        items = getattr(node.slice, "value", node.slice) if _is_index(node.slice) else node.slice
        first = items.elts[0] if isinstance(items, ast.Tuple) and items.elts else items
        for item in items.elts if isinstance(items, ast.Tuple) else [items]:
            # the strings of Literal are values; Annotated holds one type, then anything
            is_type = types and name != "Literal" and (name != "Annotated" or item is first)
            self._visit_as(item, self.in_annotation, is_type)

    def visit_Name(self, node):
        """A read, an assignment (`yaml = None`, see MATH_MODELS) or a `del`."""
        if node.id in self.hidden:
            return
        if self.in_annotation:
            self.annotation_used.add(node.id)
        else:
            self.used.add(node.id)

    def visit_Call(self, node):
        """A call runs, also inside an annotation (`Annotated[int, os.getenv("X")]`)."""
        self._visit_as(node.func, False, False)
        for child in [*node.args, *node.keywords]:
            self._visit_as(child, self.in_annotation, False)
        for argument in _type_arguments(self._typing_name(node.func), node):
            self._visit_as(argument, self.in_annotation, True)
