"""3.21 R4: success without effect (languages/js_rule_effect).

The same contract as Python's success_without_effect, narrower: a function
declaration whose every return reports success (true, or a status-only success
object; the body ends in a return), that makes calls, and whose calls all resolve to
same-file function declarations shown to have no effect. "No effect" is positive
evidence, not an effect not found: every node of the bodies run must be a construct
known to run no code the file does not show (an allowlist). A store to a property or
an outer binding is an observed effect (no claim); anything else outside the
allowlist (a call that does not resolve to a closed same-file function, a property
read that may run a getter, `new`, a nested function, a global read, other syntax),
or an unstable call target, leaves the effect unknown: undecided with the reason.
A log line is a call like any other. Unscored, like R1-R3.
"""

from __future__ import annotations

import pytest

from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

HEAD = "export {};\n"  # module code, nothing exported
KIND = "success_without_effect"
WRITE = "function writeRecord(record) {\n  return null;\n}\n"  # lines 2-4


@pytest.fixture
def r4(monkeypatch):
    from slop_detector.languages.js_rule_effect import effect_contract

    monkeypatch.setattr(js_semantic, "RULES", [effect_contract])


def _run(tmp_path, body, head=HEAD, name="src/a.js"):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body, encoding="utf-8")
    result = JSAnalyzer(hollow_enabled=True).analyze(str(path))
    found = [(f.kind, f.line, f.function, f.inputs) for f in result.semantic_findings]
    return result, found


def _reasons(result):
    return result.semantic_coverage["unknown_reasons"]


def _targets(result):
    return result.semantic_coverage["rule_targets"]["effect_contract"]


def _save(work, result="{ ok: true }"):
    """save() at line 5, after WRITE."""
    return WRITE + "function save(record) {\n" + work + "  return " + result + ";\n}\n"


# --- candidates ------------------------------------------------------------------------------


def test_a_work_call_to_a_function_with_no_effect(tmp_path, r4):
    result, found = _run(tmp_path, _save("  writeRecord(record);\n"))
    assert found == [(KIND, 5, "save", [])]
    (finding,) = result.semantic_findings
    assert "writeRecord" in finding.evidence and "no effect" in finding.evidence


def test_true_is_a_success_report(tmp_path, r4):
    _, found = _run(tmp_path, _save("  writeRecord(record);\n", "true"))
    assert found == [(KIND, 5, "save", [])]


def test_no_effect_holds_through_a_chain_of_closed_calls(tmp_path, r4):
    result, found = _run(
        tmp_path,
        "function encode(record) {\n  return record;\n}\n"
        "function writeRecord(record) {\n  const row = encode(record);\n  return row;\n}\n"
        "function save(record) {\n  writeRecord(record);\n  return true;\n}\n",
    )
    assert found == [(KIND, 9, "save", [])]
    assert "writeRecord" in result.semantic_findings[0].evidence


@pytest.mark.parametrize(
    "callee_body",
    [
        "  let state = undefined;\n  state = !record;\n  return state;\n",
        "  if (record === null) {\n    return null;\n  } else {\n    return record;\n  }\n",
        "  const kind = record ? 'a' : `b`;\n  return typeof kind;\n",
        "  const r = { id: record, tags: [1, 'x'], record };\n  return r ?? null;\n",
    ],
)
def test_local_computation_has_no_effect(tmp_path, r4, callee_body):
    _, found = _run(
        tmp_path,
        "function writeRecord(record) {\n" + callee_body + "}\n"
        "function save(record) {\n  writeRecord(record);\n  return true;\n}\n",
    )
    assert [f[0] for f in found] == [KIND]


def test_ts_types_are_not_runtime_code(tmp_path, r4):
    _, found = _run(
        tmp_path,
        "function writeRecord(record: Row): null {\n  const n: number = 1;\n  return null;\n}\n"
        "function save(record: Row): boolean {\n  writeRecord(record);\n  return true;\n}\n",
        name="src/a.ts",
    )
    assert found == [(KIND, 6, "save", [])]


def test_a_commonjs_candidate_states_its_assumption(tmp_path, r4):
    result, found = _run(
        tmp_path, _save("  writeRecord(record);\n"), head="const db = require('./db');\n"
    )
    assert [f[0] for f in found] == [KIND]
    assert "assumes a CommonJS module scope" in result.semantic_findings[0].evidence


# --- protected: an observed effect, no work call, or no success report -----------------------


@pytest.mark.parametrize(
    "body",
    [
        # a store to a property or an outer binding, here or in a callee
        "function save(record) {\n  record.saved = true;\n  writeRecord(record);\n  return true;\n}\n"
        + WRITE,
        "let last = null;\nfunction keep(record) {\n  last = record;\n  return null;\n}\n"
        "function save(record) {\n  keep(record);\n  return true;\n}\n",
        "let count = 0;\nfunction bump() {\n  count += 1;\n  return null;\n}\n"
        "function save(record) {\n  bump();\n  return true;\n}\n",
        "function save(record) {\n  rows[0] = record;\n  writeRecord(record);\n  return true;\n}\n"
        + WRITE,
        # an unresolved name assigned: an implicit global
        "function mark() {\n  total = 1;\n  return null;\n}\n"
        "function save(record) {\n  mark();\n  return true;\n}\n",
        # the result is not a success report on every path
        _save("  writeRecord(record);\n", "record"),
        _save("  writeRecord(record);\n", "false"),
        _save("  writeRecord(record);\n", "{ ok: true, data: record }"),
        WRITE + "function save(record) {\n  writeRecord(record);\n}\n",
    ],
)
def test_an_observed_effect_or_no_success_report_is_not_judged(tmp_path, r4, body):
    result, found = _run(tmp_path, body)
    assert found == [] and _reasons(result) == {}


@pytest.mark.parametrize(
    "body",
    [
        "function supports(feature) {\n  return true;\n}\n",  # a predicate: no work call
        "async function save(record) {\n  writeRecord(record);\n  return true;\n}\n" + WRITE,
        "function* save(record) {\n  writeRecord(record);\n  return true;\n}\n" + WRITE,
        "const save = (record) => {\n  writeRecord(record);\n  return true;\n};\n" + WRITE,
    ],
)
def test_no_call_async_generator_and_expressions_are_not_targets(tmp_path, r4, body):
    result, found = _run(tmp_path, body)
    assert found == []
    assert _targets(result) == 0  # writeRecord makes no call


# --- undecided: the effect is not shown either way -------------------------------------------


@pytest.mark.parametrize(
    "work, reason",
    [
        ("  records.push(record);\n", "open_call"),
        ("  externalService.write(record);\n", "open_call"),
        ("  write(record);\n", "open_call"),  # not defined in the file
        ("  console.log('saved');\n  writeRecord(record);\n", "open_call"),  # a log line
        ("  const r = new Row(record);\n  writeRecord(r);\n", "open_call"),
        ("  writeRecord(record.id);\n", "property_access"),  # a getter may run
        ("  writeRecord(window);\n", "global_read"),
        ("  writeRecord(() => record);\n", "nested_function"),
        ("  for (const r of record) writeRecord(r);\n", "unsupported_syntax"),
        ("  if (record == 1) writeRecord(record);\n", "unsupported_syntax"),  # may coerce
        ("  writeRecord(`${record}`);\n", "unsupported_syntax"),  # toString may run
        ("  writeRecord(...record);\n", "unsupported_syntax"),
        ("  writeRecord(arguments);\n", "effect_contract_open"),
        ("  const { id } = record;\n  writeRecord(id);\n", "unsupported_syntax"),  # getter
        ("  writeRecord({ [record]: 1 });\n", "unsupported_syntax"),  # computed key
    ],
)
def test_an_effect_not_shown_is_undecided(tmp_path, r4, work, reason):
    result, found = _run(tmp_path, _save(work))
    assert found == []
    assert _reasons(result) == {f"effect_contract:{reason}": 1}


@pytest.mark.parametrize(
    "callee, reason",
    [
        (
            "function writeRecord(record) {\n  db.insert(record);\n  return null;\n}\n",
            "unknown_callee",
        ),
        ("function writeRecord(record) {\n  return record.id;\n}\n", "unknown_callee"),
        (  # a default value is code that runs at the call
            "function writeRecord(record, at = clock()) {\n  return null;\n}\n",
            "unknown_callee",
        ),
        ("async function writeRecord(record) {\n  return null;\n}\n", "open_call"),
        (
            "function writeRecord(record) {\n  return null;\n}\nwriteRecord = other;\n",
            "call_target_rebound",
        ),
        ("function writeRecord(record) {\n  return null;\n}\neval(code);\n", "call_target_eval"),
    ],
)
def test_a_callee_effect_not_shown_is_undecided(tmp_path, r4, callee, reason):
    result, found = _run(
        tmp_path, callee + "function save(record) {\n  writeRecord(record);\n  return true;\n}\n"
    )
    assert found == []
    # a callee that calls is a target too, but it reports no success: no reason of its own
    assert _reasons(result) == {f"effect_contract:{reason}": 1}


@pytest.mark.parametrize(
    "callee_body",
    [  # a compound assignment or update may run valueOf / Symbol.toPrimitive of its value
        "  record += 1;\n  return null;\n",
        "  record *= 2;\n  return null;\n",
        "  record++;\n  return null;\n",
        "  let n = record;\n  --n;\n  return null;\n",
        "  record ||= 1;\n  return null;\n",
    ],
)
def test_r4_001_a_local_compound_assignment_or_update_is_undecided(tmp_path, r4, callee_body):
    result, found = _run(
        tmp_path,
        "function writeRecord(record) {\n" + callee_body + "}\n"
        "function save(record) {\n  writeRecord(record);\n  return true;\n}\n",
    )
    assert found == []
    assert _reasons(result) == {"effect_contract:unknown_callee": 1}


def test_r4_001_an_update_in_the_target_is_undecided(tmp_path, r4):
    result, found = _run(tmp_path, _save("  let n = 0;\n  n++;\n  writeRecord(record);\n"))
    assert found == []
    assert _reasons(result) == {"effect_contract:unsupported_syntax": 1}


def test_r4_001_a_compound_store_outside_the_function_is_still_observed(tmp_path, r4):
    result, found = _run(tmp_path, _save("  record.count++;\n  writeRecord(record);\n"))
    assert found == [] and _reasons(result) == {}


@pytest.mark.parametrize(
    "body",
    [
        # the work call never returns: no success is reached through it
        "function work() {\n  work();\n}\n" "function save() {\n  work();\n  return true;\n}\n",
        "function a() {\n  b();\n  return null;\n}\nfunction b() {\n  a();\n  return null;\n}\n"
        "function save() {\n  a();\n  return true;\n}\n",
        WRITE + "function save(record) {\n  if (record === null) {\n    return { ok: true };\n  }\n"
        "  save(null);\n  writeRecord(record);\n  return { ok: true };\n}\n",
    ],
)
def test_r4_002_a_recursive_call_relation_is_undecided(tmp_path, r4, body):
    result, found = _run(tmp_path, body)
    assert found == []
    assert _reasons(result) == {"effect_contract:recursive_call": 1}


@pytest.mark.parametrize(
    "work",
    [
        "  if (false) {\n    writeRecord(record);\n  }\n",  # demonstrably unreachable
        "  false && writeRecord(record);\n",
        "  const r = record ? writeRecord(record) : null;\n",
        "  if (record === null) {\n    return { ok: true };\n  }\n  writeRecord(record);\n",
        "  if (record === null) {\n    writeRecord(record);\n  } else {\n    writeRecord(record);\n  }\n",
    ],
)
def test_r4_002_a_work_call_not_on_every_path_to_success_is_undecided(tmp_path, r4, work):
    result, found = _run(tmp_path, _save(work))
    assert found == []
    assert _reasons(result) == {"effect_contract:conditional_work_call": 1}


@pytest.mark.parametrize(
    "work",
    [
        "  const row = writeRecord(record);\n",
        "  writeRecord(record ? record : null);\n",  # a conditional argument, the call runs
        "  writeRecord(record) && record;\n",  # the left operand always runs
        "  if (writeRecord(record) === null) {\n    record;\n  }\n",  # so does the condition
        "  if (record === null) {\n    writeRecord(record);\n  }\n  writeRecord(record);\n",
    ],
)
def test_r4_002_a_work_call_on_every_path_to_success_is_judged(tmp_path, r4, work):
    _, found = _run(tmp_path, _save(work))
    assert found == [(KIND, 5, "save", [])]


def test_r4_002_the_wording_is_bound_to_the_static_reading(tmp_path, r4):
    result, _ = _run(tmp_path, _save("  writeRecord(record);\n"))
    assert "read from the source, not from a run" in result.semantic_findings[0].evidence


def test_a_script_callee_is_undecided(tmp_path, r4):
    result, found = _run(tmp_path, _save("  writeRecord(record);\n"), head="")
    assert found == []
    assert _reasons(result) == {"effect_contract:call_target_module_unknown": 1}


# --- contract ----------------------------------------------------------------------------------


def test_r4_targets_function_declarations_that_call(tmp_path, r4):
    result, _ = _run(
        tmp_path,
        "function a() {\n  b();\n}\nfunction b() {}\nconst c = () => b();\n"
        "async function d() {\n  b();\n}\nfunction e(x) {\n  return x;\n}\n",
    )
    assert _targets(result) == 1


def test_r4_changes_no_scored_issue(tmp_path, monkeypatch):
    from slop_detector.languages.js_rule_effect import effect_contract

    body = _save("  writeRecord(record);\n")
    monkeypatch.setattr(js_semantic, "RULES", [])
    without, _ = _run(tmp_path, body)
    monkeypatch.setattr(js_semantic, "RULES", [effect_contract])
    with_rule, found = _run(tmp_path, body)
    assert found
    assert [i.to_dict() for i in with_rule.issues] == [i.to_dict() for i in without.issues]
    assert (with_rule.slop_score, with_rule.status) == (without.slop_score, without.status)


def test_r4_is_registered_by_default():
    from slop_detector.languages.js_rule_effect import effect_contract

    assert effect_contract in js_semantic.RULES


def test_r4_kind_is_in_the_hollow_work_order_family():
    import json
    from pathlib import Path

    import slop_detector

    rules = json.loads(
        (Path(slop_detector.__file__).parent / "config" / "work_order_rules.json").read_text(
            encoding="utf-8"
        )
    )
    assert KIND in rules["families"]["hollow"]["rules"]
