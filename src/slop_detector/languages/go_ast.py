"""Go rules read from the tree-sitter-go syntax tree (3.23.2).

Syntax only (L1): a call result discarded with the blank identifier is
reported without knowing whether the value is an error, and an empty method
without knowing whether it implements an interface; both need types.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import tree_sitter_go as _tsgo
    from tree_sitter import Language, Parser

    _LANG: Any = Language(_tsgo.language())
    AVAILABLE = True
except ImportError:  # the [go] extra is not installed (or Python < 3.10)
    _LANG = None
    AVAILABLE = False

# fmt functions that write to standard output; the F forms only when their first
# argument is os.Stdout
_STDOUT_PRINTS = frozenset({"Print", "Println", "Printf"})
_WRITER_PRINTS = frozenset({"Fprint", "Fprintln", "Fprintf"})
_DECLARATIONS = ("function_declaration", "method_declaration")
_FUNCTIONS = _DECLARATIONS + ("func_literal",)

Hit = Tuple[str, int]  # (rule id, 1-based line)


def parse(data: bytes) -> Optional[Any]:
    """The root node of `data`, or None when the parser reports a syntax error."""
    root = Parser(_LANG).parse(data).root_node
    return None if root.has_error else root


def ast_rules(root: Any, data: bytes) -> Tuple[List[Hit], List[Tuple[int, int]]]:
    """(rule hits, (start line, span) of every declared function with a body).

    One hit per rule and line, as the regex reader reports them.
    """
    names = _import_names(root, data)
    hits: Dict[Hit, None] = {}
    functions: List[Tuple[int, int]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        rule = _rule(node, data, names, functions)
        if rule:
            hits[(rule, node.start_point[0] + 1)] = None
        stack.extend(reversed(node.children))
    return list(hits), functions


def _rule(node: Any, data: bytes, names: Dict[str, str], functions: List[Tuple[int, int]]) -> str:
    kind = node.type
    if kind in _DECLARATIONS:
        return _declaration(node, functions)
    if kind in ("assignment_statement", "short_var_declaration"):
        return "go_ignored_error" if _discards_call(node, "left", "right", data) else ""
    if kind == "var_spec":
        return "go_ignored_error" if _discards_untyped_var(node, data) else ""
    if kind == "call_expression":
        return _call_rule(node, data, names)
    return ""


def _declaration(node: Any, functions: List[Tuple[int, int]]) -> str:
    body = node.child_by_field_name("body")
    if body is None:  # a declaration implemented elsewhere (assembly, linkname)
        return ""
    start = node.start_point[0]
    functions.append((start + 1, body.end_point[0] - start + 1))
    # statements sit in the block (tree-sitter-go 0.23) or in its statement_list
    # (0.25); a comment is a child of the block in both
    empty = all(c.type == "comment" for c in body.named_children)
    return "go_empty_func" if empty else ""


def _text(node: Any, data: bytes) -> str:
    return data[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _items(node: Optional[Any]) -> List[Any]:
    if node is None:
        return []
    return list(node.named_children) if node.type == "expression_list" else [node]


def _discards_call(node: Any, left: str, right: str, data: bytes) -> bool:
    """`v, _ = f()`, `v, _ := f()`, `_ = f()`: the last target is blank and the
    value is one call."""
    targets = _items(node.child_by_field_name(left))
    values = _items(node.child_by_field_name(right))
    return (
        bool(targets)
        and _text(targets[-1], data) == "_"
        and len(values) == 1
        and _is_call(values[0])
    )


def _is_call(node: Any) -> bool:
    """A call by its syntax. `(T)(x)` is a conversion; `F[T](x)` is read as a call,
    since the parser cannot tell a generic call from a conversion. A conversion
    written like a call (`io.Writer(nil)`) needs types to tell apart (L2)."""
    if node.type == "call_expression":
        function = node.child_by_field_name("function")
        return function is None or function.type != "parenthesized_expression"
    if node.type == "type_conversion_expression":
        kind = node.child_by_field_name("type")
        return kind is not None and kind.type == "generic_type"
    return False


def _discards_untyped_var(node: Any, data: bytes) -> bool:
    """`var _ = f()`; a typed `var _ T = ...` is not a discarded result."""
    if node.child_by_field_name("type") is not None:
        return False
    targets = node.children_by_field_name("name")
    values = _items(node.child_by_field_name("value"))
    return (
        bool(targets)
        and _text(targets[-1], data) == "_"
        and len(values) == 1
        and _is_call(values[0])
    )


def _call_rule(node: Any, data: bytes, names: Dict[str, str]) -> str:
    function = node.child_by_field_name("function")
    if function is None:
        return ""
    if function.type == "identifier" and _text(function, data) == "panic":
        # the built-in, unless an enclosing function declares the name
        return "" if _declared_locally(node, "panic", data) else "go_panic"
    if function.type == "selector_expression" and _prints_to_stdout(node, function, data, names):
        return "go_fmt_print"
    return ""


def _prints_to_stdout(call: Any, function: Any, data: bytes, names: Dict[str, str]) -> bool:
    """`fmt.Println(...)` through the file's fmt import (alias-aware, not shadowed),
    or `fmt.Fprint*(os.Stdout, ...)`."""
    package = function.child_by_field_name("operand")
    field = function.child_by_field_name("field")
    if package is None or field is None or package.type != "identifier":
        return False
    alias, name = _text(package, data), _text(field, data)
    if names.get(alias) != "fmt" or _declared_locally(call, alias, data):
        return False
    if name in _STDOUT_PRINTS:
        return True
    return name in _WRITER_PRINTS and _writes_stdout(call, data, names)


def _writes_stdout(call: Any, data: bytes, names: Dict[str, str]) -> bool:
    arguments = call.child_by_field_name("arguments")
    first = (
        arguments.named_children[0] if arguments is not None and arguments.named_children else None
    )
    if first is None or first.type != "selector_expression":
        return False
    package = first.child_by_field_name("operand")
    field = first.child_by_field_name("field")
    if package is None or field is None or _text(field, data) != "Stdout":
        return False
    alias = _text(package, data)
    return names.get(alias) == "os" and not _declared_locally(call, alias, data)


def _import_names(root: Any, data: bytes) -> Dict[str, str]:
    """{name used in this file: import path} for the imports of the file (a
    dot or blank import is left out)."""
    names: Dict[str, str] = {}
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type == "import_spec":
            path_node = node.child_by_field_name("path")
            if path_node is None:
                continue
            path = _text(path_node, data).strip('"`')
            alias = node.child_by_field_name("name")
            name = _text(alias, data) if alias is not None else path.rsplit("/", 1)[-1]
            if name not in (".", "_"):
                names[name] = path
        elif node.type in ("source_file", "import_declaration", "import_spec_list"):
            stack.extend(node.children)
    return names


def _declared_locally(node: Any, name: str, data: bytes) -> bool:
    """True when an enclosing function declares `name` as a parameter or a
    variable (the package or built-in name is shadowed there). Names are collected
    per function, not per block or position, so a local declaration anywhere in
    the function hides every use of the name in it: a missed finding, never an
    extra one. Package-level declarations are not resolved (L1)."""
    scope = node.parent
    while scope is not None:
        if scope.type in _FUNCTIONS and name in _local_names(scope, data):
            return True
        scope = scope.parent
    return False


def _local_names(function: Any, data: bytes) -> Set[str]:
    found: Set[str] = set()
    stack = list(function.children)
    while stack:
        node = stack.pop()
        if node.type in _FUNCTIONS:
            continue  # a nested function has its own scope
        if node.type in ("parameter_declaration", "variadic_parameter_declaration"):
            found.update(_text(n, data) for n in node.children_by_field_name("name"))
        elif node.type == "short_var_declaration":
            found.update(_text(n, data) for n in _items(node.child_by_field_name("left")))
        elif node.type in ("var_spec", "const_spec"):
            found.update(_text(n, data) for n in node.children_by_field_name("name"))
        else:
            stack.extend(node.children)
    return found
