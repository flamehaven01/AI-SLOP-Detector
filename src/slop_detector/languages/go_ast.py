"""Go rules read from the tree-sitter-go syntax tree (3.23.2).

Syntax only (L1): a call result discarded with the blank identifier is
reported without knowing whether the value is an error, and an empty method
without knowing whether it implements an interface; both need types.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from slop_detector.languages.js_facts import inner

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
    return inner(node) if node.type == "expression_list" else [node]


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
    first = next(iter(inner(arguments)), None) if arguments is not None else None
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
    extra one. What a `range`, a type switch or a `select` case declares holds in
    its block only (declaration). Package-level declarations are not resolved (L1)."""
    scope = node.parent
    while scope is not None:
        if scope.type in _FUNCTIONS and name in _local_names(scope, data):
            return True
        scope = scope.parent
    return declaration(node, name) is not None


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


_TYPE_CASES = frozenset({"type_case", "default_case"})
# what holds statements: tree-sitter-go 0.23 has no statement_list, they sit in its parent
_BLOCKS = _TYPE_CASES | {"statement_list", "block", "expression_case", "communication_case"}
_SPECS = frozenset({"short_var_declaration", "var_spec", "const_spec", "type_spec"})
_DECLARING = frozenset(
    {"var_declaration", "const_declaration", "type_declaration", "var_spec_list"}
    | {"labeled_statement"}
)


def declaration(node: Any, name: str) -> Optional[Any]:
    """The node that declares what `name` means at `node`: a parameter or result, a `:=`, a
    `var`, `const` or `type`, a loop head, a type switch or a `select` case around it, in
    its block and before it. None for a name of the package or a built-in."""
    inside, scope = node, node.parent
    while scope is not None:
        found = _declared_in(scope, inside, node.start_byte, name)
        if found is not None and found.type == "short_var_declaration":
            left = _items(found.child_by_field_name("left"))
            return set_by_statement(next(n for n in left if _name(n) == name))
        if found is not None:
            return found
        inside, scope = scope, scope.parent
    return None


def set_by_statement(target: Any) -> Optional[Any]:
    """The declaration of the variable a statement sets through the identifier `target`. A
    `:=` declares it, unless its block has done so before: then it sets that one."""
    statement = target.parent
    if statement is not None and statement.type == "expression_list":
        statement = statement.parent
    if statement is None or not _new(statement):
        return declaration(target, _name(target))
    inside, block = statement, statement.parent
    while block is not None and block.type == "labeled_statement":
        inside, block = block, block.parent
    found = None
    if block is not None and block.type in _BLOCKS:
        found = _declared_in(block, inside, target.start_byte, _name(target))
        body = block.parent if block.type == "statement_list" else block
        if found is None and body.type == "block" and body.parent.type in _FUNCTIONS:
            # the parameters and results belong to the block of the body
            found = _declared_in(body.parent, body, target.start_byte, _name(target))
    return found if found is not None else statement


def _declared_in(scope: Any, inside: Any, at: int, name: str) -> Optional[Any]:
    """What `scope` itself declares as `name` for the code at byte `at`, in its child `inside`."""
    kind = scope.type
    given: List[Any] = []
    if kind in _BLOCKS:
        given.append(scope.child_by_field_name("communication"))
        for child in scope.named_children:
            if child.start_byte > inside.start_byte:
                break
            given += _specs(child)
    elif kind in _FUNCTIONS and inside == scope.child_by_field_name("body"):
        lists = [scope.child_by_field_name(f) for f in ("receiver", "parameters", "result")]
        given = [p for part in lists if part is not None for p in part.named_children]
    elif kind == "type_switch_statement" and inside.type in _TYPE_CASES:
        if any(name == _name(n) for n in _items(scope.child_by_field_name("alias"))):
            return scope
    elif kind == "for_statement":
        given = [n for n in scope.children if n.type == "range_clause"]
        clause = next((n for n in scope.children if n.type == "for_clause"), None)
        if clause is not None:
            given.append(clause.child_by_field_name("initializer"))
    given.append(scope.child_by_field_name("initializer"))
    for spec in given:
        if spec is not None and name in _spec_names(spec) and spec.end_byte <= at:
            return spec
    return None


def _specs(statement: Any) -> List[Any]:
    if statement.type in _SPECS:
        return [statement]
    if statement.type in _DECLARING:
        return [spec for child in statement.named_children for spec in _specs(child)]
    return []


def _spec_names(spec: Any) -> Set[str]:
    if _new(spec):
        return {_name(n) for n in _items(spec.child_by_field_name("left"))}
    if spec.type in _SPECS or spec.type.endswith("parameter_declaration"):
        return {_name(n) for n in spec.children_by_field_name("name")}
    return set()


def _new(statement: Any) -> bool:
    """A statement, loop head or `select` case that declares what it sets."""
    return statement.type == "short_var_declaration" or (
        statement.type in ("range_clause", "receive_statement")
        and any(child.type == ":=" for child in statement.children)
    )


def _name(node: Any) -> str:
    return str(node.text.decode("utf-8", errors="replace"))
