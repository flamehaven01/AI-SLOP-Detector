"""Which JS/TS and Go functions do nothing, and which Go calls have their error dropped,
for `prove` (service/effect_check.py does it for Python).

A call, `new`, a `throw`, a returned value and a change to anything but a variable of the
function do something; so does every statement this does not know. Whose a variable is is
read where it is set (js_facts, go_ast.declaration): a variable of a block or of a
function inside is not the one of the same name around it. Go: `return nil` and the other
zero values return nothing worth having.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, Iterator, List, Optional, Tuple

from slop_detector.languages import go_ast, go_symbols, js_symbols
from slop_detector.languages.js_facts import _TARGET_STEPS, FUNCTION_TYPES, _text, module_facts
from slop_detector.service.effect_check import Places

_FUNCTIONS = frozenset(FUNCTION_TYPES) | frozenset(go_ast._FUNCTIONS)
_ACTS = frozenset(
    {"call_expression", "new_expression", "await_expression", "yield_expression", "decorator"}
)
# statements that do what the expressions in them do
_EXPRESSIONS = frozenset(
    {
        "empty_statement",
        "expression_statement",
        "lexical_declaration",
        "variable_declaration",
        "class_declaration",
        "abstract_class_declaration",
        "enum_declaration",
        "type_alias_declaration",
        "interface_declaration",
        "var_declaration",
        "const_declaration",
        "type_declaration",
        "short_var_declaration",
        "assignment_statement",
        "inc_statement",
        "dec_statement",
    }
)
# parts that run one after the other
_SEQUENCES = frozenset(
    {
        "statement_block",
        "block",
        "statement_list",
        "switch_case",
        "switch_default",
        "expression_case",
        "type_case",
        "default_case",
    }
)
_CONTAINERS = _SEQUENCES | frozenset(
    {
        "else_clause",
        "try_statement",
        "catch_clause",
        "finally_clause",
        "if_statement",
        "while_statement",
        "do_statement",
        "for_statement",
        "for_in_statement",
        "labeled_statement",
        "switch_statement",
        "switch_body",
        "expression_switch_statement",
        "type_switch_statement",
    }
)
_LEAVES = frozenset(
    {"return_statement", "break_statement", "continue_statement", "fallthrough_statement"}
)
_ENDS = (_LEAVES | {"throw_statement"}) - {"fallthrough_statement"}
_FIELDS = frozenset({"field_definition", "public_field_definition"})
_WRAPPED = frozenset(
    {
        "parenthesized_expression",
        "expression_list",
        "as_expression",
        "satisfies_expression",
        "non_null_expression",
    }
)
_JS_NOTHING = frozenset({"undefined", "null"})
_GO_NOTHING = frozenset({"nil", "false", "0", '""', "``"})
_PROPERTY = frozenset({"accessibility_modifier", "readonly", "override_modifier"})


def _parts(node: Any) -> Iterator[Any]:
    """The nodes that run when `node` does: a function in it does not, nor the value of a
    field of a class, which each object gets when it is made."""
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        for child in current.children:
            later = child.type in _FIELDS and all(c.type != "static" for c in child.children)
            if later or child.type in _FUNCTIONS:  # `[name()]` runs with the class
                stack += [c for c in child.children if c.type == "computed_property_name"]
            else:
                stack.append(child)


def _targets(node: Any) -> List[Any]:
    """What a node sets by itself; a `let`, `var` or parameter it declares is not listed."""
    kind = node.type
    if kind in ("assignment_expression", "augmented_assignment_expression"):
        return [node.child_by_field_name("left")]
    if kind == "update_expression":
        return [node.child_by_field_name("argument")]
    if kind == "for_in_statement" and node.child_by_field_name("kind") is None:
        return [node.child_by_field_name("left")]
    if kind in ("assignment_statement", "short_var_declaration", "range_clause"):
        return go_ast._items(node.child_by_field_name("left"))
    if kind in ("inc_statement", "dec_statement"):
        return [node.named_children[0]]
    return []


class _Reader:
    """`own`: whether an identifier that is set is a variable of the function that nothing
    outside it sees; `holds`: the values an identifier that is read was given, None when
    that is not known; `nothing`: the values that are nothing to return; `leaves`: whether
    leaving (a return without a value, `break`) does nothing: in a handler it is a decision."""

    def __init__(
        self,
        own: Callable[[Any], bool],
        holds: Callable[[Any], Optional[List[Any]]],
        nothing: Iterable[str],
        leaves: bool = True,
    ) -> None:
        self.own = own
        self.holds = holds
        self.nothing = frozenset(nothing)
        self.leaves = leaves

    def still(self, node: Optional[Any]) -> bool:
        """An expression that neither acts nor sets anything but a variable of the function."""
        for part in _parts(node) if node is not None else ():
            if part.type in _ACTS:
                return False
            if part.type == "unary_expression" and part.children[0].type in ("delete", "<-"):
                return False
            if not all(self._sets_own(target) for target in _targets(part)):
                return False
        return True

    def _sets_own(self, target: Any) -> bool:
        kind = target.type
        if kind in ("identifier", "shorthand_property_identifier_pattern"):
            return self.own(target)
        if kind == "parenthesized_expression":
            return all(self._sets_own(inner) for inner in target.named_children)
        if kind not in _TARGET_STEPS:
            return False  # a property, an element, what a pointer points to
        step = _TARGET_STEPS[kind]
        inner = target.named_children if step is None else [target.child_by_field_name(step)]
        return all(self._sets_own(node) for node in inner if node.type != "comment")

    def idle(self, node: Any) -> bool:
        """A statement, or a part of one, that does nothing."""
        kind = node.type
        if kind in _FUNCTIONS or kind == "comment":
            return True  # a function here is defined, not called
        if kind == "return_statement":
            return self.leaves and all(self._is_nothing(value) for value in node.named_children)
        if kind in _LEAVES:
            return self.leaves
        if kind in _EXPRESSIONS:
            return self.still(node)
        if kind in _CONTAINERS:
            sets = all(self._sets_own(target) for target in _targets(node))
            return sets and all(self.idle(part) for part in _running(node))
        unknown = kind.endswith(("_statement", "_declaration", "communication_case"))
        return not unknown and self.still(node)

    def _is_nothing(self, value: Any, seen: FrozenSet[int] = frozenset()) -> bool:
        """seen: the variables on the way here (`var a = b, b = a`)."""
        if value.type == "comment":
            return True
        if value.type in _WRAPPED:
            given = value.named_children
            given = given if value.type == "expression_list" else given[:1]
            return all(self._is_nothing(inner, seen) for inner in given)
        if value.type == "unary_expression" and value.children[0].type == "void":
            return self.still(value)
        if value.type == "identifier":
            held = self.holds(value) if value.id not in seen else None
            seen = seen | {value.id}
            return held is not None and all(self._is_nothing(inner, seen) for inner in held)
        return _text(value) in self.nothing

    def does_nothing(self, function: Any) -> bool:
        body = function.child_by_field_name("body")
        if body is None:
            return False
        given = function.child_by_field_name("parameters")
        if given is not None and given.type == "formal_parameters":  # not in Go
            # a default value runs with each call, and `private x` sets `this.x`
            kept = any(c.type in _PROPERTY for each in given.named_children for c in each.children)
            if kept or not self.still(given):
                return False
        if body.type not in ("statement_block", "block"):  # `() => value`
            return self._is_nothing(body)
        return self.idle(body)


def _constant(node: Any) -> Optional[bool]:
    """The value of a condition written as a constant, else None."""
    condition = node.child_by_field_name("condition")
    text = _text(condition).strip("(); ") if condition is not None else ""
    return {"true": True, "1": True, "false": False, "0": False}.get(text)


def _running(node: Any) -> Iterator[Any]:
    """The parts of a statement or block that can run."""
    dead = None
    if node.type in ("if_statement", "while_statement", "for_statement"):
        value = _constant(node)
        if value is False:
            dead = node.child_by_field_name("consequence") or node.child_by_field_name("body")
        elif value is True:
            dead = node.child_by_field_name("alternative")
    for part in node.named_children:
        if part != dead:
            yield part
        if node.type in _SEQUENCES and _ends(part):
            return


def _ends(node: Any) -> bool:
    """Nothing after this statement runs."""
    if node.type == "if_statement":
        taken = [node.child_by_field_name("consequence"), node.child_by_field_name("alternative")]
        value = _constant(node)
        if value is not None:
            taken = taken[:1] if value else taken[1:]
        return all(branch is not None and _ends(branch) for branch in taken)
    if node.type in ("statement_block", "block", "statement_list", "else_clause"):
        return any(_ends(part) for part in _running(node))
    return node.type in _ENDS


def _given(names: List[Any], name: str, values: List[Any]) -> Optional[List[Any]]:
    """The value a declaration gives one of its names: [] for none (`let x`, `var x T`)."""
    if not values:
        return []
    at = next((n for n, given in enumerate(names) if _text(given) == name), None)
    return [values[at]] if at is not None and len(names) == len(values) else None


def _js_reader(root: Any) -> Callable[[Any], _Reader]:
    resolved = module_facts(root).resolved

    def reader(function: Any) -> _Reader:
        def own(target: Any) -> bool:
            binding = resolved.get(target.id)
            owner = binding.owner if binding is not None else None
            return owner is not None and owner.node.id == function.id

        def holds(read: Any) -> Optional[List[Any]]:
            binding = resolved.get(read.id)
            if binding is None or binding.declarations > 1 or not own(read):
                return None
            given = None
            for part in _parts(function):
                if any(resolved.get(n.id) is binding for t in _targets(part) for n in _parts(t)):
                    return None
                name = part.child_by_field_name("name")
                if part.type == "variable_declarator" and name.start_byte == binding.start:
                    if name.type == "identifier":  # not the first name of a pattern
                        value = part.child_by_field_name("value")
                        given = _given([name], binding.name, [value] if value is not None else [])
            return given

        return _Reader(own, holds, _JS_NOTHING)

    return reader


def _go_reader(function: Any, leaves: bool = True) -> _Reader:
    results = function.child_by_field_name("result")

    def own(target: Any) -> bool:
        """A variable declared in the function; not a named result, which it returns."""
        if _text(target) == "_":
            return True
        given = go_ast.set_by_statement(target)
        return given is not None and given.parent != results

    def holds(read: Any) -> Optional[List[Any]]:
        given = go_ast.declaration(read, _text(read))
        if given is None:
            return None
        if given.parent == results:
            return []  # a named result: setting one is something already
        for part in _parts(function):
            same = [t for t in _targets(part) if _text(t) == _text(read)]
            if part != given and any(go_ast.set_by_statement(t) == given for t in same):
                return None
        if given.type == "var_spec":
            names, values = given.children_by_field_name("name"), "value"
        elif given.type == "short_var_declaration":
            names, values = go_ast._items(given.child_by_field_name("left")), "right"
        else:
            return None
        return _given(names, _text(read), go_ast._items(given.child_by_field_name(values)))

    return _Reader(own, holds, _GO_NOTHING, leaves)


_Variable = Tuple[int, str]


def dropped_errors(function: Any) -> List[List[Any]]:
    """[line, what was called] for each place in a Go function where the error of a call can
    be dropped: `_ = f()`, the call alone, and `if err != nil {}`. A call alone may have no
    error to drop, so only a call known to be dropped is compared (prove)."""
    places: List[List[Any]] = []
    set_by: Dict[_Variable, str] = {}  # variable -> the call that set it last
    handler = _go_reader(function, leaves=False)
    for node in sorted(_parts(function), key=lambda n: (n.start_byte, -n.end_byte)):
        called = ""
        if node.type in ("assignment_statement", "short_var_declaration", "var_spec"):
            called = _set(node, set_by)
        elif node.type in ("expression_statement", "defer_statement", "go_statement"):
            called = _called(node.named_children[0]) if node.named_children else ""
        elif node.type == "if_statement" and _ignores(node, handler):
            first = node.child_by_field_name("initializer")
            if first is not None:
                _set(first, set_by)
            tested = [n for n in _parts(node.child_by_field_name("condition"))]
            tested = [n for n in tested if n.type == "identifier"]
            called = next((set_by[_read(n)] for n in tested if _read(n) in set_by), "")
        if called:
            places.append([node.start_point[0] + 1, called])
    return places


def _read(identifier: Any) -> _Variable:
    given = go_ast.declaration(identifier, _text(identifier))
    return (given.start_byte if given is not None else -1, _text(identifier))


def _set(node: Any, set_by: Dict[_Variable, str]) -> str:
    """The call whose last result the statement gives to `_`; else remembers its variable."""
    left, right = ("name", "value") if node.type == "var_spec" else ("left", "right")
    targets = [n for given in node.children_by_field_name(left) for n in go_ast._items(given)]
    values = go_ast._items(node.child_by_field_name(right))
    if not targets or not values:
        return ""
    called, target = _called(values[-1]), targets[-1]
    if _text(target) == "_":
        return called or (set_by.get(_read(values[-1]), "") if _is_name(values[-1]) else "")
    if _is_name(target):
        given = node if node.type == "var_spec" else go_ast.set_by_statement(target)
        set_by[(given.start_byte if given is not None else -1, _text(target))] = called
    return ""


def _is_name(node: Any) -> bool:
    return bool(node.type == "identifier")


def _ignores(node: Any, handler: _Reader) -> bool:
    condition = node.child_by_field_name("condition")
    if condition is None or not any(p.type == "nil" for p in _parts(condition)):
        return False
    branches = [node.child_by_field_name(name) for name in ("consequence", "alternative")]
    return all(handler.idle(branch) for branch in branches if branch is not None)


def _called(node: Any) -> str:
    function = node.child_by_field_name("function") if node.type == "call_expression" else None
    return _text(function) if function is not None else ""


def idle_places(path: Path, sha256: str, language: str) -> Optional[Places]:
    """What does nothing in a file (effect_check.Places), by the names `prove` finds functions
    by; None when its names cannot be read (js_symbols, go_symbols)."""
    symbols = js_symbols if language == "javascript" else go_symbols
    root = symbols.read_root(path, sha256)
    return None if root is None else places_in(root, language)


def places_in(root: Any, language: str) -> Places:
    symbols = js_symbols if language == "javascript" else go_symbols
    reader = _js_reader(root) if language == "javascript" else _go_reader
    idle: Dict[str, List[List[int]]] = {}
    dropped: Dict[str, List[List[Any]]] = {}
    for name, node in symbols.definitions(root):
        if node.type not in _FUNCTIONS:
            continue
        if reader(node).does_nothing(node):
            idle.setdefault(name, []).append([node.start_point[0] + 1, node.end_point[0] + 1])
        if language == "go":
            dropped.setdefault(name, []).extend(dropped_errors(node))
    return idle, dropped
