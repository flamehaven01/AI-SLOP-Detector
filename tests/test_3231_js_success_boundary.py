"""3.23.1: the JS/TS `failure_reported_as_success` rule gets the Python 3.23 boundary.

A `return true` from a catch is a success claim when every other return of the
function is a success value: the literal `true` or a success object
(`{ status: "ok" }`, `{ ok: true, id }`). Before 3.23.1 only the literal `true`
counted, so a success object on the other path left the catch undecided, and
`prove` named "answer `true` in the catch" a fix. Any other value on another path
(a computed boolean, `false`, a failure or unclear object) keeps it undecided.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.languages import js_analyzer, js_semantic
from slop_detector.languages.js_analyzer import JSAnalyzer

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

KIND = "failure_reported_as_success"
ANSWER = {"failure_handling:true_may_be_an_answer": 1}


@pytest.fixture
def r1(monkeypatch):
    from slop_detector.languages.js_rule_failure import failure_handling

    monkeypatch.setattr(js_semantic, "RULES", [failure_handling])


def _save(*others: str) -> str:
    """`save()`: each of `others` is returned on its own try path, catch returns true."""
    body = "".join(f"    if (step === {i}) return {value};\n" for i, value in enumerate(others))
    return (
        "async function save(step) {\n  try {\n    await persist();\n"
        f"{body}  }} catch (e) {{\n    return true;\n  }}\n}}\n"
    )


def _run(tmp_path, source):
    path = tmp_path / "src" / "a.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    result = JSAnalyzer(hollow_enabled=True).analyze(str(path))
    found = [(f.kind, f.function) for f in result.semantic_findings]
    return found, result.semantic_coverage.get("unknown_reasons", {})


# --- a success object on the other path: the catch's true is a success claim ------------


@pytest.mark.parametrize(
    "others",
    [
        ['{ status: "ok" }'],
        ["{ ok: true, id: record.id }"],  # success status beside data, as in Python
        ["true", "{ success: true }"],
        ['{ status: "success" }', '{ state: "ok" }'],
    ],
    ids=["status_ok", "ok_with_data", "true_and_object", "two_objects"],
)
def test_true_is_a_success_claim_when_the_other_paths_return_success_objects(tmp_path, r1, others):
    found, unknown = _run(tmp_path, _save(*others))
    assert found == [(KIND, "save")]
    assert unknown == {}


# --- controls: any other value keeps the catch undecided --------------------------------


@pytest.mark.parametrize(
    "others",
    [
        ["!locked"],  # a predicate's computed answer
        ["false"],
        ["{ ok: false }"],  # a failure object
        ['{ ...base, status: "ok" }'],  # a spread may carry a failure
        ['{ ok: true, status: "error" }'],  # success and failure together
        ['{ status: "ok" }', "rows.length > 0"],  # one computed path is enough
        ["{ id: record.id }"],  # data without a status
        ["result"],
    ],
    ids=[
        "predicate",
        "false",
        "failure_object",
        "spread",
        "conflict",
        "object_and_computed",
        "data_only",
        "variable",
    ],
)
def test_true_stays_undecided_when_another_path_answers_something_else(tmp_path, r1, others):
    found, unknown = _run(tmp_path, _save(*others))
    assert found == []
    assert unknown == ANSWER


def test_a_bare_return_on_another_path_gives_no_value_and_is_not_counted(tmp_path, r1):
    source = _save('{ status: "ok" }').replace(
        "    await persist();\n", "    await persist();\n    if (!step) return;\n"
    )
    found, _ = _run(tmp_path, source)
    assert found == [(KIND, "save")]


@pytest.mark.parametrize(
    "nested",
    [
        "    rows.map((r) => {\n      return r.id;\n    });\n",
        "    function pick(r) {\n      return r.id;\n    }\n",
        "    const pick = function (r) {\n      return false;\n    };\n",
    ],
    ids=["arrow_block", "declaration", "function_expression"],
)
def test_a_return_inside_a_nested_function_is_not_a_return_of_save(tmp_path, r1, nested):
    # each nested function returns a value that would make save's true an answer
    source = _save("true").replace("    await persist();\n", "    await persist();\n" + nested)
    found, unknown = _run(tmp_path, source)
    assert found == [(KIND, "save")]
    assert unknown == {}


# --- prove: answering true in the catch is not a fix --------------------------------------

BEFORE = (
    "export async function save(record) {\n"
    '  try {\n    await persist(record);\n    return { status: "ok" };\n'
    '  } catch (e) {\n    console.warn("save failed");\n    return { status: "ok" };\n  }\n}\n'
)
CATCH = '    return { status: "ok" };\n  }\n}\n'


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    (root / "web").mkdir(parents=True)
    (root / "web" / "store.js").write_text(BEFORE, encoding="utf-8")
    (root / ".slopconfig.yaml").write_text(
        "advanced:\n  js_hollow_enabled: true\n", encoding="utf-8"
    )
    return root


def _prove_after(root, tmp_path, new_catch: str) -> dict:
    from slop_detector.service.prove import prove, take_snapshot

    before = tmp_path / "before.json"
    snapshot = take_snapshot(root)
    assert [i["rule"] for i in snapshot["items"]].count(KIND) == 1
    before.write_text(json.dumps(snapshot), encoding="utf-8")
    path = root / "web" / "store.js"
    text = path.read_text(encoding="utf-8")
    assert text.count(CATCH) == 1
    path.write_text(text.replace(CATCH, new_catch), encoding="utf-8")
    return prove(root, before)


def _state(receipt: dict) -> tuple:
    return next((i["state"], i["reason"]) for i in receipt["items"] if i["rule"] == KIND)


def test_answering_true_in_the_catch_is_reported_as_a_new_candidate(proj, tmp_path):
    # the finding id carries the returned value, so the old id is gone; before 3.23.1
    # nothing replaced it, now the same function is reported again (a regression)
    receipt = _prove_after(proj, tmp_path, "    return true;\n  }\n}\n")
    assert _state(receipt) == ("HOLD", "symbol_unverifiable")
    assert [(n["rule"], n["file"]) for n in receipt["new_items"]] == [(KIND, "web/store.js")]
    assert "regression" in receipt["reasons"] and receipt["acceptance"] == "HOLD"


def test_rethrowing_in_the_catch_removes_the_candidate(proj, tmp_path):
    # a JS/TS finding that is gone is held: whether `save` still exists is not checked
    receipt = _prove_after(proj, tmp_path, "    throw e;\n  }\n}\n")
    assert _state(receipt) == ("HOLD", "symbol_unverifiable")


# --- a result cached by 3.23.0 does not hide the new candidate -----------------------------


def test_a_result_cached_by_the_previous_js_engine_is_not_reused(tmp_path, monkeypatch):
    from slop_detector.core import SlopDetector
    from slop_detector.languages import js_cache, js_rule_failure

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    db = tmp_path / "cache" / "analysis_cache.db"
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        f"advanced:\n  js_hollow_enabled: true\n  analysis_cache_db: '{db.as_posix()}'\n",
        encoding="utf-8",
    )
    root = tmp_path / "proj"
    (root / "web").mkdir(parents=True)
    (root / "web" / "store.js").write_text(_save('{ status: "ok" }'), encoding="utf-8")

    def kinds():
        result = SlopDetector(config_path=str(cfg)).analyze_project(str(root))
        return [f.kind for r in result.js_file_results for f in r.semantic_findings]

    with monkeypatch.context() as engine_v1:
        engine_v1.setattr(js_cache, "JS_CACHE_VERSION", "js-cache-v1")
        with monkeypatch.context() as rule_3230:
            rule_3230.setattr(js_rule_failure, "_is_success_value", lambda v: v.type == "true")
            assert KIND not in kinds()  # what 3.23.0 stored for these bytes
        assert KIND not in kinds()  # the same engine reuses the stored result
    assert KIND in kinds()
