"""Deep Dependency Check (DDC) calculator with type hint awareness."""

from __future__ import annotations

import ast
from typing import Set

from slop_detector.ast_index import (
    NOQA_BARE,
    NOQA_SPECIFIC,
    dunder_all,
    is_type_checking,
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
        lines = content.split("\n")  # as ast counts them: splitlines() also breaks at a form feed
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


class UsageCollector(ast.NodeVisitor):
    """Visitor to collect name usage excluding type annotations."""

    def __init__(self):
        self.used = set()
        self.annotation_used: Set[str] = set()  # names used only in annotations
        self.in_annotation = False

    def _visit_annotation(self, node):
        if node is None:
            return
        outer, self.in_annotation = self.in_annotation, True
        self.visit(node)
        self.in_annotation = outer

    def visit_FunctionDef(self, node):
        """Everything of a function but its annotations runs: decorators, defaults, body."""
        self._visit_annotation(node.returns)
        for child in ast.iter_child_nodes(node):
            if child is not node.returns:
                self.visit(child)

    def visit_AsyncFunctionDef(self, node):  # noqa: N815
        """Visit async function definition (same as regular function)."""
        return self.visit_FunctionDef(node)

    def visit_arg(self, node):
        self._visit_annotation(node.annotation)

    def visit_AnnAssign(self, node):
        self._visit_annotation(node.annotation)
        self.visit(node.target)
        if node.value:
            self.visit(node.value)

    def visit_Constant(self, node):
        """An annotation written as a string: `p: "os.PathLike"`."""
        if self.in_annotation and isinstance(node.value, str):
            try:
                self.visit(ast.parse(node.value, mode="eval"))
            except (SyntaxError, ValueError):
                pass  # text, not a type

    def visit_Subscript(self, node):
        base = node.value
        name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
        if self.in_annotation and name == "Literal":
            self.visit(base)  # its strings are values, not types
        else:
            self.generic_visit(node)

    def visit_Name(self, node):
        """A read, an assignment (`yaml = None`, see MATH_MODELS) or a `del`."""
        if self.in_annotation:
            self.annotation_used.add(node.id)
        else:
            self.used.add(node.id)
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name):
            if self.in_annotation:
                self.annotation_used.add(node.value.id)
            else:
                self.used.add(node.value.id)
        self.generic_visit(node)

    def visit_Call(self, node):
        # Always count function calls as usage
        if isinstance(node.func, ast.Name):
            self.used.add(node.func.id)
        elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            self.used.add(node.func.value.id)
        self.generic_visit(node)
