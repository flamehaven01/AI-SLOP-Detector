"""R4 of the JS/TS hollow channel: success without effect (3.21), unscored review
candidates.

The same contract as Python's success_without_effect (semantic.py), narrower: a
function that reports success, makes calls to do its work, and whose calls all resolve
to same-file functions with no effect. The finding is an observation; it does not
assert that an effect was owed.

Targets: function declarations (not async, not generators) that make a call. A
candidate needs all of:
- a success report: the body ends in a return, and every return gives `true` or a
  status-only success object (R1's shape);
- no effect, shown: every node of the body, and of each same-file function it calls
  (transitively), is a construct known to run no code the file does not show (an
  allowlist: local declarations and assignments, literals, object and array literals,
  resolved identifier reads, `if` / `else`, `!` / `typeof` / `void`, strict equality,
  `&&` / `||` / `??`, the conditional operator, untagged templates without
  substitutions, TS type syntax). Finding no effect is not enough;
- the work reaches the success: a closed work call runs on every path to a return
  (before any return, under no branch), and no call cycle is reachable from the
  function. No effect is not completion: otherwise undecided, conditional_work_call or
  recursive_call.

A store to a property or item, or to a binding outside the function, is an observed
effect: no claim. A compound assignment or update of a local (`+=`, `++`) may run
valueOf / Symbol.toPrimitive of its value: unsupported_syntax. Anything else leaves
the effect unknown, undecided with the reason:
effect_contract_open (arguments, direct eval, with), the call target not established
(R2's call_target_* reasons), open_call (a call that does not resolve to a same-file,
non-async function declaration, a member call such as a log line, `new`),
property_access (a property read may run a getter or a proxy trap), global_read (an
unresolved name may be an accessor), nested_function, unsupported_syntax (outside the
allowlist: loops, `throw`, loose equality, spread, template substitutions and the
like), unknown_callee (the effect is unknown in a function it calls).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from slop_detector.languages.js_facts import (
    FUNCTION_TYPES,
    Binding,
    FunctionFacts,
    ModuleFacts,
    RuleOutcome,
)
from slop_detector.languages.js_rule_async import unstable_target
from slop_detector.languages.js_rule_failure import _success_shape
from slop_detector.semantic import SemanticFinding

NO_EFFECT, UNKNOWN, OBSERVED = "no_effect", "unknown", "observed"
_RANK = {NO_EFFECT: 0, UNKNOWN: 1, OBSERVED: 2}

# Nodes known to run no code the file does not show; their children are checked too.
_ALLOWED = frozenset(
    {
        "statement_block",
        "expression_statement",
        "return_statement",
        "empty_statement",
        "if_statement",
        "else_clause",
        "parenthesized_expression",
        "lexical_declaration",
        "variable_declaration",
        "formal_parameters",
        "arguments",
        "object",
        "array",
        "ternary_expression",
        "template_string",
        "string",
        "string_fragment",
        "escape_sequence",
        "number",
        "true",
        "false",
        "null",
        "undefined",
        "comment",
        "non_null_expression",
    }
)
_OPERATORS = {
    "unary_expression": frozenset({"!", "typeof", "void"}),
    "binary_expression": frozenset({"===", "!==", "&&", "||", "??"}),
}
_TYPES = frozenset({"type_annotation", "type_parameters", "type_arguments"})
_STORES = ("assignment_expression", "augmented_assignment_expression", "update_expression")
_REASON_ORDER = (
    "effect_contract_open",
    "call_target_rebound",
    "call_target_block_ambiguous",
    "call_target_eval",
    "call_target_dynamic_scope",
    "call_target_module_unknown",
    "open_call",
    "property_access",
    "global_read",
    "nested_function",
    "unsupported_syntax",
    "unknown_callee",
)


class _Scan:
    """The own effect state of one function body: observed, or the reasons it is
    unknown, and the same-file functions it calls."""

    def __init__(self, function: FunctionFacts, facts: ModuleFacts, closed: Dict[int, Any]):
        self.function, self.facts, self.closed = function, facts, closed
        self.calls = {c.node.id: c for c in function.calls}
        self.reasons: Set[str] = set()
        self.callees: List[FunctionFacts] = []
        self.observed = False

    def run(self) -> "_Scan":
        if self.function.open_reasons:
            self.reasons.add("effect_contract_open")
            return self
        node = self.function.node
        stack = [node.child_by_field_name("parameters"), node.child_by_field_name("body")]
        while stack and not self.observed:
            current = stack.pop()
            if current is not None:
                stack.extend(self._step(current))
        return self

    def _step(self, node: Any) -> List[Any]:
        """The children to check next; records a reason or an observed store."""
        kind = node.type
        if kind in _TYPES:
            return []
        if kind in FUNCTION_TYPES or kind in ("class", "class_declaration"):
            return self._unknown("nested_function")
        if kind in ("identifier", "shorthand_property_identifier"):
            return [] if node.id in self.facts.resolved else self._unknown("global_read")
        if kind in _STORES:
            return self._store(node)
        if kind == "call_expression":
            return self._call(node)
        if kind in ("member_expression", "subscript_expression"):
            return self._unknown("property_access")
        if kind == "new_expression":
            return self._unknown("open_call")
        if kind == "formal_parameters":  # a plain parameter name is a declaration
            return [c for c in node.named_children if c.type != "identifier"]
        if kind in ("variable_declarator", "required_parameter", "optional_parameter"):
            return self._declared(node)
        if kind == "assignment_pattern" and node.parent.type == "formal_parameters":
            return self._declared(node)
        if kind == "pair":
            key = node.child_by_field_name("key")
            if key is None or key.type not in ("property_identifier", "string", "number"):
                return self._unknown("unsupported_syntax")
            return [node.child_by_field_name("value")]
        operator = node.child_by_field_name("operator")
        if kind in _OPERATORS and operator is not None and operator.type in _OPERATORS[kind]:
            return list(node.named_children)
        if kind in _ALLOWED:
            return list(node.named_children)
        return self._unknown("unsupported_syntax")

    def _unknown(self, reason: str) -> List[Any]:
        self.reasons.add(reason)
        return []

    def _declared(self, node: Any) -> List[Any]:
        """A local name (its declaration is not a read) and its initial value."""
        name = (
            node.child_by_field_name("name")
            or node.child_by_field_name("pattern")
            or node.child_by_field_name("left")
        )
        if name is None or name.type != "identifier":
            return self._unknown("unsupported_syntax")  # destructuring runs getters / iterators
        return [node.child_by_field_name("value") or node.child_by_field_name("right")]

    def _store(self, node: Any) -> List[Any]:
        target = node.child_by_field_name("left") or node.child_by_field_name("argument")
        binding = self.facts.resolved.get(target.id) if target is not None else None
        if target is None or target.type != "identifier" or binding is None:
            self.observed = True  # a property, an item, or an implicit global
            return []
        if binding.owner is not self.function:
            self.observed = True  # a binding outside the function: a closure or the module
            return []
        if node.type != "assignment_expression":  # may run valueOf / Symbol.toPrimitive
            return self._unknown("unsupported_syntax")
        return [node.child_by_field_name("right")]

    def _call(self, node: Any) -> List[Any]:
        call = self.calls.get(node.id)
        arguments = node.child_by_field_name("arguments")
        callee = self.closed.get(id(call.binding)) if call and call.binding else None
        if callee is None or arguments is None or arguments.type != "arguments":
            return self._unknown("open_call")
        unstable = unstable_target(call.name, call.binding, self.facts)
        if unstable is not None:
            return self._unknown(unstable)
        self.callees.append(callee)
        return [arguments]


def _closed(facts: ModuleFacts) -> Dict[int, FunctionFacts]:
    """Binding id -> function, for the same-file functions a call may resolve to."""
    return {
        id(f.binding): f
        for f in facts.functions
        if f.node.type == "function_declaration"
        and f.binding is not None
        and not f.is_async
        and not f.is_generator
    }


def _effects(
    facts: ModuleFacts, closed: Dict[int, FunctionFacts]
) -> Tuple[Dict[FunctionFacts, str], Dict[FunctionFacts, _Scan]]:
    """Each closed function's state, the strongest of its own and its callees' (observed >
    unknown > none), the greatest over call cycles."""
    scans = {f: _Scan(f, facts, closed).run() for f in closed.values()}
    states = {
        f: OBSERVED if s.observed else UNKNOWN if s.reasons else NO_EFFECT for f, s in scans.items()
    }
    changed = True
    while changed:
        changed = False
        for f, scan in scans.items():
            best = max([states[f]] + [states[c] for c in scan.callees], key=_RANK.__getitem__)
            if best != states[f]:
                states[f], changed = best, True
    return states, scans


def _reports_success(function: FunctionFacts) -> bool:
    body = function.node.child_by_field_name("body")
    statements = [c for c in body.named_children if c.type != "comment"] if body else []
    if not statements or statements[-1].type != "return_statement":
        return False
    returns = [e for e in function.exits if e.kind == "return"]
    return all(
        e.has_value and _success_shape(function, None, e.node.named_children[0]) == "success"
        for e in returns
    )


def _recursive(function: FunctionFacts, scans: Dict[FunctionFacts, _Scan]) -> bool:
    """A call cycle reachable from the function: a success may never be reached."""

    def reach(start: FunctionFacts) -> Set[FunctionFacts]:
        seen: Set[FunctionFacts] = set()
        stack = list(scans[start].callees)
        while stack:
            current = stack.pop()
            if current not in seen:
                seen.add(current)
                stack.extend(scans[current].callees)
        return seen

    return any(f in reach(f) for f in {function} | reach(function))


def _runs_with_its_statement(node: Any, body: Any) -> Optional[Any]:
    """The top-level statement holding the node, when no branch above it can skip it."""
    child, parent = node, node.parent
    while parent is not None and parent.id != body.id:
        if parent.type in ("if_statement", "ternary_expression"):
            if child.id != parent.child_by_field_name("condition").id:
                return None
        elif parent.type == "binary_expression":
            operator = parent.child_by_field_name("operator")
            right = parent.child_by_field_name("right")
            if operator is not None and operator.type in ("&&", "||", "??") and child == right:
                return None
        child, parent = parent, parent.parent
    return child if parent is not None else None


def _work_reaches_success(function: FunctionFacts, closed: Dict[int, FunctionFacts]) -> bool:
    """A closed work call that runs on every path to a return: before any return, under
    no branch. A call that may be skipped is no evidence that the work was done."""
    body = function.node.child_by_field_name("body")
    first_return = min(e.node.start_byte for e in function.exits if e.kind == "return")
    for call in function.calls:
        if call.binding is None or id(call.binding) not in closed:
            continue
        statement = _runs_with_its_statement(call.node, body)
        if statement is not None and statement.end_byte <= first_return:
            return True
    return False


def _reason(scan: _Scan) -> str:
    found = scan.reasons or {"unknown_callee"}
    return next(r for r in _REASON_ORDER if r in found)


def _evidence(callees: List[FunctionFacts], facts: ModuleFacts) -> str:
    names = ", ".join(sorted({c.name for c in callees}))
    top_level: List[Optional[Binding]] = [c.binding for c in callees]
    assumption = (
        "; assumes a CommonJS module scope from a top-level require or exports "
        "(not a verified runtime)"
        if not facts.module_syntax and any(b is not None and b.owner is None for b in top_level)
        else ""
    )
    return (
        "the function returns a success value, and every call it makes resolves to "
        f"same-file functions whose source shows no effect ({names}); read from the "
        "source, not from a run; review whether the work it reports was meant to happen"
        + assumption
    )


def effect_contract(facts: ModuleFacts, content: str) -> RuleOutcome:
    outcome = RuleOutcome()
    closed = _closed(facts)
    states, scans = _effects(facts, closed)
    for function in closed.values():
        if not function.calls:
            continue
        outcome.apply(function)
        if not _reports_success(function):
            continue
        state = states[function]
        if state == UNKNOWN:
            outcome.undecided.append((function, _reason(scans[function])))
        elif state == NO_EFFECT and _recursive(function, scans):
            outcome.undecided.append((function, "recursive_call"))
        elif state == NO_EFFECT and not _work_reaches_success(function, closed):
            outcome.undecided.append((function, "conditional_work_call"))
        elif state == NO_EFFECT:
            outcome.findings.append(
                SemanticFinding(
                    function.name,
                    "success_without_effect",
                    function.line,
                    [],
                    _evidence(scans[function].callees, facts),
                )
            )
    return outcome
