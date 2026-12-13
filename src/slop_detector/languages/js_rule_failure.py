"""R1 of the JS/TS hollow channel: failure handling (3.21), unscored review candidates.

Reads the shared facts (js_facts): each function's own try statements and its own
return / throw exits with the try part (try, catch, finally) and the innermost try that
holds them. Placement alone is not reach: a statement counts only when bounded checks
show it is reached on some path (no earlier statement in its blocks always leaves, no
enclosing branch has a literal condition that never holds). Anything else on the way
(a loop, a switch, a label) is not followed: the rule abstains with a reason.

- finally_return_hides_failure: a reached return at the top level of a finally block,
  while the same try statement has a reached explicit throw that leaves it (a throw in
  try when there is no catch, or a throw in catch). The return replaces that error.
- failure_reported_as_success: a catch block that throws nothing and whose own reached
  top-level return is success-shaped: `true` from a function whose other answers are
  `true` too, or an object holding only status fields that agree on success (`ok` /
  `success` true, `status` / `state` / `result` "ok", "success" or "succeeded"; a status
  that is not a known word makes it unclear). This is
  an observation for review, not proof that a failure is hidden.

Not judged: a fallback value (null, false, an empty value), a rethrow, an empty catch, a
cleanup-only finally. Undecided, with the reason: a conditional finally return, one with
no reached escaping throw, a throw whose reach is not shown, a finally that may leave
before its return (an exit inside an earlier statement: the throw's path is not shown
to reach the return), a success shape with a
spread, a repeated or conflicting status field, or data beside it (recovery is possible),
and a `true` that may be the answer of a function returning computed values.
"""

from __future__ import annotations

from typing import Any, List, Optional

from slop_detector.languages.js_facts import (
    FUNCTION_TYPES,
    Exit,
    FunctionFacts,
    ModuleFacts,
    RuleOutcome,
)
from slop_detector.semantic import SemanticFinding

_SUCCESS_FLAGS = frozenset({"ok", "success"})
_STATUS_KEYS = frozenset({"status", "state", "result"})
_SUCCESS_WORDS = frozenset({"ok", "success", "succeeded"})
_ABRUPT = frozenset(
    {"return_statement", "throw_statement", "break_statement", "continue_statement"}
)
# literals only: `undefined` is a name that can be rebound (R1-003)
_NEVER_HOLDS = frozenset({"false", "0", "null", '""', "''"})

_SUCCESS_EVIDENCE = (
    "the catch returns a success-shaped value; review whether this is intentional "
    "recovery or a failure the caller cannot see"
)


def _own_tries(function: FunctionFacts) -> List[Any]:
    """The try statements of this function, not of a function nested in it."""
    found: List[Any] = []
    stack = list(function.node.named_children)
    while stack:
        node = stack.pop()
        if node.type in FUNCTION_TYPES:
            continue
        if node.type == "try_statement":
            found.append(node)
        stack.extend(node.named_children)
    return sorted(found, key=lambda n: n.start_byte)


def _block(clause: Any) -> Any:
    return clause.child_by_field_name("body") if clause is not None else None


def _text(node: Any) -> str:
    return node.text.decode("utf-8", "replace")


def _string_value(node: Any) -> Optional[str]:
    if node.type not in ("string", "template_string"):
        return None
    return _text(node).strip("'\"`").lower()


# --- reach (R1-001) -------------------------------------------------------------------


def _always_leaves(statement: Any) -> bool:
    """The statement ends abruptly on every path the bounded checks follow."""
    kind = statement.type
    if kind in _ABRUPT:
        return True
    if kind in ("statement_block", "else_clause"):
        return any(_always_leaves(child) for child in statement.named_children)
    if kind == "if_statement":
        consequence = statement.child_by_field_name("consequence")
        alternative = statement.child_by_field_name("alternative")
        return (
            alternative is not None
            and consequence is not None
            and _always_leaves(consequence)
            and _always_leaves(alternative)
        )
    return False


def _condition(node: Any) -> str:
    value = node.child_by_field_name("condition")
    while value is not None and value.type == "parenthesized_expression" and value.named_children:
        value = value.named_children[0]
    return _text(value) if value is not None else ""


def _reached(node: Any, block: Any, through_try: bool = False) -> Optional[bool]:
    """Is `node` reached inside `block`? True: on some path; False: an earlier statement
    always leaves, or a branch condition is a literal that never holds; None: something
    on the way (a loop, a switch, a label) is not followed by these checks.
    `through_try`: the body of a try statement on the way is followed (its catch and
    finally are not); a caller that needs it checks a finally itself (R2)."""
    child, parent = node, node.parent
    while child != block and parent is not None:
        kind = parent.type
        if kind == "statement_block":
            for sibling in parent.named_children:
                if sibling == child:
                    break
                if _always_leaves(sibling):
                    return False
        elif kind == "if_statement":
            condition = _condition(parent)
            if child == parent.child_by_field_name("consequence") and condition in _NEVER_HOLDS:
                return False
            if child == parent.child_by_field_name("alternative") and condition == "true":
                return False
        elif kind == "try_statement" and through_try:
            if child != parent.child_by_field_name("body"):
                return None
        elif kind != "else_clause":
            return None
        child, parent = parent, parent.parent
    return True


# --- success shape (R1-002) -------------------------------------------------------------


def _status_signal(name: str, value: Any) -> tuple:
    """(says success, says failure) for one status field; a shorthand has no value."""
    if name in _SUCCESS_FLAGS:
        is_true = value is not None and value.type == "true"
        return is_true, not is_true
    word = _string_value(value) if value is not None else None
    # a status that is not a known word (a variable, a call) may be a failure (R1-004)
    return word in _SUCCESS_WORDS, word not in _SUCCESS_WORDS


def _object_shape(value: Any) -> Optional[str]:
    """For an object: "success" (status fields only, all agreeing on success),
    "unclear" (a spread, a repeated status field, or success and failure together),
    "with_data" (success status beside other data: recovery is possible), or None (no
    success status). Property names keep their case: `OK` is not `ok`."""
    seen: List[str] = []
    success = failure = spread = other = False
    for part in value.named_children:
        if part.type in ("spread_element", "comment"):
            spread |= part.type == "spread_element"
            continue
        key = part.child_by_field_name("key") if part.type == "pair" else part
        name = _text(key).strip("'\"") if key is not None else ""
        if name not in _SUCCESS_FLAGS and name not in _STATUS_KEYS:
            other = True
            continue
        seen.append(name)
        says_success, says_failure = _status_signal(
            name, part.child_by_field_name("value") if part.type == "pair" else None
        )
        success |= says_success
        failure |= says_failure
    if not success:
        return None
    if spread or failure or len(seen) != len(set(seen)):
        return "unclear"
    return "with_data" if other else "success"


def _true_is_an_answer(function: FunctionFacts, try_id: Optional[int]) -> bool:
    """Another return of the function gives a value that is not a success value (a
    computed boolean, `false`, data): then a `true` from this catch may be a default
    answer, as in `isEditable() { try { return !locked; } catch { return true; } }`.
    A success value is the literal `true` or a success object (`{ status: "ok" }`, also
    beside data), as in the Python rule (3.23)."""
    for exit_ in function.exits:
        if exit_.kind != "return" or not exit_.has_value:
            continue
        if exit_.region == "catch" and exit_.try_id == try_id:
            continue
        if not _is_success_value(exit_.node.named_children[0]):
            return True
    return False


def _is_success_value(value: Any) -> bool:
    if value.type == "true":
        return True
    return value.type == "object" and _object_shape(value) in ("success", "with_data")


def _success_shape(function: FunctionFacts, try_id: Optional[int], value: Any) -> Optional[str]:
    if value is None:
        return None
    if value.type == "true":
        return "true_may_be_an_answer" if _true_is_an_answer(function, try_id) else "success"
    if value.type == "object":
        shape = _object_shape(value)
        return f"success_shape_{shape}" if shape in ("unclear", "with_data") else shape
    return None


# --- the rule -----------------------------------------------------------------------------


def _may_leave_before(statement: Any, block: Any) -> bool:
    """An earlier statement of the block holds an exit (return, throw, break, continue)
    outside a nested function: on some path the block may leave before `statement`, so
    the path of a reached throw is not shown to reach it (R1-003)."""
    for sibling in block.named_children:
        if sibling == statement:
            return False
        stack = [sibling]
        while stack:
            node = stack.pop()
            if node.type in _ABRUPT:
                return True
            if node.type not in FUNCTION_TYPES:
                stack.extend(node.named_children)
    return False


def _escaping_throws(node: Any, exits: List[Exit]) -> List[tuple]:
    """(throw, reached) for each explicit throw that leaves the try statement: one in
    catch, or one in try when there is no catch."""
    handler = node.child_by_field_name("handler")
    parts = (
        {"catch": _block(handler)}
        if handler is not None
        else {"try": node.child_by_field_name("body")}
    )
    return [
        (e, _reached(e.node, parts[e.region]))
        for e in exits
        if e.kind == "throw" and e.region in parts
    ]


def _judge_finally(
    function: FunctionFacts, node: Any, exits: List[Exit], outcome: RuleOutcome
) -> None:
    finally_block = _block(node.child_by_field_name("finalizer"))
    finally_returns = [e for e in exits if e.kind == "return" and e.region == "finally"]
    if not finally_returns:
        return
    top = [e for e in finally_returns if e.node.parent == finally_block]
    if not top:
        outcome.undecided.append((function, "conditional_finally_return"))
        return
    reached_top = [e for e in top if _reached(e.node, finally_block)]
    if not reached_top:
        return  # the finally always leaves before its return: nothing is replaced
    reach = _escaping_throws(node, exits)
    escaping = [e for e, reached in reach if reached]
    if escaping and _may_leave_before(reached_top[0].node, finally_block):
        outcome.undecided.append((function, "conditional_exit_before_finally_return"))
    elif escaping:
        outcome.findings.append(
            SemanticFinding(
                function.name,
                "finally_return_hides_failure",
                reached_top[0].line,
                [],
                f"the return in finally replaces the error thrown at line {escaping[0].line}",
            )
        )
    elif any(reached is None for _, reached in reach):
        outcome.undecided.append((function, "escaping_throw_reach_unknown"))
    else:
        outcome.undecided.append((function, "finally_return_without_escaping_throw"))


def _judge_catch(
    function: FunctionFacts, node: Any, exits: List[Exit], outcome: RuleOutcome
) -> None:
    catch_block = _block(node.child_by_field_name("handler"))
    if catch_block is None:
        return
    if any(e.kind == "throw" and e.region == "catch" for e in exits):
        return  # the catch propagates a failure on some path
    outcome.skip(function, _unread_catch_return(exits, catch_block))
    for exit_ in exits:
        if exit_.kind != "return" or exit_.region != "catch" or exit_.node.parent != catch_block:
            continue
        if not _reached(exit_.node, catch_block):
            continue
        value = exit_.node.named_children[0] if exit_.node.named_children else None
        shape = _success_shape(function, node.id, value)
        if shape == "success":
            outcome.findings.append(
                SemanticFinding(
                    function.name, "failure_reported_as_success", exit_.line, [], _SUCCESS_EVIDENCE
                )
            )
        elif shape is not None:
            outcome.undecided.append((function, shape))
        return  # the first reached top-level return is the catch's answer


def _unread_catch_return(exits: List[Exit], catch_block: Any) -> bool:
    """A return of the catch inside a block or a branch: _judge_catch reads only the
    catch's own top-level returns, so the catch's answer is not judged (3.23.1)."""
    return any(
        e.kind == "return" and e.region == "catch" and e.node.parent != catch_block for e in exits
    )


def failure_handling(facts: ModuleFacts, content: str) -> RuleOutcome:
    outcome = RuleOutcome()
    for function in facts.functions:
        tries = _own_tries(function)
        if not tries:
            continue
        outcome.apply(function)
        for node in tries:
            exits = [e for e in function.exits if e.try_id == node.id]
            _judge_finally(function, node, exits, outcome)
            _judge_catch(function, node, exits, outcome)
    return outcome
