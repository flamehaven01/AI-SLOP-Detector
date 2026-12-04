"""3.21 R2: success before completion in JS/TS (languages/js_rule_async), unscored.

A function calls an async function declared in the same file, does not wait for the
Promise (the call stands as a statement), and returns success after it in the same
block. A JS async function starts running when it is called (not Python's coroutine
that never runs): the work may still be running, or fail, after the caller answered
success. Only a stable call target counts; anything that can rebind the name, or a
Promise whose use is not shown, is undecided with the reason.
"""

from __future__ import annotations

import pytest

from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

HEAD = "import db from './db';\n"  # module code: top-level names are not globals
PERSIST = "async function persist(data) {\n  await db.write(data);\n}\n"  # lines 2-4


@pytest.fixture
def r2(monkeypatch):
    from slop_detector.languages.js_rule_async import async_completion

    monkeypatch.setattr(js_semantic, "RULES", [async_completion])


def _run(tmp_path, body, head=HEAD + PERSIST, name="src/a.js"):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body, encoding="utf-8")
    result = JSAnalyzer(hollow_enabled=True).analyze(str(path))
    found = [(f.kind, f.line, f.function) for f in result.semantic_findings]
    return result, found


def _reasons(result):
    return result.semantic_coverage["unknown_reasons"]


def _targets(result):
    return result.semantic_coverage["rule_targets"]["async_completion"]


# --- candidates (save starts at line 5) --------------------------------------------------


def test_a_discarded_async_call_before_a_success_return(tmp_path, r2):
    result, found = _run(
        tmp_path, "async function save(data) {\n  persist(data);\n  return true;\n}\n"
    )
    assert found == [("success_before_completion", 6, "save")]
    (finding,) = result.semantic_findings
    assert finding.inputs == ["persist"] and "not awaited" in finding.evidence


def test_a_sync_caller_returning_a_success_object(tmp_path, r2):
    _, found = _run(
        tmp_path, "function save(data) {\n  persist(data);\n  return { ok: true };\n}\n"
    )
    assert found == [("success_before_completion", 6, "save")]


def test_a_commonjs_file_is_not_a_script(tmp_path, r2):
    _, found = _run(
        tmp_path,
        "async function save(data) {\n  persist(data);\n  return true;\n}\nmodule.exports = { save };\n",
        head="const db = require('./db');\n" + PERSIST,
    )
    assert found == [("success_before_completion", 6, "save")]


# --- protected: the Promise is waited for or passed on, or nothing claims success ---------


@pytest.mark.parametrize(
    "body",
    [
        "async function save(data) {\n  await persist(data);\n  return true;\n}\n",
        "function save(data) {\n  return persist(data);\n}\n",
        "async function save(data) {\n  persist(data);\n  return;\n}\n",
        "async function save(data) {\n  persist(data);\n  return data;\n}\n",
        "async function save(data) {\n  persist(data);\n}\n",
    ],
)
def test_waiting_passing_on_or_no_success_claim_is_not_a_candidate(tmp_path, r2, body):
    result, found = _run(tmp_path, body)
    assert found == [] and _reasons(result) == {}
    assert _targets(result) == 1


@pytest.mark.parametrize(
    "head",
    [
        HEAD + "function persist(data) {\n  db.write(data);\n}\n",
        HEAD + "async function* persist(data) {\n  yield db.write(data);\n}\n",
    ],
)
def test_a_sync_or_async_generator_callee_is_not_a_target(tmp_path, r2, head):
    result, found = _run(
        tmp_path, "function save(data) {\n  persist(data);\n  return true;\n}\n", head=head
    )
    assert found == [] and _targets(result) == 0


def test_a_parameter_named_like_the_async_function_is_not_it(tmp_path, r2):
    result, found = _run(tmp_path, "function save(persist) {\n  persist();\n  return true;\n}\n")
    assert found == [] and _targets(result) == 0


def test_a_call_in_a_nested_function_is_that_function_s(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "function save(data) {\n  const later = () => { persist(data); };\n  return true;\n}\n",
    )
    assert found == [] and _reasons(result) == {}


# --- undecided: the Promise's use is not shown -------------------------------------------


@pytest.mark.parametrize(
    "statement, reason",
    [
        ("const pending = persist(data);", "promise_stored"),
        ("void persist(data);", "promise_voided"),
        ("persist(data).catch(log);", "promise_handler_attached"),
        ("persist(data).finally(done);", "promise_handler_attached"),
        ("persist(data).then(done);", "promise_handler_attached"),
        ("tasks.push(persist(data));", "promise_flow_unknown"),
    ],
)
def test_a_promise_whose_use_is_not_shown_is_undecided(tmp_path, r2, statement, reason):
    result, found = _run(
        tmp_path, f"async function save(data) {{\n  {statement}\n  return true;\n}}\n"
    )
    assert found == []
    assert _reasons(result) == {f"async_completion:{reason}": 1}


def test_a_success_return_off_the_call_s_block_is_undecided(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "async function save(data, now) {\n  if (now) persist(data);\n  return true;\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:success_return_off_call_path": 1}


def test_a_returned_call_beside_a_success_return_is_passed_on(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "function save(data, wait) {\n  if (wait) return persist(data);\n  return { ok: true };\n}\n",
    )
    assert found == [] and _reasons(result) == {}


def test_a_success_return_before_the_call_is_not_its_answer(tmp_path, r2):
    # the call after it is never reached; no return follows it
    result, found = _run(
        tmp_path,
        "async function save(data) {\n  return { ok: true };\n  persist(data);\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:success_return_off_call_path": 1}


def test_a_call_in_a_switch_case_is_not_followed(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "async function save(data, mode) {\n  switch (mode) {\n    case 1:\n      persist(data);\n"
        "      return true;\n  }\n  return true;\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:call_path_reach_unknown": 1}


def test_true_from_a_function_that_also_answers_computed_values_is_undecided(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "async function save(data) {\n  if (!data) return isEmpty(data);\n  persist(data);\n"
        "  return true;\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:true_may_be_an_answer": 1}


# --- undecided: the call target is not stable ----------------------------------------------


@pytest.mark.parametrize(
    "extra, reason",
    [
        ("function swap() {\n  persist = syncReplacement;\n}\n", "call_target_rebound"),
        ("function swap() {\n  [persist] = [syncReplacement];\n}\n", "call_target_rebound"),
        ("var persist = syncReplacement;\n", "call_target_rebound"),
        ("function persist(data) {\n  return 1;\n}\n", "call_target_rebound"),
        ("function run(code) {\n  eval(code);\n}\n", "call_target_eval"),
        ("function g(x) {\n  if (x) { function persist() {} }\n}\n", "call_target_block_ambiguous"),
    ],
)
def test_a_call_target_that_can_be_rebound_is_undecided(tmp_path, r2, extra, reason):
    result, found = _run(
        tmp_path, "async function save(data) {\n  persist(data);\n  return true;\n}\n" + extra
    )
    assert found == []
    assert _reasons(result) == {f"async_completion:{reason}": 1}


def test_a_named_function_expression_of_that_name_calls_itself(tmp_path, r2):
    # B12-002: inside `function persist() {}` the name is the expression itself, not the
    # outer async declaration, so the call is not a target at all
    result, found = _run(
        tmp_path, "const handler = function persist() {\n  persist();\n  return true;\n};\n"
    )
    assert found == [] and _reasons(result) == {}
    assert _targets(result) == 0


@pytest.mark.parametrize(
    "tail",
    [
        "",  # no module signal: a script, where other scripts can rebind the global
        "function show() {\n  console.log(module);\n}\n",  # a bare mention (R2-002)
        "if (typeof module !== 'undefined') module.exports = { save };\n",  # UMD
        "module.exports = { save };\nif (typeof define === 'function') define(save);\n",
    ],
)
def test_r2_002_a_module_environment_not_shown_is_undecided(tmp_path, r2, tail):
    result, found = _run(
        tmp_path,
        "async function save(data) {\n  persist(data);\n  return true;\n}\n" + tail,
        head="async function persist(data) {\n  await db.write(data);\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:call_target_module_unknown": 1}


def test_r2_002_a_commonjs_candidate_states_its_assumption(tmp_path, r2):
    result, _ = _run(
        tmp_path,
        "async function save(data) {\n  persist(data);\n  return true;\n}\nmodule.exports = { save };\n",
        head="async function persist(data) {\n  await db.write(data);\n}\n",
    )
    (finding,) = result.semantic_findings
    assert "assumes a CommonJS module scope" in finding.evidence


# --- R2-003: dynamic scope ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra, reason",
    [
        ("function run(code) {\n  (eval)(code);\n}\n", "call_target_eval"),
        ("function run(o) {\n  with (o) {\n    go();\n  }\n}\n", "call_target_dynamic_scope"),
    ],
)
def test_r2_003_dynamic_scope_is_undecided(tmp_path, r2, extra, reason):
    result, found = _run(
        tmp_path,
        "async function save(data) {\n  persist(data);\n  return true;\n}\n" + extra,
        head="const db = require('./db');\n" + PERSIST,
    )
    assert found == []
    assert _reasons(result) == {f"async_completion:{reason}": 1}


# --- R2-001: the call's block must itself be reached ----------------------------------------


def test_r2_001_a_call_in_a_statically_false_branch_claims_nothing(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "function save() {\n  if (false) {\n    persist();\n    return true;\n  }\n  return true;\n}\n",
    )
    assert found == [] and _reasons(result) == {}


def test_r2_001_a_call_in_a_loop_is_undecided(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "function save(items) {\n  for (const i of items) {\n    persist(i);\n    return true;\n  }\n"
        "  return true;\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:call_path_reach_unknown": 1}


def test_r2_001_a_finally_can_override_the_success_return(tmp_path, r2):
    result, found = _run(
        tmp_path,
        "function save() {\n  try {\n    persist();\n    return { ok: true };\n  } finally {\n"
        "    throw new Error('failed');\n  }\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"async_completion:finally_may_override_success": 1}


def test_r2_001_a_try_without_finally_is_followed(tmp_path, r2):
    _, found = _run(
        tmp_path,
        "function save() {\n  try {\n    persist();\n    return { ok: true };\n  } catch (e) {\n"
        "    throw e;\n  }\n}\n",
    )
    assert found == [("success_before_completion", 7, "save")]


# --- contract ----------------------------------------------------------------------------------


def test_r2_changes_no_scored_issue(tmp_path, monkeypatch):
    from slop_detector.languages.js_rule_async import async_completion

    body = (
        "async function save(data) {\n  console.log(data);\n  persist(data);\n  return true;\n}\n"
    )
    monkeypatch.setattr(js_semantic, "RULES", [])
    without, _ = _run(tmp_path, body)
    monkeypatch.setattr(js_semantic, "RULES", [async_completion])
    with_rule, found = _run(tmp_path, body)
    assert found
    assert [i.to_dict() for i in with_rule.issues] == [i.to_dict() for i in without.issues]
    assert (with_rule.slop_score, with_rule.status) == (without.slop_score, without.status)


def test_r2_is_registered_by_default():
    from slop_detector.languages.js_rule_async import async_completion

    assert async_completion in js_semantic.RULES


def test_r2_kind_is_in_the_hollow_work_order_family():
    import json
    from pathlib import Path

    import slop_detector

    rules = json.loads(
        (Path(slop_detector.__file__).parent / "config" / "work_order_rules.json").read_text(
            encoding="utf-8"
        )
    )
    assert "success_before_completion" in json.dumps(rules["families"]["hollow"]["rules"])
