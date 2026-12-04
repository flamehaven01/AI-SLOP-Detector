"""3.21 R1: failure handling in JS/TS (languages/js_rule_failure), unscored candidates.

Two contradictions, read from the shared facts, never from statement order alone:
- finally_return_hides_failure: a return at the top of a finally block, while the same
  try statement has an explicit throw that leaves its try or catch part (a throw in
  try with no catch, or a throw in catch). That return replaces the error.
- failure_reported_as_success: a catch block whose own top-level return is a success
  value (true, or an object with ok / success true or status "ok" / "success") and that
  throws nothing.
Protected: a fallback value (null, false, undefined, []), a rethrow, an empty catch, a
cleanup-only finally. Undecided (counted, no candidate): a finally return that is
conditional or has no explicit escaping throw.
"""

from __future__ import annotations

import pytest

from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)


@pytest.fixture
def r1(monkeypatch):
    from slop_detector.languages.js_rule_failure import failure_handling

    monkeypatch.setattr(js_semantic, "RULES", [failure_handling])


def _run(tmp_path, source, name="src/a.js"):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    result = JSAnalyzer(hollow_enabled=True).analyze(str(path))
    return result, [(f.kind, f.line, f.function) for f in result.semantic_findings]


# --- candidates ----------------------------------------------------------------------


def test_a_finally_return_hides_a_throw_from_try_without_catch(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run() {\n  try {\n    throw new Error('failed');\n  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == [("finally_return_hides_failure", 5, "run")]


def test_a_finally_return_hides_a_throw_from_catch(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run() {\n  try { work(); } catch (e) {\n    throw e;\n  } finally {\n    return 1;\n  }\n}\n",
    )
    assert found == [("finally_return_hides_failure", 5, "run")]


@pytest.mark.parametrize(
    "value",
    [
        "true",
        "{ ok: true }",
        "{ success: true }",
        "{ status: 'ok' }",
        "{ success: true, status: 'succeeded' }",
    ],
)
def test_a_catch_that_answers_success(tmp_path, r1, value):
    _, found = _run(
        tmp_path,
        f"async function save(data) {{\n  try {{\n    await db.write(data);\n  }} catch (error) {{\n    return {value};\n  }}\n}}\n",
    )
    assert found == [("failure_reported_as_success", 5, "save")]


# --- protected: legitimate handling ----------------------------------------------------


@pytest.mark.parametrize(
    "value", ["null", "false", "undefined", "[]", "{}", "{ ok: false }", "fallback"]
)
def test_a_fallback_value_is_not_a_success_claim(tmp_path, r1, value):
    _, found = _run(
        tmp_path,
        f"function parse(text) {{\n  try {{\n    return JSON.parse(text);\n  }} catch {{\n    return {value};\n  }}\n}}\n",
    )
    assert found == []


def test_a_rethrow_is_error_propagation(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function f() {\n  try { work(); } catch (e) {\n    log(e);\n    throw e;\n  }\n  return true;\n}\n",
    )
    assert found == []


def test_a_catch_that_throws_on_one_path_is_not_a_success_claim(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function f() {\n  try { work(); } catch (e) {\n    if (fatal(e)) throw e;\n    return true;\n  }\n}\n",
    )
    assert found == []


def test_an_empty_catch_and_a_cleanup_finally_are_not_judged(tmp_path, r1):
    result, found = _run(
        tmp_path,
        "function f() {\n  try { work(); } catch {}\n  try { work(); } finally { close(); }\n  return 1;\n}\n",
    )
    assert found == []
    assert result.semantic_coverage["undecided_functions"] == 0


def test_a_success_return_nested_in_the_catch_is_not_the_catch_answer(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function f() {\n  try { work(); } catch (e) {\n    if (retry(e)) { return true; }\n    return null;\n  }\n}\n",
    )
    assert found == []


# --- undecided --------------------------------------------------------------------------


def test_a_conditional_finally_return_is_undecided(tmp_path, r1):
    result, found = _run(
        tmp_path,
        "function f() {\n  try { throw new Error('x'); } finally {\n    if (done) { return 1; }\n  }\n}\n",
    )
    assert found == []
    assert result.semantic_coverage["unknown_reasons"] == {
        "failure_handling:conditional_finally_return": 1
    }


def test_a_finally_return_without_an_escaping_throw_is_undecided(tmp_path, r1):
    # the throw in try is handled by the catch; what finally replaces is not shown here
    result, found = _run(
        tmp_path,
        "function f() {\n  try { throw new Error('x'); } catch (e) { log(e); } finally {\n    return 1;\n  }\n}\n",
    )
    assert found == []
    assert result.semantic_coverage["unknown_reasons"] == {
        "failure_handling:finally_return_without_escaping_throw": 1
    }


# --- function boundaries ------------------------------------------------------------------


def test_a_throw_inside_a_nested_function_is_not_the_try_s_throw(tmp_path, r1):
    result, found = _run(
        tmp_path,
        "function f() {\n  try {\n    const g = () => { throw new Error('x'); };\n  } finally {\n    return 1;\n  }\n}\n",
    )
    assert ("finally_return_hides_failure", 5, "f") not in found


def test_a_function_in_a_default_parameter_is_judged_on_its_own(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function outer(cb = () => {\n  try { throw new Error('x'); } finally { return true; }\n}) {\n  return cb;\n}\n",
    )
    assert [(k, fn) for k, _, fn in found] == [("finally_return_hides_failure", "cb")]


def test_the_innermost_try_owns_the_throw(tmp_path, r1):
    # the inner try handles its throw; the outer finally return has no escaping throw
    _, found = _run(
        tmp_path,
        "function f() {\n  try {\n    try { throw new Error('x'); } catch (e) { log(e); }\n  } finally {\n    return 1;\n  }\n}\n",
    )
    assert found == []


# --- contract ---------------------------------------------------------------------------------


def test_r1_targets_functions_with_a_try_statement(tmp_path, r1):
    result, _ = _run(
        tmp_path,
        "function a() { try { x(); } catch { return null; } }\nfunction b() { return 1; }\nconst c = () => { try { y(); } finally { z(); } };\n",
    )
    coverage = result.semantic_coverage
    assert coverage["functions"] == 3 and coverage["rule_targets"] == {"failure_handling": 2}


def test_r1_changes_no_scored_issue(tmp_path, monkeypatch):
    from slop_detector.languages.js_rule_failure import failure_handling

    source = "function run() {\n  console.log(1);\n  try { throw new Error('x'); } finally { return true; }\n}\n"
    monkeypatch.setattr(js_semantic, "RULES", [])
    without, _ = _run(tmp_path, source)
    monkeypatch.setattr(js_semantic, "RULES", [failure_handling])
    with_rule, found = _run(tmp_path, source)
    assert found
    assert [i.to_dict() for i in with_rule.issues] == [i.to_dict() for i in without.issues]
    assert (with_rule.slop_score, with_rule.status) == (without.slop_score, without.status)


def test_r1_is_registered_by_default():
    from slop_detector.languages.js_rule_failure import failure_handling

    assert failure_handling in js_semantic.RULES


# --- corpus finding (langflow tableComponent): a predicate's default answer ---------------


def test_true_from_a_predicate_catch_is_a_default_answer_not_a_success(tmp_path, r1):
    # the other path answers a computed boolean: true is a value of that answer
    result, found = _run(
        tmp_path,
        "const isEditable = (rows) => {\n  try {\n    const any = rows.some(Boolean);\n    return !any;\n"
        "  } catch (_error) {\n    // default to editable\n    return true;\n  }\n};\n",
    )
    assert found == []
    # not shown to be correct either: recorded as undecided, with the reason
    assert result.semantic_coverage["unknown_reasons"] == {
        "failure_handling:true_may_be_an_answer": 1
    }


def test_true_is_a_success_claim_when_the_function_only_answers_true(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "async function sync(item) {\n  try {\n    await api.put(item);\n    return true;\n"
        "  } catch (e) {\n    return true;\n  }\n}\n",
    )
    assert found == [("failure_reported_as_success", 6, "sync")]


# --- R1-001: a statement must be reached, not only placed ------------------------------


def _reasons(result):
    return result.semantic_coverage["unknown_reasons"]


def test_r1_001_a_throw_after_a_return_in_try_is_not_reached(tmp_path, r1):
    result, found = _run(
        tmp_path,
        "function run() {\n  try {\n    return 7;\n    throw new Error('failed');\n"
        "  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"failure_handling:finally_return_without_escaping_throw": 1}


def test_r1_001_a_finally_return_after_a_throw_in_finally_is_not_reached(tmp_path, r1):
    # the finally throws: the error reaches the caller, nothing is hidden
    _, found = _run(
        tmp_path,
        "function run() {\n  try {\n    throw new Error('failed');\n  } finally {\n"
        "    throw new Error('cleanup failed');\n    return true;\n  }\n}\n",
    )
    assert found == []


def test_r1_001_a_throw_in_a_statically_false_branch_is_not_reached(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run() {\n  try {\n    if (false) {\n      throw new Error('failed');\n    }\n"
        "  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == []


def test_r1_001_a_throw_in_the_else_of_a_literal_true_is_not_reached(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run() {\n  try {\n    if (true) {\n      work();\n    } else {\n"
        "      throw new Error('failed');\n    }\n  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == []


def test_r1_001_a_throw_after_an_if_else_that_always_returns_is_not_reached(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run(a) {\n  try {\n    if (a) { return 1; } else { return 2; }\n"
        "    throw new Error('failed');\n  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == []


def test_r1_001_a_throw_under_a_real_condition_is_reached(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run(bad) {\n  try {\n    if (bad) {\n      throw new Error('failed');\n    }\n"
        "  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == [("finally_return_hides_failure", 7, "run")]


def test_r1_001_a_throw_in_a_loop_is_undecided(tmp_path, r1):
    # reaching it depends on the loop: not shown by the bounded checks
    result, found = _run(
        tmp_path,
        "function run(items) {\n  try {\n    for (const i of items) { throw i; }\n"
        "  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"failure_handling:escaping_throw_reach_unknown": 1}


def test_r1_001_a_success_return_after_an_if_else_that_returns_in_catch_is_not_reached(
    tmp_path, r1
):
    _, found = _run(
        tmp_path,
        "function f(a) {\n  try { work(); } catch (e) {\n"
        "    if (a) { return null; } else { return null; }\n    return true;\n  }\n}\n",
    )
    assert found == []


# --- R1-002: a success-shaped value is not yet a hidden failure --------------------------


@pytest.mark.parametrize(
    "value, reason",
    [
        ("{ ok: true, ok: false }", "success_shape_unclear"),
        ("{ status: 'ok', status: code }", "success_shape_unclear"),
        ("{ ok: true, ...result }", "success_shape_unclear"),
        ("{ success: true, status: 'failed' }", "success_shape_unclear"),
        ("{ ok: true, data: cachedData }", "success_shape_with_data"),
        ('{ status: "success", data }', "success_shape_with_data"),
    ],
)
def test_r1_002_an_unclear_or_recovering_success_shape_is_undecided(tmp_path, r1, value, reason):
    result, found = _run(
        tmp_path,
        f"async function load(data) {{\n  try {{\n    return await fetchRemote();\n  }} catch {{\n"
        f"    return {value};\n  }}\n}}\n",
    )
    assert found == []
    assert _reasons(result) == {f"failure_handling:{reason}": 1}


def test_r1_004_an_unknown_status_beside_a_success_flag_is_unclear(tmp_path, r1):
    result, found = _run(
        tmp_path,
        "async function load(code) {\n  try {\n    return await fetchRemote();\n  } catch {\n"
        "    return { ok: true, status: code };\n  }\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"failure_handling:success_shape_unclear": 1}


# --- R1-003: reached separately is not reached together ---------------------------------


def test_r1_003_a_conditional_exit_before_the_finally_return_is_undecided(tmp_path, r1):
    # when the try throws, the finally may throw too: the return is not shown to be on
    # the failing path
    result, found = _run(
        tmp_path,
        "function run(bad) {\n  try {\n    if (bad) {\n      throw new Error('failed');\n    }\n"
        "  } finally {\n    if (bad) {\n      throw new Error('cleanup failed');\n    }\n"
        "    return true;\n  }\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"failure_handling:conditional_exit_before_finally_return": 1}


def test_r1_003_a_finally_without_earlier_exits_still_hides_the_throw(tmp_path, r1):
    _, found = _run(
        tmp_path,
        "function run(bad) {\n  try {\n    if (bad) {\n      throw new Error('failed');\n    }\n"
        "  } finally {\n    if (bad) {\n      log('cleanup');\n    }\n    return true;\n  }\n}\n",
    )
    assert found == [("finally_return_hides_failure", 10, "run")]


def test_r1_003_undefined_is_a_name_not_a_literal_condition(tmp_path, r1):
    # `undefined` can be rebound: a branch on it is not taken as never holding
    _, found = _run(
        tmp_path,
        "function run() {\n  try {\n    if (undefined) {\n      throw new Error('failed');\n    }\n"
        "  } finally {\n    return true;\n  }\n}\n",
    )
    assert found == [("finally_return_hides_failure", 7, "run")]


def test_r1_002_property_names_are_case_sensitive(tmp_path, r1):
    result, found = _run(
        tmp_path,
        "async function load() {\n  try {\n    return await fetchRemote();\n  } catch {\n"
        "    return { OK: true };\n  }\n}\n",
    )
    assert found == [] and _reasons(result) == {}


def test_r1_002_the_finding_states_the_observation_not_a_verdict(tmp_path, r1):
    result, _ = _run(
        tmp_path,
        "function save() {\n  try { work(); } catch (e) {\n    return { ok: true };\n  }\n}\n",
    )
    (finding,) = result.semantic_findings
    assert "success-shaped" in finding.evidence and "intentional recovery" in finding.evidence
