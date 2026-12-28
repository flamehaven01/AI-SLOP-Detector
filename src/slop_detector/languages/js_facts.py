"""Shared facts of a JS/TS module for the hollow rules (3.21 B1.2).

Read once from the tree the structural analysis parsed, so R1-R4 do not each walk it
again with their own idea of a name. Two passes over that one tree: the first
declares every binding in its scope (module, function, block; `var` hoisted, a
function declaration bound where it stands), the second resolves each identifier to
the binding its scope chain names. A name is a binding, not a string: a parameter
`save` is not the module function `save`, and a closure's use of an outer parameter is
a use of it. A destructuring or loop-head target is a write, not a read.

What is kept: per binding its reads and writes (a type position is not a value read),
per function its parameters, local calls with the place the call's value goes, its own
return and throw statements (a nested function's are its own) with their try / catch
/ finally position, and the reasons its contract is open (`arguments`, a direct
`eval`, a generator). Per module: its bindings, its functions and its exported names.
Not built: a control-flow graph, types, other files.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

FUNCTION_TYPES = frozenset(
    {
        "function_declaration",
        "function_expression",
        "function",
        "arrow_function",
        "method_definition",
        "generator_function_declaration",
        "generator_function",
    }
)
_DECLARED_FUNCTIONS = frozenset({"function_declaration", "generator_function_declaration"})
EXPRESSION_FUNCTIONS = frozenset({"function_expression", "function", "generator_function"})
_REFERENCES = frozenset(
    {
        "identifier",
        "undefined",  # a name like any other: a declaration can rebind it
        "shorthand_property_identifier",
        "shorthand_property_identifier_pattern",
    }
)
_BLOCKS = frozenset(
    {"statement_block", "for_statement", "for_in_statement", "switch_body", "catch_clause"}
)
# Positions whose identifiers name types, not values.
_TYPE_CONTEXT = frozenset(
    {
        "type_annotation",
        "type_query",
        "type_arguments",
        "type_parameters",
        "type_alias_declaration",
        "interface_declaration",
        "implements_clause",
        "extends_type_clause",
    }
)


@dataclass(eq=False)
class Binding:
    name: str
    kind: str  # param, let, const, var, function, function_name, class, import, catch
    line: int
    owner: Optional["FunctionFacts"]  # the function whose scope holds it; None: module
    reads: int = 0  # value reads, from any function (a closure counts)
    writes: int = 0  # assignments after the declaration
    type_reads: int = 0
    declarations: int = 1  # a second `var` or function declaration rebinds the name
    call_reads: int = 0  # reads that are the callee of a direct call `name(...)`
    start: int = -1  # the byte its (first) declaring name starts at


@dataclass(eq=False)
class Call:
    name: str  # the callee identifier; "" for a member or computed callee
    binding: Optional[Binding]  # what the identifier resolves to; None: unresolved
    line: int
    context: str  # statement, awaited, returned, assigned, voided, chained:<method>, other
    node: Any = None  # the call_expression


@dataclass(eq=False)
class Exit:
    kind: str  # return, throw
    line: int
    has_value: bool
    node: Any
    region: str  # try, catch, finally, "" (outside a try statement of this function)
    try_id: Optional[int] = None  # the innermost try statement of this function holding it


@dataclass(eq=False)
class FunctionFacts:
    node: Any
    name: str
    line: int
    is_async: bool
    is_generator: bool
    is_arrow: bool
    parent: Optional["FunctionFacts"]
    binding: Optional[Binding] = None  # the binding a declaration creates
    params: List[Binding] = field(default_factory=list)
    calls: List[Call] = field(default_factory=list)
    exits: List[Exit] = field(default_factory=list)
    open_reasons: Set[str] = field(default_factory=set)
    # per parameter position, in declaration order: its shape (simple, destructured,
    # default, rest, this, other) and the bindings it declares (`params` flattens them)
    param_positions: List[Tuple[str, List[Binding]]] = field(default_factory=list)


@dataclass(eq=False)
class ModuleFacts:
    functions: List[FunctionFacts] = field(default_factory=list)
    bindings: Dict[str, Binding] = field(default_factory=dict)  # module scope
    exported: Set[str] = field(default_factory=set)
    direct_eval: bool = False
    block_functions: Set[str] = field(default_factory=set)  # declared inside a block
    module_syntax: bool = False  # an import or export statement: module (strict) code
    # A strong CommonJS signal: a top-level `x = require("literal")` declaration or a
    # top-level `module.exports = ...` / `exports.x = ...`. A static assumption about
    # the runtime, not a verified module identity; a bare mention is not one.
    commonjs_signal: bool = False
    # `typeof module / exports / define / require`: the file probes its environment
    # (UMD and the like), so more than one runtime is possible.
    environment_probe: bool = False
    with_scope: bool = False  # a `with` statement: names inside resolve dynamically
    calls: List[Call] = field(default_factory=list)  # calls outside any function
    # node id -> the binding a value / type reference resolves to (unresolved: absent)
    resolved: Dict[int, Binding] = field(default_factory=dict)


@dataclass
class RuleOutcome:
    """What one hollow rule returns: its candidates, how many functions it applied to,
    and the functions it applied to but could not decide, with the reason."""

    findings: List[Any] = field(default_factory=list)  # semantic.SemanticFinding
    targets: int = 0
    undecided: List[tuple] = field(default_factory=list)  # (FunctionFacts, reason)
    applied: List[Any] = field(default_factory=list)  # the FunctionFacts counted in targets
    # applied, but a construct the rule does not read was left aside: not a decision,
    # and not counted as undecided either (coverage); prove does not accept it (3.23.1)
    unjudged: List[Any] = field(default_factory=list)

    def apply(self, function: Any) -> None:
        """The rule applies to `function`: it decides it unless it lists it undecided or
        unjudged."""
        self.targets += 1
        self.applied.append(function)

    def skip(self, function: Any, when: bool = True) -> None:
        if when:
            self.unjudged.append(function)


def ends_in_return(function: Any) -> bool:
    """The body's last statement is a return (the rules read a result only then)."""
    body = function.node.child_by_field_name("body")
    statements = [c for c in body.named_children if c.type != "comment"] if body else []
    return bool(statements) and statements[-1].type == "return_statement"


def end_not_read(function: Any) -> bool:
    """The function returns, but its body ends in another statement (a block, an if):
    whether that end is left without a return is not read."""
    return not ends_in_return(function) and any(e.kind == "return" for e in function.exits)


@dataclass(eq=False)
class _Scope:
    parent: Optional["_Scope"]
    function: Optional[FunctionFacts]  # the function it belongs to; None: module
    hoist: bool  # a function or module scope: `var` lands here
    names: Dict[str, Binding] = field(default_factory=dict)

    def lookup(self, name: str) -> Optional[Binding]:
        scope: Optional[_Scope] = self
        while scope is not None:
            if name in scope.names:
                return scope.names[name]
            scope = scope.parent
        return None

    def hoisting(self) -> "_Scope":
        scope = self
        while not scope.hoist and scope.parent is not None:
            scope = scope.parent
        return scope


def _text(node: Any) -> str:
    return node.text.decode("utf-8", "replace")


def inner(node: Any) -> List[Any]:
    """The named children of a node but for the comments, which may stand between any two
    tokens: by position, only these can be told apart."""
    return [child for child in node.named_children if not child.type.endswith("comment")]


# what holds one expression and gives its value: `(x)`, `x as T`, `x satisfies T`, `x!`; and
# Go's `(T)`
WRAPPERS = frozenset(
    {
        "parenthesized_expression",
        "parenthesized_type",
        "as_expression",
        "satisfies_expression",
        "non_null_expression",
    }
)


def bare(node: Any) -> Any:
    """The expression in the WRAPPERS around it."""
    while node is not None and node.type in WRAPPERS:
        node = next(iter(inner(node)), None)
    return node


def _line(node: Any) -> int:
    return int(node.start_point[0]) + 1


def _pattern_names(node: Any) -> List[Any]:
    """The identifier nodes a parameter or declaration pattern binds."""
    if node is None:
        return []
    kind = node.type
    if kind in ("identifier", "undefined", "shorthand_property_identifier_pattern"):
        return [node]
    if kind in ("required_parameter", "optional_parameter"):
        return _pattern_names(node.child_by_field_name("pattern"))
    if kind in ("assignment_pattern", "object_assignment_pattern"):
        return _pattern_names(node.child_by_field_name("left"))
    if kind == "pair_pattern":
        return _pattern_names(node.child_by_field_name("value"))
    if kind in ("object_pattern", "array_pattern", "rest_pattern"):
        return [n for child in node.named_children for n in _pattern_names(child)]
    return []


class _Builder:
    def __init__(self, root: Any) -> None:
        self.module = ModuleFacts()
        self.module_scope = _Scope(None, None, True, self.module.bindings)
        self.scope_of: Dict[int, _Scope] = {}
        self.function_of: Dict[int, FunctionFacts] = {}
        self.declared: Set[int] = set()  # identifier nodes that name a binding
        self.root = root

    # -- pass 1: scopes and bindings ------------------------------------------
    def declare(self, node: Any, scope: _Scope, name_node: Any, kind: str) -> Binding:
        # a function declaration binds in the scope it stands in: at the top of a
        # function or module that is the hoisting scope, in a block it is the block
        # (strict and module code; sloppy-mode Annex B hoisting is not modelled, B12-001)
        target = scope.hoisting() if kind == "var" else scope
        binding = Binding(_text(name_node), kind, _line(name_node), target.function)
        binding.start = name_node.start_byte
        if binding.name in target.names:
            target.names[binding.name].declarations += 1
        target.names.setdefault(binding.name, binding)
        self.declared.add(name_node.id)
        return target.names[binding.name]

    def declare_pass(self, node: Any, scope: _Scope, function: Optional[FunctionFacts]) -> None:
        kind = node.type
        if kind in FUNCTION_TYPES:
            self._declare_function(node, scope, function)
            return
        if kind in _BLOCKS and node.id not in self.scope_of:
            scope = _Scope(scope, function, False)
            self.scope_of[node.id] = scope
        if kind == "catch_clause":
            for name in _pattern_names(node.child_by_field_name("parameter")):
                self.declare(node, scope, name, "catch")
        elif kind in ("lexical_declaration", "variable_declaration"):
            word = "var" if kind == "variable_declaration" else _text(node.children[0])
            for declarator in node.named_children:
                if declarator.type == "variable_declarator":
                    for name in _pattern_names(declarator.child_by_field_name("name")):
                        self.declare(node, scope, name, word)
        elif kind == "for_in_statement" and node.child_by_field_name("kind") is not None:
            word = _text(node.child_by_field_name("kind"))
            for name in _pattern_names(node.child_by_field_name("left")):
                self.declare(node, scope, name, word)
        elif kind == "class_declaration" and node.child_by_field_name("name") is not None:
            self.declare(node, scope, node.child_by_field_name("name"), "class")
        elif kind == "import_statement":
            self.module.module_syntax = True
            for ident in _import_names(node):
                self.declare(node, self.module_scope, ident, "import")
        elif kind == "export_statement":
            self.module.module_syntax = True
            self._exports(node)
        elif kind == "with_statement":
            self.module.with_scope = True
            _open(function, "with")
        for child in node.named_children:
            self.declare_pass(child, scope, function)

    def _declare_function(self, node: Any, scope: _Scope, parent: Optional[FunctionFacts]) -> None:
        name_node = node.child_by_field_name("name")
        facts = FunctionFacts(
            node=node,
            name=_text(name_node) if name_node is not None else _assigned_name(node),
            line=_line(node),
            is_async=any(c.type == "async" for c in node.children),
            is_generator=node.type.startswith("generator")
            or any(c.type == "*" for c in node.children),
            is_arrow=node.type == "arrow_function",
            parent=parent,
        )
        if facts.is_generator:
            facts.open_reasons.add("generator")
        self.module.functions.append(facts)
        self.function_of[node.id] = facts
        if node.type in _DECLARED_FUNCTIONS and name_node is not None:
            facts.binding = self.declare(node, scope, name_node, "function")
            if not scope.hoist:
                self.module.block_functions.add(facts.binding.name)
        outer = scope
        if name_node is not None and node.type in EXPRESSION_FUNCTIONS:
            # a named function expression's name is bound inside it only, between the
            # enclosing scope and its own (B12-002)
            outer = _Scope(scope, facts, False)
            self.declare(node, outer, name_node, "function_name")
        elif name_node is not None and node.type not in _DECLARED_FUNCTIONS:
            self.declared.add(name_node.id)  # a method name is a property, not a binding
        inner = _Scope(outer, facts, True)
        self.scope_of[node.id] = inner
        params = node.child_by_field_name("parameters")
        if params is None and node.type == "arrow_function":
            params = node.child_by_field_name("parameter")  # `x => ...`
        if params is not None:
            parts = (
                [params]
                if params.type != "formal_parameters"
                else [c for c in params.named_children if c.type != "comment"]
            )
            for part in parts:
                group = [self.declare(node, inner, n, "param") for n in _pattern_names(part)]
                facts.param_positions.append((_param_shape(part), group))
                facts.params.extend(group)
            # a function in a default value is its own function (B12-003): declare it, so
            # its returns and throws are not taken as this function's
            self.declare_pass(params, inner, facts)
        body = node.child_by_field_name("body")
        if body is not None:
            if body.type == "statement_block":
                self.scope_of[body.id] = inner  # the body block is the function scope
                for child in body.named_children:
                    self.declare_pass(child, inner, facts)
            else:
                self.declare_pass(body, inner, facts)

    def _exports(self, node: Any) -> None:
        declaration = node.child_by_field_name("declaration")
        if declaration is not None:
            name = declaration.child_by_field_name("name")
            if name is not None:
                self.module.exported.add(_text(name))
            for declarator in declaration.named_children:
                if declarator.type == "variable_declarator":
                    for ident in _pattern_names(declarator.child_by_field_name("name")):
                        self.module.exported.add(_text(ident))
        for child in node.named_children:
            if child.type == "export_clause":
                for spec in child.named_children:
                    local = spec.child_by_field_name("name")
                    if local is not None:
                        self.module.exported.add(_text(local))

    # -- pass 2: references, calls, exits --------------------------------------
    def resolve_pass(self, node: Any, scope: _Scope, function: Optional[FunctionFacts]) -> None:
        scope = self.scope_of.get(node.id, scope)
        function = self.function_of.get(node.id, function)
        kind = node.type
        if kind in _REFERENCES and node.id not in self.declared:
            self._reference(node, scope, function)
        elif kind == "call_expression":
            self._call(node, scope, function)
        elif kind in ("return_statement", "throw_statement") and function is not None:
            value = node.named_children[0] if node.named_children else None
            region, try_id = _region(node, function)
            function.exits.append(
                Exit(kind.split("_")[0], _line(node), value is not None, node, region, try_id)
            )
        for child in node.named_children:
            self.resolve_pass(child, scope, function)

    def _reference(self, node: Any, scope: _Scope, function: Optional[FunctionFacts]) -> None:
        name = _text(node)
        binding = scope.lookup(name)
        if binding is None:
            if name in _ENVIRONMENT_NAMES and _is_typeof(node):
                self.module.environment_probe = True
            if name == "arguments":
                owner = function
                while owner is not None and owner.is_arrow:
                    owner = owner.parent  # an arrow has no arguments of its own
                if owner is not None:
                    owner.open_reasons.add("arguments")
            return
        self.module.resolved[node.id] = binding
        if _in_type_position(node):
            binding.type_reads += 1
            return
        read, write = _access(node)
        binding.reads += int(read)
        binding.writes += int(write)

    def _call(self, node: Any, scope: _Scope, function: Optional[FunctionFacts]) -> None:
        callee = node.child_by_field_name("function")
        name = _text(callee) if callee is not None and callee.type == "identifier" else ""
        binding = scope.lookup(name) if name else None
        if _is_direct_eval(callee) and scope.lookup("eval") is None:
            self.module.direct_eval = True
            _open(function, "direct_eval")
        if binding is not None:
            binding.call_reads += 1
        call = Call(name, binding, _line(node), _call_context(node), node)
        (function.calls if function is not None else self.module.calls).append(call)


_ENVIRONMENT_NAMES = frozenset({"module", "exports", "define", "require"})
_PARAM_SHAPES = {
    "identifier": "simple",
    "assignment_pattern": "default",
    "object_pattern": "destructured",
    "array_pattern": "destructured",
    "rest_pattern": "rest",
    "this": "this",
}


def _param_shape(node: Any) -> str:
    """The shape of one parameter position (TS wraps it in required / optional_parameter,
    with the default in `value`)."""
    if node.type in ("required_parameter", "optional_parameter"):
        if node.child_by_field_name("value") is not None:
            return "default"
        node = node.child_by_field_name("pattern")
    return _PARAM_SHAPES.get(node.type, "other") if node is not None else "other"


def _open(function: Optional[FunctionFacts], reason: str) -> None:
    """The function and the functions around it have an open contract."""
    while function is not None:
        function.open_reasons.add(reason)
        function = function.parent


def _is_typeof(node: Any) -> bool:
    parent = node.parent
    return bool(
        parent is not None
        and parent.type == "unary_expression"
        and parent.children
        and parent.children[0].type == "typeof"
    )


def _is_direct_eval(callee: Any) -> bool:
    """`eval(...)` or `(eval)(...)`; `(0, eval)(...)` is an indirect eval."""
    callee = bare(callee)
    return callee is not None and callee.type == "identifier" and _text(callee) == "eval"


def _commonjs_signal(root: Any, module_scope: "_Scope") -> bool:
    """A top-level `x = require("literal")` declaration or a top-level assignment to
    `module.exports...` / `exports.x` (the names unresolved in the file)."""
    for statement in root.named_children:
        if statement.type in ("lexical_declaration", "variable_declaration"):
            for declarator in statement.named_children:
                value = declarator.child_by_field_name("value")
                if value is not None and _is_literal_require(value, module_scope):
                    return True
        elif _is_exports_assignment(statement, module_scope):
            return True
    return False


def _is_exports_assignment(statement: Any, module_scope: "_Scope") -> bool:
    if statement.type != "expression_statement" or not statement.named_children:
        return False
    expression = statement.named_children[0]
    if expression.type != "assignment_expression":
        return False
    target = _text(expression.child_by_field_name("left"))
    exported = target.startswith("module.exports") or target.startswith("exports.")
    return exported and module_scope.lookup(target.split(".")[0]) is None


def _is_literal_require(value: Any, module_scope: "_Scope") -> bool:
    if value.type != "call_expression":
        return False
    callee = value.child_by_field_name("function")
    arguments = value.child_by_field_name("arguments")
    return bool(
        callee is not None
        and callee.type == "identifier"
        and _text(callee) == "require"
        and module_scope.lookup("require") is None
        and arguments is not None
        and len(arguments.named_children) == 1
        and arguments.named_children[0].type == "string"
    )


def _import_names(node: Any) -> List[Any]:
    names: List[Any] = []
    for child in node.named_children:
        if child.type == "import_clause":
            for part in child.named_children:
                if part.type == "identifier":
                    names.append(part)
                elif part.type == "namespace_import":
                    names += [n for n in part.named_children if n.type == "identifier"]
                elif part.type == "named_imports":
                    for spec in part.named_children:
                        alias = spec.child_by_field_name("alias") or spec.child_by_field_name(
                            "name"
                        )
                        if alias is not None:
                            names.append(alias)
    return names


# Where an unnamed function's holder names it: `const name = () => ...`, the default
# `name = () => ...` of a parameter, `{ name: function () {} }` (any key).
_HOLDER_NAME = {"variable_declarator": "name", "assignment_pattern": "left", "pair": "key"}


def _assigned_name(node: Any) -> str:
    """The name the function is held by, or `<anonymous>`."""
    parent = node.parent
    while parent is not None and parent.type in WRAPPERS:
        parent = parent.parent
    field_name = _HOLDER_NAME.get(parent.type) if parent is not None else None
    name = parent.child_by_field_name(field_name) if field_name else None
    if name is None or (parent.type != "pair" and name.type != "identifier"):
        return "<anonymous>"
    return _text(name)


def _in_type_position(node: Any) -> bool:
    parent = node.parent
    while parent is not None and parent.type not in FUNCTION_TYPES:
        if parent.type in _TYPE_CONTEXT:
            return True
        parent = parent.parent
    return False


# Pattern nodes a target identifier sits in, with the field that leads on to the
# target (None: any child); a default value (`right`) is read, not written.
_TARGET_STEPS: Dict[str, Optional[str]] = {
    "array_pattern": None,
    "object_pattern": None,
    "rest_pattern": None,
    "pair_pattern": "value",
    "assignment_pattern": "left",
    "object_assignment_pattern": "left",
}


def _is_target(node: Any) -> bool:
    """The identifier is written by an assignment or a loop head: `x = v`,
    `[x] = v`, `({ k: x } = v)`, `for (x of v)` (B12-004)."""
    child, parent = node, node.parent
    while parent is not None and parent.type in _TARGET_STEPS:
        step = _TARGET_STEPS[parent.type]
        if step is not None and parent.child_by_field_name(step) != child:
            return False
        child, parent = parent, parent.parent
    if parent is None or parent.type not in ("assignment_expression", "for_in_statement"):
        return False
    return bool(parent.child_by_field_name("left") == child)


def _access(node: Any) -> tuple:
    """(read, write) for an identifier use."""
    if _is_target(node):
        return False, True
    parent = node.parent
    if parent is not None and parent.type == "augmented_assignment_expression":
        if parent.child_by_field_name("left") == node:
            return True, True
    if parent is not None and parent.type == "update_expression":
        return True, True
    return True, False


def _call_context(node: Any) -> str:
    """Where the call's value goes."""
    parent = node.parent
    while parent is not None and parent.type == "parenthesized_expression":
        node, parent = parent, parent.parent
    if parent is None:
        return "other"
    kind = parent.type
    if kind == "expression_statement":
        return "statement"
    if kind == "await_expression":
        return "awaited"
    if kind in ("return_statement", "arrow_function"):
        return "returned"
    if kind in ("variable_declarator", "assignment_expression"):
        return "assigned"
    if kind == "unary_expression" and parent.children and parent.children[0].type == "void":
        return "voided"
    if kind == "member_expression" and parent.child_by_field_name("object") == node:
        prop = parent.child_by_field_name("property")
        outer = parent.parent
        if prop is not None and outer is not None and outer.type == "call_expression":
            return f"chained:{_text(prop)}"
    return "other"


def _region(node: Any, function: FunctionFacts) -> tuple:
    """(try, catch or finally, the try statement's id): the part of the innermost try
    statement of this function that holds the node; ("", None) outside one."""
    child, parent = node, node.parent
    while parent is not None and parent is not function.node and parent.id != function.node.id:
        if parent.type == "try_statement":
            for part, name in (("body", "try"), ("handler", "catch"), ("finalizer", "finally")):
                if child == parent.child_by_field_name(part):
                    return name, parent.id
        child, parent = parent, parent.parent
    return "", None


def module_facts(root: Any) -> ModuleFacts:
    """The facts of one parsed JS/TS module (root: the tree-sitter root node)."""
    builder = _Builder(root)
    for child in root.named_children:
        builder.declare_pass(child, builder.module_scope, None)
    for child in root.named_children:
        builder.resolve_pass(child, builder.module_scope, None)
    builder.module.commonjs_signal = _commonjs_signal(root, builder.module_scope)
    return builder.module
