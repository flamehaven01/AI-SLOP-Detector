"""Deep Dependency Check (DDC) calculator with type hint awareness."""

from __future__ import annotations

import ast
from contextlib import contextmanager
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple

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
        # Collect imports (alias -> the libraries that supply it)
        imports_map, own_libs, type_checking_imports = self._collect_imports(tree, content)

        # Imports that need no reader here: never flagged unused
        marked = self._collect_marked_imports(tree, content)
        marked |= self._collect_all_members(tree, imports_map)

        # All imported libraries
        all_imported_libs = set().union(*imports_map.values()) | own_libs

        # Collect actual usage + annotation-only usage
        usage = self._collect_usage(tree)

        # Determine actually used libraries based on used aliases
        actually_used = _suppliers(usage.used, imports_map)
        actually_used |= usage.used_libs & own_libs

        # Annotation-only libs: imported and used only in type hints
        in_hints = _suppliers(usage.annotation_used, imports_map)
        # Only exclude if NOT also used at runtime
        annotation_only_libs = (in_hints | usage.annotation_libs & own_libs) - actually_used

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

    def _collect_imports(
        self, tree: ast.AST, content: str
    ) -> tuple[Dict[str, Set[str]], Set[str], Set[str]]:
        """The imports of the module, alias -> its libs, the libs its functions import for
        themselves, and the TYPE_CHECKING imports."""
        imports_map: Dict[str, Set[str]] = {}
        own_libs: Set[str] = set()
        type_checking_imports = set()
        own = {  # (import statement, name) pairs that bind a name of a function
            (id(node), name)
            for function in walk_nodes(tree)
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
            for node, name, _ in _own_imports(function)
        }

        def add(node: ast.AST, name: str, lib: str) -> None:
            if (id(node), name) in own:
                own_libs.add(lib)
            else:
                imports_map.setdefault(name, set()).add(lib)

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
                        add(node, name_to_use, lib)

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
                                add(node, name_to_use, lib)

        return imports_map, own_libs, type_checking_imports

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
    def _collect_all_members(tree: ast.AST, imports_map: Dict[str, Set[str]]) -> Set[str]:
        """Return libs whose alias is listed in __all__ (re-exported)."""
        if not isinstance(tree, ast.Module):
            return set()
        return _suppliers((name for name, _ in dunder_all(tree)), imports_map)

    def _collect_usage(self, tree: ast.AST) -> UsageCollector:
        """What the code reads at runtime, and what only its annotations name."""
        visitor = UsageCollector()
        visitor.visit(tree)
        return visitor


# Functions of `typing`: where a type stands among the arguments, and its keywords.
_TYPE_ARGUMENTS: Dict[str, Tuple[slice, Tuple[str, ...]]] = {
    "ForwardRef": (slice(0, 1), ("arg",)),
    "NamedTuple": (slice(1, 2), ("fields",)),
    "NewType": (slice(1, 2), ("tp",)),
    "ParamSpec": (slice(0, 0), ("bound", "default")),
    "TypeAliasType": (slice(1, 2), ("value",)),
    "TypeVar": (slice(1, None), ("bound", "default")),
    "TypeVarTuple": (slice(0, 0), ("default",)),
    "TypedDict": (slice(1, 2), ("fields",)),
    "assert_type": (slice(1, 2), ("typ",)),
    "cast": (slice(0, 1), ("typ",)),
}


def _type_arguments(function: str, call: ast.Call) -> List[ast.expr]:
    """The arguments of a call to `typing` that are types, so a string there names one."""
    if function not in _TYPE_ARGUMENTS:
        return []
    places, keywords = _TYPE_ARGUMENTS[function]
    found = call.args[places] + [k.value for k in call.keywords if k.arg in keywords]
    if function == "TypedDict":
        return [
            value for fields in found if isinstance(fields, ast.Dict) for value in fields.values
        ]
    if function == "NamedTuple":
        pairs = [f for fs in found if isinstance(fs, (ast.List, ast.Tuple)) for f in fs.elts]
        return [
            f.elts[1] for f in pairs if isinstance(f, (ast.List, ast.Tuple)) and len(f.elts) == 2
        ]
    return found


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


def _suppliers(names: Iterable[str], imports_map: Dict[str, Set[str]]) -> Set[str]:
    """The libraries the names come from: more than one where a `try` or an `if` picks one."""
    return {lib for name in names for lib in imports_map.get(name, ())}


def _own_nodes(function: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a function's body that share its scope."""
    body = getattr(function, "body", [])
    stack = list(body) if isinstance(body, list) else [body]
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, _COMPREHENSIONS):  # `(os := x)` in one binds outside it
            stack.extend(n.target for n in ast.walk(node) if isinstance(n, ast.NamedExpr))
        elif not isinstance(node, _SCOPES):
            stack.extend(ast.iter_child_nodes(node))


def _own_imports(function: ast.AST) -> Iterator[Tuple[ast.AST, str, Optional[str]]]:
    """(statement, name, library) of each name a function imports for itself; the library is
    None for `from . import x`."""
    nodes = list(_own_nodes(function))
    shared = {name for n in nodes if isinstance(n, ast.Global) for name in n.names}
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = alias.asname or alias.name
                module: Optional[str] = node.module if isinstance(node, ast.ImportFrom) else None
                if isinstance(node, ast.Import):
                    name, module = alias.asname or alias.name.split(".")[0], alias.name
                if name not in shared:
                    yield node, name, module.split(".")[0] if module else None


def _stored_names(nodes: Iterable[ast.AST]) -> Set[str]:
    return {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def _captured(node: ast.AST) -> Set[str]:
    """The names a pattern of a `match` binds; it holds them as text, not as names."""
    if type(node).__name__ not in ("MatchAs", "MatchStar", "MatchMapping"):
        return set()
    return {n for n in (getattr(node, "name", None), getattr(node, "rest", None)) if n}


def _parameters(function: ast.AST) -> List[ast.arg]:
    args = function.args  # type: ignore[attr-defined]
    named = getattr(args, "posonlyargs", []) + args.args + args.kwonlyargs
    return named + [a for a in (args.vararg, args.kwarg) if a]


def _names_inside(
    function: ast.AST, hidden: Set[str], imported: Dict[str, Set[str]]
) -> Tuple[Set[str], Dict[str, Set[str]]]:
    """What the names mean inside a function, given what they mean around it: those that are
    no import (its parameters and what it binds) and those that are an import of a function,
    with its libraries. Any other is a name of the module."""
    local = {a.arg for a in _parameters(function)}
    nodes = list(_own_nodes(function))
    local |= _stored_names(nodes)
    module: Set[str] = set()
    around: Set[str] = set()
    for node in nodes:
        local |= _captured(node)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            local.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            local.add(node.name)
        elif isinstance(node, ast.Global):
            module.update(node.names)
        elif isinstance(node, ast.Nonlocal):
            around.update(node.names)
    own: Dict[str, Set[str]] = {}
    for _, name, lib in _own_imports(function):
        own.setdefault(name, set()).update({lib} if lib else ())
    local -= around | module | set(own)
    kept = {n: libs for n, libs in imported.items() if n not in local | module}
    return (hidden | local) - module - set(own), {**kept, **own}


class UsageCollector(ast.NodeVisitor):
    """Visitor to collect name usage excluding type annotations."""

    def __init__(self):
        self.used = set()
        self.annotation_used: Set[str] = set()  # names used only in annotations
        self.used_libs: Set[str] = set()  # the same for what a function imports itself
        self.annotation_libs: Set[str] = set()
        self.in_annotation = False
        self.strings_are_types = False
        self.typing_names: dict[str, str] = {}  # name here -> name in typing
        self.typing_modules: Set[str] = set()
        self.hidden: Set[str] = set()  # names of the enclosing functions, not the module's
        self.imported: Dict[str, Set[str]] = {}  # names they import -> libraries
        self.class_names: Optional[Set[str]] = None  # bound so far, directly in a class body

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

    def _visit_hiding(
        self,
        hidden: Set[str],
        nodes: Iterable[ast.AST],
        imported: Optional[Dict[str, Set[str]]] = None,
    ):
        outer = self.hidden, self.imported, self.class_names
        self.hidden, self.class_names = hidden, None  # a class body is not seen from inside
        self.imported = self.imported if imported is None else imported
        for node in nodes:
            self.visit(node)
        self.hidden, self.imported, self.class_names = outer

    def _visit_body(self, function: ast.AST, body: Iterable[ast.AST]):
        hidden, imported = _names_inside(function, self.hidden, self.imported)
        self._visit_hiding(hidden, body, imported)

    def visit_ClassDef(self, node):
        """A name the class body has bound is its own from there on; before that, and in its
        methods, it is the one outside (`json = json`)."""
        for decorator in node.decorator_list:
            self.visit(decorator)
        with self._type_parameters(node):
            for child in [*node.bases, *node.keywords]:
                self.visit(child)
            self._visit_class_body(node)

    def _visit_class_body(self, node):
        outer, self.class_names = self.class_names, set()
        for stmt in node.body:
            self.visit(stmt)
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.class_names.add(stmt.name)
            elif isinstance(stmt, (ast.Assign, ast.AugAssign)) or getattr(stmt, "value", None):
                self.class_names |= _stored_names(ast.walk(stmt))
        self.class_names = outer

    @contextmanager
    def _type_parameters(self, node: ast.AST) -> Iterator[None]:
        """`def f[T]` (Python 3.12) gives the name to its annotations and its body, as `class`
        and `type` do; decorators and default values are outside."""
        parameters = getattr(node, "type_params", [])
        outer, self.hidden = self.hidden, self.hidden | {p.name for p in parameters}
        for parameter in parameters:
            self.visit(parameter)
        yield
        self.hidden = outer

    def visit_FunctionDef(self, node):
        """Everything of a function but its annotations runs: decorators, defaults, body.
        Only the body sees its parameters."""
        defaults = [*node.args.defaults, *filter(None, node.args.kw_defaults)]
        for child in [*node.decorator_list, *defaults]:
            self.visit(child)
        with self._type_parameters(node):
            for parameter in _parameters(node):
                self.visit(parameter)
            self._visit_annotation(node.returns)
            self._visit_body(node, node.body)

    def visit_Lambda(self, node):
        self.visit(node.args)
        self._visit_body(node, [node.body])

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
        """`def f[T: os.PathLike]` (Python 3.12): a bound is evaluated only when asked for, and
        so is the default of any kind of type parameter (3.13)."""
        self._visit_annotation(getattr(node, "bound", None))
        self._visit_annotation(getattr(node, "default_value", None))

    visit_TypeVarTuple = visit_ParamSpec = visit_TypeVar  # noqa: N815

    def visit_TypeAlias(self, node):
        """`type P = os.PathLike`: nor is its value."""
        self.visit(node.name)
        with self._type_parameters(node):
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
        if self.class_names is not None and (
            node.id in self.class_names or isinstance(node.ctx, ast.Store)
        ):
            return
        if node.id in self.hidden:
            return
        if node.id in self.imported:
            libs = self.annotation_libs if self.in_annotation else self.used_libs
            libs |= self.imported[node.id]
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
