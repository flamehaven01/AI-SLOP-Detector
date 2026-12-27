"""3.24.2: `prove` checks the function of a Go finding that is gone.

Until 3.24.1 every Go finding that was gone was held as `symbol_unverifiable`, so a real
Go fix was never a fix candidate. A snapshot now keeps the names of the functions that
hold a finding, read from the syntax tree ([go] extra). A method is named by its receiver
type and its name (`Store.Close`), without the pointer and the type parameters; a function
literal belongs to the declared function around it. A deleted, renamed or moved function
is `symbol_removed`, one of several with the same name (`init`, `_`) `symbol_ambiguous`,
and a file the syntax tree does not read stays `symbol_unverifiable`.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.languages import go_ast

pytestmark = pytest.mark.skipif(
    not go_ast.AVAILABLE, reason="tree-sitter-go ([go] extra) is not installed"
)

RULE = "go_ignored_error"
REL = "cmd/store.go"
HEAD = "package main\n\n"
OTHER = "\nfunc Other(x int) int {\n\treturn x\n}\n"
BAD = "\t_ = write()\n"
GOOD = "\tif err := write(); err != nil {\n\t\treturn err\n\t}\n"

FIXED = ("FIXED_CANDIDATE", "finding_gone")
REMOVED = ("HOLD", "symbol_removed")
AMBIGUOUS = ("HOLD", "symbol_ambiguous")
UNVERIFIABLE = ("HOLD", "symbol_unverifiable")


def _func(signature, body=BAD):
    return f"\nfunc {signature} error {{\n{body}\treturn nil\n}}\n"


@pytest.fixture
def prove(tmp_path, monkeypatch):
    from slop_detector.service import prove as service

    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    (root / "cmd").mkdir(parents=True)

    def run(before, after, rule=RULE, edit=None, extra=None, between=None):
        (root / REL).write_text(before, encoding="utf-8")
        for rel, text in (extra or {}).items():
            (root / rel).write_text(text, encoding="utf-8")
        snapshot = service.take_snapshot(root)
        if edit is not None:
            edit(snapshot)
            body = {k: v for k, v in snapshot.items() if k != "self_digest"}
            snapshot["self_digest"] = service._digest(body)
        path = tmp_path / "before.json"
        path.write_text(json.dumps(snapshot), encoding="utf-8")
        (root / REL).write_text(after, encoding="utf-8")
        if between is not None:
            between()
        receipt = service.prove(root, path)
        (item,) = [i for i in receipt["items"] if i["rule"] == rule and i["file"] == REL]
        run.receipt, run.snapshot = receipt, snapshot
        return item["state"], item["reason"]

    return run


# --- a real fix is a fix candidate ------------------------------------------------------


@pytest.mark.parametrize(
    "signature",
    [
        "Save()",
        "Save[T any](x T)",
        "(s *Store) Save()",
        "(s Store) Save()",
        "(Store) Save()",
        "(s *(Store)) Save()",
        "(l *List[T]) Save()",
        "(p Pair[K, V]) Save()",
    ],
)
def test_a_real_fix_is_a_fix_candidate(prove, signature):
    before = HEAD + _func(signature) + OTHER
    assert prove(before, HEAD + _func(signature, GOOD) + OTHER) == FIXED
    assert prove.receipt["acceptance"] == "REVIEWABLE"


def test_a_fix_in_a_function_literal_belongs_to_the_function_around_it(prove):
    body = "\tgo func() {\n\t\tpanic(1)\n\t}()\n"
    fixed = "\tgo func() {\n\t\tlog(1)\n\t}()\n"
    before = HEAD + _func("Run()", body)
    assert prove(before, HEAD + _func("Run()", fixed), "go_panic") == FIXED


@pytest.mark.parametrize(
    "before, after",
    [
        ("(s *Store) Save()", "(s Store) Save()"),  # pointer to value receiver
        ("(s *Store) Save()", "(store *Store) Save()"),  # another receiver name
        ("(l *List[T]) Save()", "(l *List[E]) Save()"),  # another type parameter name
        ("(s *Store) Save()", "(s *(Store)) Save()"),  # parentheses around the type
    ],
)
def test_the_name_is_the_receiver_type_and_the_method(prove, before, after):
    assert prove(HEAD + _func(before), HEAD + _func(after, GOOD)) == FIXED


# --- fake fixes: the function went, not the problem ---------------------------------------


@pytest.mark.parametrize(
    "after",
    [
        "",  # deleted
        _func("(s *Store) Store()", GOOD),  # renamed
        _func("(s *Other) Save()", GOOD),  # another receiver type
        _func("Save()", GOOD),  # a function, no longer a method: no bare-name match
    ],
)
def test_a_finding_whose_method_is_gone_is_held(prove, after):
    assert prove(HEAD + _func("(s *Store) Save()") + OTHER, HEAD + after + OTHER) == REMOVED


def test_a_method_moved_to_another_file_is_held(prove, tmp_path):
    moved = tmp_path / "proj" / "cmd" / "other.go"
    state = prove(
        HEAD + _func("(s *Store) Save()") + OTHER,
        HEAD + OTHER,
        extra={"cmd/other.go": HEAD},
        between=lambda: moved.write_text(HEAD + _func("(s *Store) Save()", GOOD), encoding="utf-8"),
    )
    assert state == REMOVED


def test_deleting_the_method_is_not_saved_by_one_of_the_same_name(prove):
    other = _func("(c *Cache) Save()", GOOD)
    assert prove(HEAD + _func("(s *Store) Save()") + other, HEAD + other) == REMOVED


@pytest.mark.parametrize("name", ["init", "_"])
def test_one_of_several_with_the_same_name_is_ambiguous(prove, name):
    clean = f"\nfunc {name}() {{\n\tsetup()\n}}\n"
    bad = f"\nfunc {name}() {{\n{BAD}}}\n"
    assert prove(HEAD + bad + clean, HEAD + clean) == AMBIGUOUS


def test_a_second_definition_after_the_change_is_ambiguous(prove):
    bad, clean = f"\nfunc init() {{\n{BAD}}}\n", "\nfunc init() {\n\tsetup()\n}\n"
    assert prove(HEAD + bad, HEAD + clean + clean) == AMBIGUOUS


# --- what cannot be checked stays held ------------------------------------------------------


def test_a_function_literal_outside_any_function_is_not_an_identity(prove):
    before = HEAD + "var run = func() {\n\tpanic(1)\n}\n" + OTHER
    assert prove(before, HEAD + "var run = func() {}\n" + OTHER, "go_panic") == UNVERIFIABLE


def test_a_file_that_no_longer_parses_is_held(prove):
    after = HEAD + _func("Save()", GOOD) + "\nfunc Broken( {\n"
    assert prove(HEAD + _func("Save()"), after) == UNVERIFIABLE


def test_a_file_that_did_not_parse_in_the_snapshot_is_held(prove):
    broken = "\nfunc Broken( {\n"
    before, after = HEAD + _func("Save()"), HEAD + _func("Save()", GOOD)
    assert prove(before + broken, after) == UNVERIFIABLE


def test_a_snapshot_without_go_names_is_held(prove):
    def strip(snapshot):
        for field in ("symbols", "idle", "silent", "held_by"):  # what no parser leaves out
            snapshot["inventory"][REL].pop(field, None)

    assert prove(HEAD + _func("Save()"), HEAD + _func("Save()", GOOD), edit=strip) == UNVERIFIABLE


def test_without_the_parser_names_are_not_read(prove, monkeypatch):
    # the re-scan falls back to text matching: the name cannot be found again
    state = prove(
        HEAD + _func("Save()"),
        HEAD + _func("Save()", GOOD),
        between=lambda: (
            monkeypatch.setattr(go_ast, "AVAILABLE", False),
            monkeypatch.setattr("slop_detector.languages.go_analyzer._TS_AVAILABLE", False),
        ),
    )
    assert state == UNVERIFIABLE


def test_the_snapshot_keeps_only_the_names_that_hold_a_finding(prove):
    prove(HEAD + _func("(s *Store) Save()") + OTHER, HEAD + OTHER)
    symbols = prove.snapshot["inventory"][REL]["symbols"]
    assert symbols == {"Store.Save": [[4, 7, "method_declaration"]]}


def test_names_are_read_only_from_the_measured_bytes(tmp_path):
    import hashlib

    from slop_detector.languages.go_symbols import symbol_spans

    path = tmp_path / "store.go"
    path.write_bytes((HEAD + OTHER).encode("utf-8"))
    measured = hashlib.sha256(path.read_bytes()).hexdigest()
    assert symbol_spans(path, measured) == {"Other": [[4, 6, "function_declaration"]]}
    path.write_bytes((HEAD + OTHER + OTHER).encode("utf-8"))
    assert symbol_spans(path, measured) is None
    assert symbol_spans(tmp_path / "missing.go", measured) is None
