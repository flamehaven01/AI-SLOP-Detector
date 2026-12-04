"""3.21 R3: an input ignored by a function with a constant result (languages/js_rule_input).

Not an unused-parameter linter. A candidate needs all of: a function declaration whose
trailing parameter (after the last one it reads, typescript-eslint's after-used; not
`_`-named) is never read as a value; every return gives the same constant (a literal
or a success-only status object) and the body ends in a return; a local call that
passes a value at that position; and a closed contract (not exported, not referenced
other than by a direct call, not rebound, no arguments / eval / with, a simple
parameter, module scope shown). Where the contract is not shown the rule abstains with
the reason. Unscored, like R1 and R2.
"""

from __future__ import annotations

import pytest

from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

HEAD = "export {};\n"  # module code, nothing exported


@pytest.fixture
def r3(monkeypatch):
    from slop_detector.languages.js_rule_input import input_contract

    monkeypatch.setattr(js_semantic, "RULES", [input_contract])


def _run(tmp_path, body, head=HEAD, name="src/a.js"):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body, encoding="utf-8")
    result = JSAnalyzer().analyze(str(path))
    found = [(f.kind, f.line, f.function, f.inputs) for f in result.semantic_findings]
    return result, found


def _reasons(result):
    return result.semantic_coverage["unknown_reasons"]


def _targets(result):
    return result.semantic_coverage["rule_targets"]["input_contract"]


KIND = "input_ignored_with_constant_result"

# --- candidates ------------------------------------------------------------------------------


def test_an_ignored_input_with_a_constant_result_and_a_local_call(tmp_path, r3):
    result, found = _run(
        tmp_path,
        "function validate(input) {\n  return true;\n}\nconst accepted = validate(record);\n",
    )
    assert found == [(KIND, 2, "validate", ["input"])]
    (finding,) = result.semantic_findings
    assert "does not read its value" in finding.evidence and "constant result" in finding.evidence


def test_a_success_object_is_a_constant_result(tmp_path, r3):
    _, found = _run(tmp_path, "function check(item) {\n  return { ok: true };\n}\ncheck(row);\n")
    assert found == [(KIND, 2, "check", ["item"])]


def test_after_used_only_trailing_inputs_count(tmp_path, r3):
    _, found = _run(
        tmp_path, "function store(key, value) {\n  log(key);\n  return true;\n}\nstore('a', 1);\n"
    )
    assert found == [(KIND, 2, "store", ["value"])]


def test_a_type_only_reference_is_not_a_value_read(tmp_path, r3):
    _, found = _run(
        tmp_path,
        "function same(input: string, other: typeof input): boolean {\n  return true;\n}\n"
        "same('a', 'b');\n",
        name="src/a.ts",
    )
    assert found == [(KIND, 2, "same", ["input", "other"])]


def test_a_call_inside_another_function_is_local_evidence(tmp_path, r3):
    _, found = _run(
        tmp_path,
        "function validate(input) {\n  return true;\n}\nfunction run() {\n"
        "  return validate(record);\n}\n",
    )
    assert found == [(KIND, 2, "validate", ["input"])]


def test_a_redeclared_function_is_undecided(tmp_path, r3):
    result, found = _run(
        tmp_path,
        "function f(input) {\n  return true;\n}\nfunction f(input) {\n  return true;\n}\nf(1);\n",
    )
    assert found == []
    assert _reasons(result) == {"input_contract:call_target_rebound": 2}


def test_a_ts_this_parameter_is_not_an_argument_position(tmp_path, r3):
    # `this` is bound by the call, not passed: `input` is the first argument
    _, found = _run(
        tmp_path,
        "function check(this: Window, input: string): boolean {\n  return true;\n}\n"
        "check('a');\n",
        name="src/a.ts",
    )
    assert found == [(KIND, 2, "check", ["input"])]


def test_a_ts_this_only_function_is_not_a_target(tmp_path, r3):
    result, found = _run(
        tmp_path,
        "function f(this: Window): boolean {\n  return true;\n}\nf();\n",
        name="src/a.ts",
    )
    assert found == [] and _targets(result) == 0


def test_a_commonjs_candidate_states_its_assumption(tmp_path, r3):
    result, found = _run(
        tmp_path,
        "function validate(input) {\n  return true;\n}\nvalidate(record);\n",
        head="const db = require('./db');\n",
    )
    assert [f[0] for f in found] == [KIND]
    assert "assumes a CommonJS module scope" in result.semantic_findings[0].evidence


# --- protected: the input is used, intentionally unused, or the result is not constant -------


@pytest.mark.parametrize(
    "body",
    [
        "function save(input) {\n  database.write(input);\n  return true;\n}\nsave(x);\n",
        "function make(input) {\n  const g = () => input;\n  g();\n  return true;\n}\nmake(1);\n",
        "function f(_input) {\n  return true;\n}\nf(1);\n",
        "function handler(req, res) {\n  res.end();\n  return true;\n}\nhandler(1, 2);\n",
        "function f(input) {\n  return compute();\n}\nf(1);\n",
        "function f(input) {\n  if (ready) return true;\n  return false;\n}\nf(1);\n",
        "function f(input) {\n  if (ready) return true;\n}\nf(1);\n",
        "function f(input) {\n  work();\n}\nf(1);\n",
        "function f(input) {\n  return;\n}\nf(1);\n",
        "function f(input) {\n  if (ready) return compute();\n  return true;\n}\nf(1);\n",
        "function f(input) {\n  return { items: [] };\n}\nf(1);\n",
    ],
)
def test_a_used_or_underscore_input_or_a_varying_result_is_not_judged(tmp_path, r3, body):
    result, found = _run(tmp_path, body)
    assert found == [] and _reasons(result) == {}


@pytest.mark.parametrize(
    "body",
    [
        "const o = {\n  m(input) {\n    return true;\n  },\n};\no.m(1);\n",
        "const f = (input) => true;\nf(1);\n",
        "const f = function named(input) {\n  return true;\n};\nf(1);\n",
        "class A {\n  m(input) {\n    return true;\n  }\n}\n",
        "function f() {\n  return true;\n}\nf();\n",
        "function* gen(input) {\n  return true;\n}\ngen(1);\n",
    ],
)
def test_methods_expressions_and_no_parameter_functions_are_not_targets(tmp_path, r3, body):
    result, found = _run(tmp_path, body)
    assert found == [] and _targets(result) == 0


# --- undecided: the input contract is not shown ----------------------------------------------


@pytest.mark.parametrize(
    "body, reason",
    [
        ("export function validate(input) {\n  return true;\n}\nvalidate(1);\n", "exported_api"),
        (
            "function handler(input) {\n  return true;\n}\nregisterCallback(handler);\nhandler(1);\n",
            "function_escapes",
        ),
        (
            "function handler(input) {\n  return true;\n}\nconst callback = handler;\nhandler(1);\n",
            "function_escapes",
        ),
        (
            "function f(input) {\n  log(arguments);\n  return true;\n}\nf(1);\n",
            "input_contract_open",
        ),
        ("function f(input) {\n  eval(code);\n  return true;\n}\nf(1);\n", "input_contract_open"),
        ("function f({ a }) {\n  return true;\n}\nf({});\n", "input_shape_unsupported"),
        ("function f(...items) {\n  return true;\n}\nf(1);\n", "input_shape_unsupported"),
        ("function f(input = 1) {\n  return true;\n}\nf(2);\n", "input_shape_unsupported"),
        ("function f(input) {\n  input = 1;\n  return true;\n}\nf(2);\n", "input_overwritten"),
        ("function f(input) {\n  return true;\n}\nf = other;\nf(1);\n", "call_target_rebound"),
        # R3-003: a module-level direct eval may rebind or reference the function
        ("function f(input) {\n  return true;\n}\neval(code);\nf(1);\n", "call_target_eval"),
        ("function f(input) {\n  return true;\n}\n", "no_local_call_evidence"),
        ("function f(input) {\n  return true;\n}\nf();\n", "no_local_call_evidence"),
        ("function f(input) {\n  return true;\n}\nf(...args);\n", "no_local_call_evidence"),
        (  # the name is g's parameter there: no call of the module-level f
            "function f(input) {\n  return true;\n}\nfunction g(f) {\n  f(1);\n}\n",
            "no_local_call_evidence",
        ),
    ],
)
def test_an_input_contract_not_shown_is_undecided(tmp_path, r3, body, reason):
    result, found = _run(tmp_path, body)
    assert found == []
    assert _reasons(result) == {f"input_contract:{reason}": 1}


@pytest.mark.parametrize(
    "head",
    [
        "",  # a script: other scripts may call the global function
        "if (typeof module !== 'undefined') module.exports = {};\n",  # UMD probe
    ],
)
def test_a_module_environment_not_shown_is_undecided(tmp_path, r3, head):
    result, found = _run(
        tmp_path, "function validate(input) {\n  return true;\n}\nvalidate(record);\n", head=head
    )
    assert found == []
    assert _reasons(result) == {"input_contract:call_target_module_unknown": 1}


def test_r3_003_a_module_level_with_leaves_the_call_target_open(tmp_path, r3):
    # `validate(record)` inside `with (o)` may call o.validate
    result, found = _run(
        tmp_path,
        "function validate(input) {\n  return true;\n}\nwith (o) {\n  validate(record);\n}\n",
        head="const db = require('./db');\n",
    )
    assert found == []
    assert _reasons(result) == {"input_contract:call_target_dynamic_scope": 1}


def test_r3_003_a_block_function_of_the_same_name_is_ambiguous(tmp_path, r3):
    result, found = _run(
        tmp_path,
        "function validate(input) {\n  return true;\n}\nif (strict) {\n"
        "  function validate(input) {\n    return true;\n  }\n}\nvalidate(record);\n",
    )
    assert found == []
    assert _reasons(result) == {"input_contract:call_target_block_ambiguous": 2}


def test_r3_001_whitespace_inside_a_string_is_content(tmp_path, r3):
    result, found = _run(
        tmp_path,
        'function check(input) {\n  if (ready) return "not ready";\n  return "notready";\n}\n'
        "check(record);\n",
    )
    assert found == [] and _reasons(result) == {}


def test_r3_001_layout_whitespace_does_not_split_a_constant(tmp_path, r3):
    _, found = _run(
        tmp_path,
        "function check(input) {\n  if (ready) return { ok: true };\n  return {ok:true};\n}\n"
        "check(record);\n",
    )
    assert found == [(KIND, 2, "check", ["input"])]


def test_r3_002_each_reported_input_has_call_evidence(tmp_path, r3):
    # `options` receives no value at any call: it is not reported
    _, found = _run(
        tmp_path,
        "function validate(input, options) {\n  return true;\n}\nvalidate(record);\n",
    )
    assert found == [(KIND, 2, "validate", ["input"])]


def test_r3_002_evidence_may_come_from_different_calls(tmp_path, r3):
    _, found = _run(
        tmp_path,
        "function validate(input, options) {\n  return true;\n}\nvalidate(a);\nvalidate(b, c);\n",
    )
    assert found == [(KIND, 2, "validate", ["input", "options"])]


def test_a_with_statement_opens_the_contract(tmp_path, r3):
    result, found = _run(
        tmp_path,
        "function f(o, input) {\n  with (o) {\n    go();\n  }\n  return true;\n}\nf(1, 2);\n",
        head="const db = require('./db');\n",
    )
    assert found == []
    assert _reasons(result) == {"input_contract:input_contract_open": 1}


# --- contract ----------------------------------------------------------------------------------


def test_r3_targets_function_declarations_with_parameters(tmp_path, r3):
    result, _ = _run(
        tmp_path,
        "function a(x) {\n  return x;\n}\nfunction b() {}\nconst c = (y) => y;\nfunction d(z) {}\n",
    )
    assert _targets(result) == 2


def test_r3_changes_no_scored_issue(tmp_path, monkeypatch):
    from slop_detector.languages.js_rule_input import input_contract

    body = "function validate(input) {\n  console.log(1);\n  return true;\n}\nvalidate(record);\n"
    monkeypatch.setattr(js_semantic, "RULES", [])
    without, _ = _run(tmp_path, body)
    monkeypatch.setattr(js_semantic, "RULES", [input_contract])
    with_rule, found = _run(tmp_path, body)
    assert found
    assert [i.to_dict() for i in with_rule.issues] == [i.to_dict() for i in without.issues]
    assert (with_rule.slop_score, with_rule.status) == (without.slop_score, without.status)


def test_r3_is_registered_by_default():
    from slop_detector.languages.js_rule_input import input_contract

    assert input_contract in js_semantic.RULES


def test_r3_kind_is_in_the_input_work_order_family():
    import json
    from pathlib import Path

    import slop_detector

    rules = json.loads(
        (Path(slop_detector.__file__).parent / "config" / "work_order_rules.json").read_text(
            encoding="utf-8"
        )
    )
    assert KIND in rules["families"]["input"]["rules"]
