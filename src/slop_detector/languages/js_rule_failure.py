"""R1 of the JS/TS hollow channel: failure handling (3.21), unscored review candidates.

Reads the shared facts (js_facts): each function's own try statements and its own
return / throw exits with the try part (try, catch, finally) and the innermost try that
holds them. Nothing is inferred from statement order alone.

- finally_return_hides_failure: a return at the top level of a finally block, while the
  same try statement has an explicit throw that leaves it (a throw in try when there is
  no catch, or a throw in catch). The return replaces that error.
- failure_reported_as_success: a catch block that throws nothing and whose own top-level
  return is a success value: `true`, or an object with `ok` / `success` set to true or
  `status` / `state` / `result` set to "ok", "success" or "succeeded".

Not judged: a fallback value (null, false, an empty value), a rethrow, an empty catch, a
cleanup-only finally. Undecided, with the reason: a finally return that is not at the
top of the block (conditional_finally_return), and one with no explicit throw that
leaves the try (finally_return_without_escaping_throw): what it replaces is not shown.
"""

from __future__ import annotations

from typing import Any, List

from slop_detector.languages.js_facts import (
    FUNCTION_TYPES,
    FunctionFacts,
    ModuleFacts,
    RuleOutcome,
)
from slop_detector.semantic import SemanticFinding

_SUCCESS_FLAGS = frozenset({"ok", "success"})
_STATUS_KEYS = frozenset({"status", "state", "result"})
_SUCCESS_WORDS = frozenset({"ok", "success", "succeeded"})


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


def _string_value(node: Any) -> str:
    return _text(node).strip("'\"`").lower() if node.type in ("string", "template_string") else ""


def _is_success(value: Any) -> bool:
    if value is None:
        return False
    if value.type == "true":
        return True
    if value.type != "object":
        return False
    for pair in value.named_children:
        if pair.type != "pair":
            continue
        key = pair.child_by_field_name("key")
        val = pair.child_by_field_name("value")
        if key is None or val is None:
            continue
        name = _text(key).strip("'\"").lower()
        if name in _SUCCESS_FLAGS and val.type == "true":
            return True
        if name in _STATUS_KEYS and _string_value(val) in _SUCCESS_WORDS:
            return True
    return False


def _true_is_an_answer(function: FunctionFacts, try_id: int) -> bool:
    """Another return of the function gives a value other than the literal true (a
    computed boolean, data): then a `true` from this catch is a default answer, as in
    `isEditable() { try { return !locked; } catch { return true; } }`."""
    for exit_ in function.exits:
        if exit_.kind != "return" or not exit_.has_value:
            continue
        if exit_.region == "catch" and exit_.try_id == try_id:
            continue
        if exit_.node.named_children[0].type != "true":
            return True
    return False


def _judge_try(function: FunctionFacts, node: Any, outcome: RuleOutcome) -> None:
    handler = node.child_by_field_name("handler")
    finally_block = _block(node.child_by_field_name("finalizer"))
    catch_block = _block(handler)
    exits = [e for e in function.exits if e.try_id == node.id]

    finally_returns = [e for e in exits if e.kind == "return" and e.region == "finally"]
    if finally_returns:
        top = [e for e in finally_returns if e.node.parent == finally_block]
        escaping = [
            e
            for e in exits
            if e.kind == "throw"
            and (e.region == "catch" or (e.region == "try" and handler is None))
        ]
        if top and escaping:
            outcome.findings.append(
                SemanticFinding(
                    function.name,
                    "finally_return_hides_failure",
                    top[0].line,
                    [],
                    f"the return in finally replaces the error thrown at line {escaping[0].line}",
                )
            )
        elif top:
            outcome.undecided.append((function, "finally_return_without_escaping_throw"))
        else:
            outcome.undecided.append((function, "conditional_finally_return"))

    if catch_block is None:
        return
    if any(e.kind == "throw" and e.region == "catch" for e in exits):
        return  # the catch propagates a failure on some path
    for exit_ in exits:
        if exit_.kind != "return" or exit_.region != "catch" or exit_.node.parent != catch_block:
            continue
        value = exit_.node.named_children[0] if exit_.node.named_children else None
        if value is not None and value.type == "true" and _true_is_an_answer(function, node.id):
            continue  # a default answer of a function that returns data, not a success report
        if _is_success(value):
            outcome.findings.append(
                SemanticFinding(
                    function.name,
                    "failure_reported_as_success",
                    exit_.line,
                    [],
                    "the catch answers success, so a caller cannot tell the failure from a success",
                )
            )
            return


def failure_handling(facts: ModuleFacts, content: str) -> RuleOutcome:
    outcome = RuleOutcome()
    for function in facts.functions:
        tries = _own_tries(function)
        if not tries:
            continue
        outcome.targets += 1
        for node in tries:
            _judge_try(function, node, outcome)
    return outcome
