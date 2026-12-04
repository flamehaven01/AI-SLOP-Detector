"""R2 of the JS/TS hollow channel: success before completion (3.21), unscored candidates.

A function calls an async function declared in the same file, does not wait for the
Promise (the call stands as a statement), and then returns success in the same block.
A JS async function starts running when it is called; this is not Python's coroutine
that never runs. The work may still be running, or fail, after the caller has answered
success. The candidate is an observation for review: fire-and-forget can be intended.

Targets: functions with a call whose name resolves (shared facts) to a function
declaration of this file that is async and not a generator. A parameter or local of the
same name is a different binding and not a target.

The call target must be stable, else undecided with the reason:
- the binding is written, or declared again (`var` initializer, a second function
  declaration): call_target_rebound
- a function of that name is declared inside a block (sloppy-mode hoisting may rebind
  it): call_target_block_ambiguous
- the module has a direct `eval`: call_target_eval
- the call is inside a named function expression of that name, which names itself
  there (the shared facts do not bind that name yet): call_target_shadowed_by_function_name
- a script file (no import, export or CommonJS), where a top-level function is a
  global property other scripts can rebind: call_target_global

The Promise's use, from the call's context: awaited or returned is waited for or passed
on (not judged). A statement discards it: a candidate when a success return follows in
the same block. Stored, voided, with a handler attached (`then` / `catch` / `finally`,
which does not wait), or passed elsewhere is undecided (promise_stored, promise_voided,
promise_handler_attached, promise_flow_unknown), and so is a discarded call whose
success return is not in its block (success_return_off_call_path). Undecided reasons
are recorded only when the function returns success at all; without a success return
nothing is claimed. Success: `true` (undecided as true_may_be_an_answer when the
function's other answers are computed values) or a status-only object agreeing on
success (R1's shape).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from slop_detector.languages.js_facts import (
    Call,
    FunctionFacts,
    ModuleFacts,
    RuleOutcome,
)
from slop_detector.languages.js_rule_failure import _reached, _success_shape
from slop_detector.semantic import SemanticFinding

_EXPRESSION_FUNCTIONS = frozenset({"function_expression", "function", "generator_function"})
_PROMISE_USE = {
    "assigned": "promise_stored",
    "voided": "promise_voided",
    "chained:then": "promise_handler_attached",
    "chained:catch": "promise_handler_attached",
    "chained:finally": "promise_handler_attached",
}


def _unstable(call: Call, caller: FunctionFacts, facts: ModuleFacts) -> Optional[str]:
    """Why the call's target is not established, or None."""
    binding = call.binding
    assert binding is not None
    if binding.writes or binding.declarations > 1:
        return "call_target_rebound"
    if call.name in facts.block_functions:
        return "call_target_block_ambiguous"
    if facts.direct_eval:
        return "call_target_eval"
    scope: Optional[FunctionFacts] = caller
    while scope is not None:
        name = scope.node.child_by_field_name("name")
        if scope.node.type in _EXPRESSION_FUNCTIONS and name is not None:
            if name.text.decode("utf-8", "replace") == call.name:
                return "call_target_shadowed_by_function_name"
        scope = scope.parent
    if binding.owner is None and not (facts.module_syntax or facts.commonjs):
        return "call_target_global"
    return None


def _success_returns(function: FunctionFacts) -> Dict[int, str]:
    """Return node id -> shape, for the function's returns that answer success."""
    shapes = {}
    for exit_ in function.exits:
        if exit_.kind == "return" and exit_.has_value:
            shape = _success_shape(function, None, exit_.node.named_children[0])
            if shape is not None:
                shapes[exit_.node.id] = shape
    return shapes


def _following_return(call: Call) -> Optional[Any]:
    """The first return after the call's statement in the same block, when the reach
    checks show it reached; None when none follows or reach is not shown (a statement
    that is not a block's, such as a switch case, is not followed by those checks)."""
    statement = call.node.parent
    while statement is not None and statement.type == "parenthesized_expression":
        statement = statement.parent
    block = statement.parent if statement is not None else None
    if block is None:
        return None
    after = False
    for sibling in block.named_children:
        if sibling == statement:
            after = True
        elif after and sibling.type == "return_statement":
            return sibling if _reached(sibling, block) else None
    return None


def _judge_call(
    call: Call, function: FunctionFacts, facts: ModuleFacts, success: Dict[int, str]
) -> Any:
    """A finding, an undecided reason, or None (nothing claimed)."""
    if call.context in ("awaited", "returned"):
        return None
    reason = _unstable(call, function, facts)
    if reason is not None:
        return reason
    if call.context != "statement":
        return _PROMISE_USE.get(call.context, "promise_flow_unknown")
    following = _following_return(call)
    if following is None or following.id not in success:
        return "success_return_off_call_path"
    if success[following.id] != "success":
        return success[following.id]
    return SemanticFinding(
        function.name,
        "success_before_completion",
        call.line,
        [call.name],
        f"{call.name}() starts async work that is not awaited before the success return "
        f"at line {int(following.start_point[0]) + 1}; review whether the caller should "
        "wait for it or report it as started",
    )


def async_completion(facts: ModuleFacts, content: str) -> RuleOutcome:
    outcome = RuleOutcome()
    async_bindings = {
        id(f.binding)
        for f in facts.functions
        if f.binding is not None and f.is_async and not f.is_generator
    }
    for function in facts.functions:
        calls = [
            c for c in function.calls if c.binding is not None and id(c.binding) in async_bindings
        ]
        if not calls:
            continue
        outcome.targets += 1
        success = _success_returns(function)
        if not success:
            continue  # the function claims no success
        reasons: List[str] = []
        for call in calls:
            judged = _judge_call(call, function, facts, success)
            if isinstance(judged, SemanticFinding):
                outcome.findings.append(judged)
                reasons = []
                break
            if judged is not None:
                reasons.append(judged)
        for reason in dict.fromkeys(reasons):
            outcome.undecided.append((function, reason))
    return outcome
