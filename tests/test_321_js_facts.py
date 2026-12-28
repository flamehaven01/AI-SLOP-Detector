"""3.21 B1.2: shared facts of a JS/TS module (languages/js_facts), binding-aware.

The three review cases are the core: a parameter that shares a module
function's name is a different binding, a closure's use of an outer input is a use,
and a nested function's return is not the outer function's.
"""

from __future__ import annotations

import pytest

from slop_detector.languages import js_analyzer
from slop_detector.languages.js_facts import module_facts

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)


def _facts(source, ts=False):
    from tree_sitter import Parser

    lang = js_analyzer._TS_LANG if ts else js_analyzer._JS_LANG
    return module_facts(Parser(lang).parse(source.encode("utf-8")).root_node)


def _fn(facts, name):
    return next(f for f in facts.functions if f.name == name)


def _param(fn, name):
    return next(p for p in fn.params if p.name == name)


# --- the three review cases ---------------------------------------------------


def test_a_parameter_named_like_a_module_function_is_a_different_binding():
    facts = _facts(
        "async function save(data) { return database.write(data); }\n"
        "function run(save) { save(); return true; }\n"
    )
    run = _fn(facts, "run")
    (call,) = [c for c in run.calls if c.name == "save"]
    assert call.binding is _param(run, "save")
    assert call.binding is not _fn(facts, "save").binding
    assert call.binding.kind == "param"


def test_a_closure_use_of_an_input_is_a_use():
    facts = _facts("function createHandler(input) { return () => process(input); }\n")
    assert _param(_fn(facts, "createHandler"), "input").reads == 1


def test_a_nested_function_return_is_its_own():
    facts = _facts(
        "function execute() {\n"
        "  function fallback() { return true; }\n"
        "  throw new Error('failed');\n"
        "}\n"
    )
    execute, fallback = _fn(facts, "execute"), _fn(facts, "fallback")
    assert [e.kind for e in execute.exits] == ["throw"]
    assert [(e.kind, e.has_value) for e in fallback.exits] == [("return", True)]


# --- bindings ------------------------------------------------------------------


def test_shadowing_in_a_block_resolves_to_the_inner_binding():
    facts = _facts("function f(x) { { let x = 2; use(x); } return 1; }\n")
    assert _param(_fn(facts, "f"), "x").reads == 0


def test_destructuring_and_rest_parameters_bind_each_name():
    facts = _facts("function f({a, b: c}, [d], ...rest) { return a + d; }\n")
    f = _fn(facts, "f")
    assert [p.name for p in f.params] == ["a", "c", "d", "rest"]
    assert {p.name: p.reads for p in f.params} == {"a": 1, "c": 0, "d": 1, "rest": 0}


def test_ts_parameters_and_type_positions_are_not_value_reads():
    facts = _facts(
        "function f(x: Foo, y?: number, ...z: string[]): typeof x { return y as any; }\n", ts=True
    )
    f = _fn(facts, "f")
    assert [p.name for p in f.params] == ["x", "y", "z"]
    x = _param(f, "x")
    assert (x.reads, x.type_reads) == (0, 1)
    assert _param(f, "y").reads == 1


def test_assignment_is_a_write_not_a_read_and_compound_is_both():
    facts = _facts("function f(a, b) { a = 1; b += 1; return 0; }\n")
    f = _fn(facts, "f")
    assert (_param(f, "a").reads, _param(f, "a").writes) == (0, 1)
    assert (_param(f, "b").reads, _param(f, "b").writes) == (1, 1)


def test_hoisted_function_and_var_resolve_before_their_line():
    facts = _facts("function main() { helper(); return v; var v = 1; }\nfunction helper() {}\n")
    main = _fn(facts, "main")
    (call,) = main.calls
    assert call.binding is _fn(facts, "helper").binding


# --- calls ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, context",
    [
        ("persist(d);", "statement"),
        ("await persist(d);", "awaited"),
        ("return persist(d);", "returned"),
        ("const p = persist(d);", "assigned"),
        ("void persist(d);", "voided"),
        ("persist(d).catch(log);", "chained:catch"),
        ("persist(d).finally(log);", "chained:finally"),
    ],
)
def test_where_a_call_value_goes(line, context):
    facts = _facts(
        f"async function persist(d) {{}}\nasync function save(d) {{ {line} return true; }}\n"
    )
    (call,) = [c for c in _fn(facts, "save").calls if c.name == "persist"]
    assert call.context == context
    assert call.binding is _fn(facts, "persist").binding


def test_a_member_or_unknown_callee_stays_unresolved():
    facts = _facts("function f() { db.write(1); fetchIt(); return 1; }\n")
    calls = {(c.name, c.binding) for c in _fn(facts, "f").calls}
    assert calls == {("", None), ("fetchIt", None)}


# --- exits and openness ------------------------------------------------------------


def test_exit_regions_inside_try_catch_finally():
    facts = _facts(
        "function f() { try { work(); } catch (e) { return true; } finally { return 1; } }\n"
    )
    assert [(e.kind, e.region) for e in _fn(facts, "f").exits] == [
        ("return", "catch"),
        ("return", "finally"),
    ]


def test_arguments_opens_the_nearest_non_arrow_function():
    facts = _facts("function f(a) { const g = () => arguments[0]; return g(); }\n")
    assert "arguments" in _fn(facts, "f").open_reasons
    assert "arguments" not in _fn(facts, "g").open_reasons


def test_a_local_binding_named_arguments_is_not_the_arguments_object():
    facts = _facts("function f(arguments) { return arguments; }\n")
    assert "arguments" not in _fn(facts, "f").open_reasons


def test_direct_eval_opens_the_function_and_its_parents():
    facts = _facts("function outer(x) { function inner() { eval('x'); } return inner; }\n")
    assert facts.direct_eval
    assert {"direct_eval"} <= _fn(facts, "outer").open_reasons
    assert {"direct_eval"} <= _fn(facts, "inner").open_reasons


def test_a_generator_is_open():
    facts = _facts("function* gen(a) { yield 1; }\n")
    assert "generator" in _fn(facts, "gen").open_reasons


def test_exported_names_and_async_flags():
    facts = _facts(
        "export async function a(x) { return x; }\n"
        "export const b = (y) => y;\n"
        "function c() {}\nexport { c };\n"
    )
    assert facts.exported == {"a", "b", "c"}
    assert _fn(facts, "a").is_async and not _fn(facts, "c").is_async
    assert _fn(facts, "b").is_arrow


# --- B12-003: a function in a default parameter has its own exits ---------------


def test_b12_003_a_function_in_a_default_parameter_is_its_own_function():
    facts = _facts(
        "function outer(callback = () => {\n"
        "  try { throw new Error('failed'); } finally { return true; }\n"
        "}) {\n"
        "  return callback;\n"
        "}\n"
    )
    outer = _fn(facts, "outer")
    assert [(e.kind, e.region) for e in outer.exits] == [("return", "")]
    inner = next(f for f in facts.functions if f.parent is outer)
    assert [(e.kind, e.region) for e in inner.exits] == [("throw", "try"), ("return", "finally")]


# --- B12-001: a function declared in a block binds in that block ----------------------


def test_b12_001_a_block_function_declaration_binds_in_its_block():
    facts = _facts(
        "async function helper() { await io(); }\n"
        "function outer(x) {\n"
        "  if (x) {\n"
        "    function helper() { return 1; }\n"
        "    helper();\n"
        "  }\n"
        "  helper();\n"
        "}\n"
    )
    outer = _fn(facts, "outer")
    inner_call, outer_call = [c for c in outer.calls if c.name == "helper"]
    module_helper = facts.functions[0].binding
    assert inner_call.binding is not module_helper and inner_call.binding.kind == "function"
    # outside the block the module function is named, not the block's (strict / module
    # code; sloppy-mode Annex B hoisting is not modelled)
    assert outer_call.binding is module_helper


def test_b12_001_a_top_level_function_declaration_still_hoists():
    facts = _facts("function main() { helper(); function helper() {} }\n")
    main = _fn(facts, "main")
    (call,) = main.calls
    assert call.binding is _fn(facts, "helper").binding


# --- B12-004: assignment targets are writes, not reads ---------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "[input] = [123];",
        "({ input } = other);",
        "({ key: input } = other);",
        "[first, ...input] = other;",
        "for (input of other) {}",
    ],
)
def test_b12_004_a_destructuring_or_loop_target_is_a_write(statement):
    facts = _facts(f"function update(input, other) {{\n  {statement}\n  return true;\n}}\n")
    input_ = _param(_fn(facts, "update"), "input")
    assert (input_.reads, input_.writes) == (0, 1)


def test_b12_004_a_default_value_in_a_target_pattern_is_read():
    facts = _facts("function f(a, b, o) {\n  ({ k: a = b } = o);\n}\n")
    f = _fn(facts, "f")
    assert (_param(f, "a").reads, _param(f, "a").writes) == (0, 1)
    assert (_param(f, "b").reads, _param(f, "b").writes) == (1, 0)


def test_b12_004_a_reassigned_function_binding_shows_its_write():
    facts = _facts(
        "async function persist(d) { await db.write(d); }\n"
        "function save(d) {\n  [persist] = [syncReplacement];\n  persist(d);\n  return true;\n}\n"
    )
    persist = _fn(facts, "persist").binding
    (call,) = [c for c in _fn(facts, "save").calls if c.name == "persist"]
    assert call.binding is persist and persist.writes == 1


def test_b12_004_a_loop_head_declaration_is_its_own_binding():
    facts = _facts(
        "function f(item, list) {\n  for (const item of list) { use(item); }\n  return 1;\n}\n"
    )
    item = _param(_fn(facts, "f"), "item")
    assert (item.reads, item.writes) == (0, 0)


# --- R2 stable call target: what the facts must show ---------------------------------


@pytest.mark.parametrize(
    "rebinding",
    [
        "var persist = syncReplacement;",
        "function persist() { return 1; }",
    ],
)
def test_r2_a_redeclared_function_binding_counts_its_declarations(rebinding):
    facts = _facts(f"async function persist(d) {{ await db.write(d); }}\n{rebinding}\n")
    binding = facts.functions[0].binding
    assert binding.declarations == 2 and binding.writes == 0


def test_r2_a_single_declaration_counts_one():
    facts = _facts("async function persist(d) { await db.write(d); }\n")
    assert facts.functions[0].binding.declarations == 1


def test_r2_block_function_names_are_recorded():
    facts = _facts("function f(x) {\n  if (x) { function helper() {} }\n}\nfunction g() {}\n")
    assert facts.block_functions == {"helper"}


@pytest.mark.parametrize(
    "source, expected",
    [
        ("import fs from 'fs';\nfunction f() {}\n", (True, False, False)),
        ("export function f() {}\n", (True, False, False)),
        # strong CommonJS signals: top-level literal require, module.exports / exports.x
        ("const fs = require('fs');\nfunction f() {}\n", (False, True, False)),
        ("function f() {}\nmodule.exports = { f };\n", (False, True, False)),
        ("function f() {}\nexports.f = f;\n", (False, True, False)),
        # weak or ambiguous: a bare mention, a conditional or computed require
        ("function f() {\n  console.log(module);\n}\n", (False, False, False)),
        ("if (x) {\n  const a = require('a');\n}\n", (False, False, False)),
        ("const r = require(name);\n", (False, False, False)),
        # an environment probe (UMD and the like)
        (
            "function f() {}\nif (typeof module !== 'undefined') module.exports = f;\n",
            (False, False, True),
        ),
        (
            "function f() {}\nmodule.exports = f;\nif (typeof define === 'function') define(f);\n",
            (False, True, True),
        ),
        ("function f() {}\n", (False, False, False)),
    ],
)
def test_r2_module_environment_signals_are_recorded(source, expected):
    facts = _facts(source)
    assert (facts.module_syntax, facts.commonjs_signal, facts.environment_probe) == expected


@pytest.mark.parametrize(
    "call, direct",
    [
        ("eval(code);", True),
        ("(eval)(code);", True),
        ("(/* e */ eval)(code);", True),
        ("(0, eval)(code);", False),
    ],
)
def test_r2_003_a_parenthesized_eval_is_direct(call, direct):
    facts = _facts(f"function f(code) {{\n  {call}\n}}\n")
    assert facts.direct_eval is direct
    assert ("direct_eval" in _fn(facts, "f").open_reasons) is direct


def test_r2_003_a_with_statement_opens_its_functions():
    facts = _facts("function f(o) {\n  with (o) {\n    g();\n  }\n}\nfunction h() {}\n")
    assert facts.with_scope is True
    assert "with" in _fn(facts, "f").open_reasons and not _fn(facts, "h").open_reasons


# --- B12-002: a named function expression binds its own name inside itself ---------------


def test_b12_002_the_expression_name_inside_is_not_the_outer_binding():
    facts = _facts(
        "function outer(input) {\n  const handler = function input() {\n    return input;\n  };\n"
        "  return handler;\n}\n"
    )
    assert _param(_fn(facts, "outer"), "input").reads == 0


def test_b12_002_a_self_call_is_not_the_outer_async_declaration():
    facts = _facts(
        "async function persist() { await db.write(); }\n"
        "const handler = function persist() {\n  persist();\n  return true;\n};\n"
    )
    expression = next(f for f in facts.functions if f.node.type != "function_declaration")
    (call,) = expression.calls
    assert call.binding is not facts.functions[0].binding
    assert call.binding.kind == "function_name" and call.binding.reads == 1


def test_b12_002_a_local_of_the_same_name_inside_wins():
    facts = _facts("const h = function f() {\n  const f = 1;\n  return f;\n};\n")
    (expression,) = facts.functions
    assert facts.bindings["h"].reads == 0  # nothing reads h; f resolves inside


# --- R3: parameter positions, direct-call reads, module-level calls ---------------------


def _positions(fn):
    return [(shape, [b.name for b in group]) for shape, group in fn.param_positions]


def test_r3_parameter_positions_keep_order_and_shape():
    facts = _facts("function f(a, { b, c }, [d], e = 1, ...g) {}\n")
    f = _fn(facts, "f")
    assert _positions(f) == [
        ("simple", ["a"]),
        ("destructured", ["b", "c"]),
        ("destructured", ["d"]),
        ("default", ["e"]),
        ("rest", ["g"]),
    ]
    assert [p.name for p in f.params] == ["a", "b", "c", "d", "e", "g"]  # unchanged


def test_r3_ts_parameter_positions():
    facts = _facts("function f(this: Window, a?: string, b: number = 1, ...c: T[]) {}\n", ts=True)
    assert _positions(_fn(facts, "f")) == [
        ("this", []),
        ("simple", ["a"]),
        ("default", ["b"]),
        ("rest", ["c"]),
    ]


def test_r3_an_arrow_single_parameter_is_one_position():
    facts = _facts("const f = x => x;\n")
    assert _positions(facts.functions[0]) == [("simple", ["x"])]


def test_r3_a_direct_call_read_is_counted_apart_from_other_reads():
    facts = _facts("function f() {}\nf();\nconst g = f;\nregister(f);\n")
    binding = _fn(facts, "f").binding
    assert (binding.reads, binding.call_reads) == (3, 1)


def test_r3_module_level_calls_are_recorded():
    facts = _facts("function f(x) {}\nf(1);\nfunction g() {\n  f(2);\n}\n")
    assert [(c.name, c.line) for c in facts.calls] == [("f", 2)]
    assert [(c.name, c.line) for c in _fn(facts, "g").calls] == [("f", 4)]


# --- R4: per-reference resolution -------------------------------------------------------------


def test_r4_each_resolved_reference_maps_to_its_binding():
    facts = _facts("let a = 1;\nfunction f(x) {\n  const y = x;\n  return a + y + g;\n}\n")
    resolved = sorted((b.name, b.owner.name if b.owner else None) for b in facts.resolved.values())
    # x, y and a resolve (declarations are not references); g does not
    assert resolved == [("a", None), ("x", "f"), ("y", "f")]
    assert facts.resolved and _fn(facts, "f").params[0] in facts.resolved.values()
