"""R3 of the JS/TS hollow channel: an input ignored by a function with a constant result
(3.21), unscored review candidates.

Not an unused-parameter linter: an unread parameter alone is no finding. The rule
looks for a function that receives a value, never reads it, and answers the same
constant whatever it was given, where the file also shows a caller passing that value. Python's input_never_used (a value read and then dropped
through module calls) is a different contract; this is its own kind.

Targets: function declarations (not generators) with at least one parameter. Methods,
arrow functions and function expressions are out of this first scope.

A candidate needs all of:
- an ignored input: a parameter position after the last position the function reads
  (after-used), not `_`-named, never read as a value (a closure's read is a read; a
  type-only reference is not);
- a constant result: the body ends in a return, and every return gives the same
  literal, or the same status-only success object (R1's shape), compared token by
  token (layout whitespace is not part of the value; a string's content is);
- for each reported input, a local call that passes a value at its position (a spread
  argument does not show it); an ignored input no call passes is not reported;
- a closed contract, else undecided with the reason: input_contract_open (arguments,
  direct eval, with in the function), input_shape_unsupported (destructured, default
  or rest), input_overwritten (the parameter is assigned), the call target not
  established (R2's reasons: call_target_rebound, call_target_block_ambiguous,
  call_target_eval, call_target_dynamic_scope, call_target_module_unknown; a
  CommonJS-based candidate states that static assumption), exported_api,
  function_escapes (the function is referenced other than by a direct call: passed
  as a callback, stored), no_local_call_evidence.

The evidence states the observation; it does not assert that the input is owed.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

from slop_detector.languages.js_facts import (
    Binding,
    Call,
    FunctionFacts,
    ModuleFacts,
    RuleOutcome,
    end_not_read,
    ends_in_return,
)
from slop_detector.languages.js_rule_async import unstable_target
from slop_detector.languages.js_rule_failure import _object_shape
from slop_detector.semantic import SemanticFinding

_LITERALS = frozenset({"true", "false", "null", "number", "string"})


def _ignored_inputs(function: FunctionFacts) -> List[Tuple[int, str, List[Binding]]]:
    """(argument position, shape, bindings) of the positions after the last read one,
    not `_`-named. A TS `this` parameter is bound by the call, not passed, so it takes
    no argument position."""
    positions = list(enumerate(p for p in function.param_positions if p[0] != "this"))
    read = [i for i, (_, group) in positions if any(b.reads for b in group)]
    last = max(read, default=-1)
    return [
        (i, shape, group)
        for i, (shape, group) in positions
        if i > last and not all(b.name.startswith("_") for b in group)
    ]


def _tokens(node: Any, out: List[str]) -> List[str]:
    """The node's tokens; a string is one token, its content kept as written (R3-001)."""
    if node.child_count == 0 or node.type in ("string", "template_string"):
        out.append(node.text.decode("utf-8", "replace"))
    else:
        for child in node.children:
            if child.type != "comment":
                _tokens(child, out)
    return out


def _constant(value: Any) -> Optional[str]:
    if value.type in _LITERALS or (value.type == "object" and _object_shape(value) == "success"):
        return " ".join(_tokens(value, []))
    return None


def _constant_result(function: FunctionFacts) -> Optional[str]:
    """The one constant every return gives, when the body ends in a return."""
    if not ends_in_return(function):
        return None
    values = set()
    for exit_ in function.exits:
        if exit_.kind != "return":
            continue
        value = exit_.node.named_children[0] if exit_.has_value else None
        constant = _constant(value) if value is not None else None
        if constant is None:
            return None
        values.add(constant)
    return values.pop() if len(values) == 1 else None


def _passes(call: Call, position: int) -> bool:
    arguments = call.node.child_by_field_name("arguments")
    if arguments is None or any(a.type == "spread_element" for a in arguments.named_children):
        return False
    return len([a for a in arguments.named_children if a.type != "comment"]) > position


def _evidenced(
    binding: Binding, ignored: List[Tuple[int, str, List[Binding]]], facts: ModuleFacts
) -> List[Tuple[int, str, List[Binding]]]:
    """The ignored positions some local call passes a value at (R3-002)."""
    calls = [
        c
        for c in facts.calls + [c for f in facts.functions for c in f.calls]
        if c.binding is binding
    ]
    return [p for p in ignored if any(_passes(c, p[0]) for c in calls)]


def _open_contract(
    function: FunctionFacts, reported: List[Tuple[int, str, List[Binding]]], facts: ModuleFacts
) -> Optional[str]:
    binding = function.binding
    assert binding is not None
    if function.open_reasons:
        return "input_contract_open"
    if any(shape != "simple" for _, shape, _ in reported):
        return "input_shape_unsupported"
    if any(b.writes for _, _, group in reported for b in group):
        return "input_overwritten"
    unstable = unstable_target(function.name, binding, facts)  # R3-003, as in R2
    if unstable is not None:
        return unstable
    if function.name in facts.exported:
        return "exported_api"
    if binding.reads > binding.call_reads:
        return "function_escapes"
    if not reported:
        return "no_local_call_evidence"
    return None


def input_contract(facts: ModuleFacts, content: str) -> RuleOutcome:
    outcome = RuleOutcome()
    for function in facts.functions:
        if function.node.type != "function_declaration" or function.binding is None:
            continue
        if not any(shape != "this" for shape, _ in function.param_positions):
            continue
        outcome.apply(function)
        ignored = _ignored_inputs(function)
        constant = _constant_result(function) if ignored else None
        if constant is None:
            if ignored and end_not_read(function):
                outcome.skip(function)  # the result is not read: not shown constant or not
            continue  # every input is read, or the result is not shown to be constant
        reported = _evidenced(function.binding, ignored, facts)
        reason = _open_contract(function, reported, facts)
        if reason is not None:
            outcome.undecided.append((function, reason))
            continue
        names = [b.name for _, _, group in reported for b in group]
        assumption = (
            "; assumes a CommonJS module scope from a top-level require or exports "
            "(not a verified runtime)"
            if function.binding.owner is None and not facts.module_syntax
            else ""
        )
        outcome.findings.append(
            SemanticFinding(
                function.name,
                "input_ignored_with_constant_result",
                function.line,
                names,
                f"the function receives {', '.join(names)} but does not read its value and "
                f"returns a constant result ({constant}); review whether the input is "
                "intended to influence the result" + assumption,
            )
        )
    return outcome
