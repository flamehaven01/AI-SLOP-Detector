"""3.23.1: `prove` checks the function of a JS/TS finding that is gone.

Until 3.23.0 every JS/TS, Go and Rust finding that was gone was held as
`symbol_unverifiable`, so a JS/TS fix was never a fix candidate. A snapshot now
keeps, for each JS/TS file with findings, its qualified function and class names
and their lines, read by the same parser from the bytes whose SHA-256 the
inventory records. `prove` finds the function a gone finding sat in (by its line
in the snapshot) and looks for it again in the re-scanned bytes:

- found once: compared as a Python finding is (file unchanged, measurement
  changed, suppression), so a real fix can be a fix candidate;
- not found (deleted, renamed, moved into another function): `symbol_removed`;
- found more than once, before or after (two functions of the same qualified
  name, anonymous callbacks side by side): `symbol_ambiguous`;
- no parser, a parse error, other bytes, or a snapshot without names (3.23.0):
  held as before. Rust findings stay `symbol_unverifiable`; Go findings are read
  since 3.24.2 (test_3242_go_prove_symbols.py).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Tuple

import pytest

from slop_detector.languages import js_analyzer

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

R1 = "failure_reported_as_success"
CONSOLE = "js_console_log"

SAVE = (
    "export async function save(record) {\n"
    '  try {\n    await persist(record);\n    return { status: "ok" };\n'
    '  } catch (e) {\n    return { status: "ok" };\n  }\n}\n'
)
FIXED_SAVE = SAVE.replace(
    '  } catch (e) {\n    return { status: "ok" };\n', "  } catch (e) {\n    throw e;\n"
)
OTHER = "export function other(x) {\n  return x;\n}\n"


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    (root / "web").mkdir(parents=True)
    (root / ".slopconfig.yaml").write_text(
        "advanced:\n  js_hollow_enabled: true\n", encoding="utf-8"
    )
    return root


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _prove(root: Path, tmp_path: Path, files: Dict[str, str], after: Dict[str, str], strip=None):
    """Snapshot `files`, rewrite to `after` (None deletes), prove; `strip(snapshot)`
    edits the stored snapshot first (its self_digest is recomputed)."""
    from slop_detector.service.prove import _digest, prove, take_snapshot

    for rel, text in files.items():
        _write(root, rel, text)
    snapshot = take_snapshot(root)
    if strip is not None:
        strip(snapshot)
        snapshot["self_digest"] = _digest({k: v for k, v in snapshot.items() if k != "self_digest"})
    before = tmp_path / "before.json"
    before.write_text(json.dumps(snapshot), encoding="utf-8")
    for rel, text in after.items():
        if text is None:
            (root / rel).unlink()
        else:
            _write(root, rel, text)
    return snapshot, prove(root, before)


def _state(receipt: dict, rule: str, symbol: str = None) -> Tuple[str, str]:
    found = [
        (i["state"], i["reason"])
        for i in receipt["items"]
        if i["rule"] == rule and (symbol is None or i["symbol"] == symbol)
    ]
    assert len(found) == 1, receipt["items"]
    return found[0]


# --- a real fix is a fix candidate ------------------------------------------------------


def test_a_real_fix_of_a_js_candidate_is_a_fix_candidate(proj, tmp_path):
    _, receipt = _prove(
        proj, tmp_path, {"web/store.js": SAVE + OTHER}, {"web/store.js": FIXED_SAVE + OTHER}
    )
    assert _state(receipt, R1) == ("FIXED_CANDIDATE", "finding_gone")
    assert receipt["acceptance"] == "REVIEWABLE"


def test_a_real_fix_in_a_typescript_file_is_a_fix_candidate(proj, tmp_path):
    ts = SAVE.replace("save(record)", "save(record: unknown)")
    fixed = FIXED_SAVE.replace("save(record)", "save(record: unknown)")
    _, receipt = _prove(proj, tmp_path, {"web/store.ts": ts}, {"web/store.ts": fixed})
    assert _state(receipt, R1) == ("FIXED_CANDIDATE", "finding_gone")


def test_the_snapshot_keeps_the_names_of_a_js_file_with_findings_only(proj, tmp_path):
    # only the names holding a finding's line, with every definition of them (the copy of
    # save is kept: it makes save ambiguous); other holds no finding
    copy = "export function save(r) {\n  return r;\n}\n"
    files = {"web/store.js": SAVE + OTHER + copy, "web/clean.js": OTHER}
    snapshot, _ = _prove(proj, tmp_path, files, {})
    inventory = snapshot["inventory"]
    assert inventory["web/store.js"]["symbols"] == {
        "save": [[1, 8, "function_declaration"], [12, 14, "function_declaration"]],
    }
    assert "symbols" not in inventory["web/clean.js"]
    # where each rule decided is read from prove's own re-scan, never from the snapshot
    assert not any("decided" in entry for entry in inventory.values())


# --- fake fixes: the function went, not the problem --------------------------------------


@pytest.mark.parametrize(
    "after",
    [
        OTHER,  # save deleted
        FIXED_SAVE.replace("function save(", "function saveRecord(") + OTHER,  # renamed
        "export function outer() {\n"
        + FIXED_SAVE.replace("export ", "  ")
        + "}\n"
        + OTHER,  # nested
    ],
    ids=["deleted", "renamed", "moved_into_another_function"],
)
def test_a_js_finding_whose_function_is_gone_is_held(proj, tmp_path, after):
    _, receipt = _prove(proj, tmp_path, {"web/store.js": SAVE + OTHER}, {"web/store.js": after})
    assert _state(receipt, R1) == ("HOLD", "symbol_removed")
    assert receipt["acceptance"] == "HOLD"


def test_two_functions_of_the_same_name_after_the_change_are_ambiguous(proj, tmp_path):
    twice = FIXED_SAVE + FIXED_SAVE.replace("export ", "")
    _, receipt = _prove(proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": twice})
    assert _state(receipt, R1) == ("HOLD", "symbol_ambiguous")


METHODS = (
    "export class Orders {\n  async save(r) {\n    try {\n      await persist(r);\n"
    '      return { status: "ok" };\n    } catch (e) {\n      return { status: "ok" };\n'
    "    }\n  }\n}\n"
    "export class Users {\n  async save(r) {\n    await persist(r);\n  }\n}\n"
)


def test_a_method_is_told_apart_from_a_method_of_the_same_name(proj, tmp_path):
    # Orders.save is fixed; Users.save is unrelated
    fixed = METHODS.replace(
        '    } catch (e) {\n      return { status: "ok" };\n', "    } catch (e) {\n      throw e;\n"
    )
    _, receipt = _prove(proj, tmp_path, {"web/m.js": METHODS}, {"web/m.js": fixed})
    assert _state(receipt, R1) == ("FIXED_CANDIDATE", "finding_gone")


def test_deleting_the_method_is_not_saved_by_a_method_of_the_same_name(proj, tmp_path):
    users_only = METHODS[METHODS.index("export class Users") :]
    _, receipt = _prove(proj, tmp_path, {"web/m.js": METHODS}, {"web/m.js": users_only})
    assert _state(receipt, R1) == ("HOLD", "symbol_removed")


# --- structural findings sit in a function too ------------------------------------------

REPORT = 'export function report(x) {\n  console.log("x", x);\n  return x;\n}\n'


def test_a_structural_finding_fixed_in_its_function_is_a_fix_candidate(proj, tmp_path):
    fixed = REPORT.replace('  console.log("x", x);\n', "")
    _, receipt = _prove(proj, tmp_path, {"web/r.js": REPORT}, {"web/r.js": fixed})
    assert _state(receipt, CONSOLE) == ("FIXED_CANDIDATE", "finding_gone")


def test_a_structural_finding_whose_function_was_deleted_is_held(proj, tmp_path):
    _, receipt = _prove(proj, tmp_path, {"web/r.js": REPORT + OTHER}, {"web/r.js": OTHER})
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_removed")


def test_anonymous_callbacks_side_by_side_are_ambiguous(proj, tmp_path):
    two = 'items.forEach(() => {\n  console.log("a");\n});\nitems.forEach(() => {\n  run();\n});\n'
    fixed = two.replace('  console.log("a");\n', "  run();\n")
    _, receipt = _prove(proj, tmp_path, {"web/a.js": two}, {"web/a.js": fixed})
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_ambiguous")


def test_a_module_level_finding_needs_no_function(proj, tmp_path):
    top = 'console.log("boot");\n' + OTHER
    _, receipt = _prove(proj, tmp_path, {"web/b.js": top}, {"web/b.js": OTHER})
    assert _state(receipt, CONSOLE) == ("FIXED_CANDIDATE", "finding_gone")


# --- what cannot be read stays held --------------------------------------------------------


def test_a_snapshot_without_names_holds_as_before(proj, tmp_path):
    def strip(snapshot):
        for entry in snapshot["inventory"].values():
            for field in ("symbols", "idle", "silent", "held_by"):  # what no parser leaves out
                entry.pop(field, None)

    _, receipt = _prove(
        proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": FIXED_SAVE}, strip=strip
    )
    assert _state(receipt, R1) == ("HOLD", "symbol_unverifiable")


def test_a_parse_error_after_the_change_is_not_a_fix(proj, tmp_path):
    _, receipt = _prove(
        proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": FIXED_SAVE + "function (\n"}
    )
    state, reason = _state(receipt, R1)
    assert state == "HOLD" and reason in ("not_measured", "symbol_unverifiable")


def test_without_a_parser_names_are_not_read(proj, tmp_path, monkeypatch):
    from slop_detector.languages import js_symbols

    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    path = proj / "web" / "store.js"
    _write(proj, "web/store.js", SAVE)
    from slop_detector.finding_identity import read_source

    assert js_symbols.symbol_spans(path, read_source(str(path))[1]) is None


def test_names_are_read_only_from_the_measured_bytes(proj):
    from slop_detector.finding_identity import read_source
    from slop_detector.languages import js_symbols

    path = proj / "web" / "store.js"
    _write(proj, "web/store.js", SAVE)
    digest = read_source(str(path))[1]
    assert js_symbols.symbol_spans(path, digest) == {"save": [[1, 8, "function_declaration"]]}
    assert js_symbols.symbol_spans(path, "0" * 64) is None


def test_a_snapshot_with_malformed_names_is_refused(proj, tmp_path):
    from slop_detector.service.prove import ProveInputError

    def strip(snapshot):
        snapshot["inventory"]["web/store.js"]["symbols"] = {"save": [[1, 8]]}

    with pytest.raises(ProveInputError):
        _prove(proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": FIXED_SAVE}, strip=strip)


# --- Rust stays as it was ------------------------------------------------------------------

RUST = "fn run() -> i32 {\n    todo!()\n}\n"


def test_a_rust_finding_that_is_gone_is_still_unverifiable(proj, tmp_path):
    fixed = RUST.replace("todo!()", "compute()")
    _, receipt = _prove(proj, tmp_path, {"src/run.rs": RUST}, {"src/run.rs": fixed})
    gone = [(i["state"], i["reason"]) for i in receipt["items"] if i["file"] == "src/run.rs"]
    assert gone and all(s == ("HOLD", "symbol_unverifiable") for s in gone)


# --- each check decides a case of its own ------------------------------------------------


def test_a_function_defined_twice_before_the_change_is_ambiguous(proj, tmp_path):
    # the copy that held the finding is deleted; the other copy remains once
    plain = "export function save(r) {\n  return r;\n}\n"
    _, receipt = _prove(proj, tmp_path, {"web/store.js": SAVE + plain}, {"web/store.js": plain})
    assert _state(receipt, R1) == ("HOLD", "symbol_ambiguous")


def test_a_finding_the_names_cannot_place_in_its_function_is_unverifiable(proj, tmp_path):
    # the finding's line is held by a nested arrow: the innermost name is save.pick
    one_line = SAVE.replace(
        '  } catch (e) {\n    return { status: "ok" };\n',
        '  } catch (e) {\n    const pick = () => 1; return { status: "ok" };\n',
    )
    fixed = one_line.replace(
        'const pick = () => 1; return { status: "ok" };', "const pick = () => 1; throw e;"
    )
    _, receipt = _prove(proj, tmp_path, {"web/store.js": one_line}, {"web/store.js": fixed})
    assert _state(receipt, R1) == ("HOLD", "symbol_unverifiable")


def test_without_a_parser_at_prove_time_a_structural_fix_is_unverifiable(
    proj, tmp_path, monkeypatch
):
    from slop_detector.service.prove import prove, take_snapshot

    _write(proj, "web/r.js", REPORT)
    before = tmp_path / "before.json"
    before.write_text(json.dumps(take_snapshot(proj)), encoding="utf-8")
    _write(proj, "web/r.js", REPORT.replace('  console.log("x", x);\n', ""))
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)  # the regex reader measures it
    receipt = prove(proj, before)
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_unverifiable")


def test_a_structural_fix_in_a_file_that_no_longer_parses_is_unverifiable(proj, tmp_path):
    fixed = REPORT.replace('  console.log("x", x);\n', "") + "function (\n"
    _, receipt = _prove(proj, tmp_path, {"web/r.js": REPORT}, {"web/r.js": fixed})
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_unverifiable")


def test_two_functions_on_one_line_cannot_place_the_finding(proj, tmp_path):
    two = 'const a = () => { console.log("a"); }; const b = () => { run(); };\n'
    fixed = two.replace('console.log("a");', "run();")
    _, receipt = _prove(proj, tmp_path, {"web/a.js": two}, {"web/a.js": fixed})
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_ambiguous")


# --- 3.23.1 proof boundaries: a finding gone because it can no longer be judged -----------
# Each case below was a FIXED_CANDIDATE before these checks (reproduced on dc721f2).

TRUE_SAVE = (
    "export async function save() {\n  try {\n    await persist();\n    return true;\n"
    "  } catch (e) {\n    return true;\n  }\n}\n"
)


def test_a_candidate_its_rule_can_no_longer_decide_is_held(proj, tmp_path):
    # the other answer becomes a variable: `true` in the catch may now be an answer,
    # so R1 abstains on `save`; the failure is still reported as success
    undecided = TRUE_SAVE.replace("    return true;\n  } catch", "    return result;\n  } catch")
    _, receipt = _prove(proj, tmp_path, {"web/s.js": TRUE_SAVE}, {"web/s.js": undecided})
    assert _state(receipt, R1) == ("HOLD", "rule_not_decided")


def test_a_candidate_whose_function_left_its_rule_is_held(proj, tmp_path):
    # no try any more: R1 no longer applies to `save`, which is not shown to be fixed
    no_try = "export async function save() {\n  await persist();\n  return true;\n}\n"
    _, receipt = _prove(proj, tmp_path, {"web/s.js": TRUE_SAVE}, {"web/s.js": no_try})
    assert _state(receipt, R1) == ("HOLD", "rule_not_decided")


R3 = "input_ignored_with_constant_result"
VALIDATE = "export {};\nfunction validate(input) {\n  return true;\n}\nconst accepted = validate(record);\n"


@pytest.mark.parametrize(
    "form",
    [
        "const validate = (input) => {\n  return true;\n};\n",
        "const validate = function (input) {\n  return true;\n};\n",
    ],
    ids=["arrow", "function_expression"],
)
def test_rewriting_a_declaration_outside_r3_is_not_a_fix(proj, tmp_path, form):
    after = VALIDATE.replace("function validate(input) {\n  return true;\n}\n", form)
    _, receipt = _prove(proj, tmp_path, {"src/a.js": VALIDATE}, {"src/a.js": after})
    state, reason = _state(receipt, R3)
    assert state == "HOLD" and reason in ("symbol_removed", "rule_not_decided")


def test_a_declaration_rewritten_as_an_arrow_is_another_function(proj, tmp_path):
    # a structural finding (no rule scope): the kind of the function is part of its identity
    arrow = "export const report = (x) => {\n  return x;\n};\n"
    _, receipt = _prove(proj, tmp_path, {"web/r.js": REPORT}, {"web/r.js": arrow})
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_removed")


BOOT = 'console.log("boot");\nexport const a = 1;\n'


def test_a_module_level_fix_in_a_file_that_no_longer_parses_is_held(proj, tmp_path):
    _, receipt = _prove(
        proj, tmp_path, {"web/b.js": BOOT}, {"web/b.js": "export const a = 1;\nfunction (\n"}
    )
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_unverifiable")


def test_a_module_level_fix_without_a_parser_is_held(proj, tmp_path, monkeypatch):
    from slop_detector.service.prove import prove, take_snapshot

    _write(proj, "web/b.js", BOOT)
    before = tmp_path / "before.json"
    before.write_text(json.dumps(take_snapshot(proj)), encoding="utf-8")
    _write(proj, "web/b.js", "export const a = 1;\n")
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    assert _state(prove(proj, before), CONSOLE) == ("HOLD", "symbol_unverifiable")


def test_names_are_not_read_from_bytes_other_than_the_scanned_ones(proj, tmp_path, monkeypatch):
    # the bytes change between the re-scan and the name check
    from slop_detector.languages import js_symbols
    from slop_detector.service.prove import prove, take_snapshot

    for rel, text in (("web/b.js", BOOT), ("web/r.js", REPORT)):
        _write(proj, rel, text)
    before = tmp_path / "before.json"
    before.write_text(json.dumps(take_snapshot(proj)), encoding="utf-8")
    _write(proj, "web/b.js", "export const a = 1;\n")
    _write(proj, "web/r.js", REPORT.replace('  console.log("x", x);\n', ""))
    read = js_symbols.read_source
    monkeypatch.setattr(js_symbols, "read_source", lambda p: (read(p)[0], "0" * 64))
    receipt = prove(proj, before)
    assert {(i["file"], i["state"], i["reason"]) for i in receipt["items"]} == {
        ("web/b.js", "HOLD", "symbol_unverifiable"),
        ("web/r.js", "HOLD", "symbol_unverifiable"),
    }


def test_a_single_anonymous_callback_is_not_an_identity(proj, tmp_path):
    one = 'items.forEach(() => {\n  console.log("a");\n});\n'
    _, receipt = _prove(
        proj, tmp_path, {"web/c.js": one}, {"web/c.js": one.replace('console.log("a")', "run()")}
    )
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_unverifiable")


API = 'export const api = {\n  save() {\n    console.log("a");\n  },\n};\n'


def test_an_object_method_is_owned_by_its_object(proj, tmp_path):
    fixed = API.replace('console.log("a")', "run()")
    _, receipt = _prove(proj, tmp_path, {"web/o.js": API}, {"web/o.js": fixed})
    assert _state(receipt, CONSOLE) == ("FIXED_CANDIDATE", "finding_gone")
    moved = fixed.replace("const api", "const other")
    _, receipt = _prove(proj, tmp_path, {"web/o.js": API}, {"web/o.js": moved})
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_removed")


def test_a_method_of_an_unnamed_object_is_not_an_identity(proj, tmp_path):
    arg = 'register({\n  save() {\n    console.log("a");\n  },\n});\n'
    _, receipt = _prove(
        proj, tmp_path, {"web/o.js": arg}, {"web/o.js": arg.replace('console.log("a")', "run()")}
    )
    assert _state(receipt, CONSOLE) == ("HOLD", "symbol_unverifiable")


# --- suppression and masking do not make a fix ----------------------------------------------


def test_a_candidate_in_a_file_marked_generated_is_held(proj, tmp_path):
    marked = "// @generated\n" + SAVE
    _, receipt = _prove(proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": marked})
    assert _state(receipt, R1)[0] == "HOLD"


def test_a_candidate_moved_into_a_test_file_is_held(proj, tmp_path):
    _, receipt = _prove(
        proj,
        tmp_path,
        {"web/store.js": SAVE, "web/keep.js": OTHER},
        {"web/store.js": None, "web/store.test.js": SAVE},
    )
    assert _state(receipt, R1)[0] == "HOLD"


def test_turning_the_review_off_is_not_a_fix(proj, tmp_path):
    _, receipt = _prove(
        proj,
        tmp_path,
        {"web/store.js": SAVE},
        {".slopconfig.yaml": "advanced:\n  js_hollow_enabled: false\n"},
    )
    assert _state(receipt, R1)[0] == "HOLD"


def test_a_comment_does_not_suppress_a_js_finding(proj, tmp_path):
    noted = REPORT.replace('  console.log("x", x);\n', '  console.log("x", x); // slop: ignore\n')
    _, receipt = _prove(proj, tmp_path, {"web/r.js": REPORT}, {"web/r.js": noted})
    assert _state(receipt, CONSOLE)[0] in ("PERSISTS", "HOLD")


def test_every_kind_a_rule_reports_is_tied_to_its_rule():
    # prove reads a gone candidate's rule from its kind (js_semantic.RULE_KINDS)
    import re

    from slop_detector.languages import js_semantic

    src = Path(js_semantic.__file__).parent
    emitted = set()
    for rule in js_semantic.RULES:
        module = src / (rule.__module__.rsplit(".", 1)[1] + ".py")
        kinds = set(
            re.findall(
                r'SemanticFinding\([^)]*?"([a-z_]+)"', module.read_text(encoding="utf-8"), re.S
            )
        )
        assert kinds and kinds == set(js_semantic.RULE_KINDS[rule.__name__]), rule.__name__
        emitted |= kinds
    assert emitted == {k for ks in js_semantic.RULE_KINDS.values() for k in ks}


def test_another_rule_deciding_the_function_does_not_stand_in_for_its_rule(proj, tmp_path):
    # after the change R3 (input contract) applies to `save` and decides it; R1 does not
    # apply any more (no try). Only R1's own decision could show its candidate gone.
    after = "export function save(record) {\n  persist(record);\n  return true;\n}\n"
    _, receipt = _prove(proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": after})
    from slop_detector.service.prove import scan_snapshot

    now = scan_snapshot(proj, names=False, decided=True)[0]  # what prove re-scans
    decided = now["inventory"]["web/store.js"]["decided"]
    assert decided[R3] == [[1, 4]] and decided[R1] == []  # the case is the one intended
    assert _state(receipt, R1) == ("HOLD", "rule_not_decided")


def test_a_snapshot_with_malformed_rule_decisions_is_refused(proj, tmp_path):
    from slop_detector.service.prove import ProveInputError

    def strip(snapshot):
        snapshot["inventory"]["web/store.js"]["decided"] = {R1: [1, 8]}

    with pytest.raises(ProveInputError):
        _prove(proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": FIXED_SAVE}, strip=strip)


def test_a_cached_result_without_rule_decisions_is_not_reused(tmp_path, monkeypatch):
    # coverage["decided"] is new in 3.23.1: a result the previous engine stored lacks it,
    # and prove would then hold every real fix as rule_not_decided
    from slop_detector.core import SlopDetector
    from slop_detector.languages import js_cache, js_semantic

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    db = tmp_path / "cache" / "analysis_cache.db"
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        f"advanced:\n  js_hollow_enabled: true\n  analysis_cache_db: '{db.as_posix()}'\n",
        encoding="utf-8",
    )
    root = tmp_path / "proj"
    _write(root, "web/store.js", SAVE)

    def coverage():
        result = SlopDetector(config_path=str(cfg)).analyze_project(str(root))
        return result.js_file_results[0].semantic_coverage

    with monkeypatch.context() as engine_v2:
        engine_v2.setattr(js_cache, "JS_CACHE_VERSION", "js-cache-v2")
        engine_v2.setattr(js_semantic, "_record_decided", lambda *a: None)
        assert coverage()["decided"] == {}  # what the previous engine stored
        assert coverage()["decided"] == {}  # reused by the same engine
    assert coverage()["decided"][R1] == [[1, 8]]


# --- the decision prove reads is the rule's own, on the same function --------------------
# Reproduced on 057fae0 (FIXED_CANDIDATE each).


def test_a_decision_on_another_function_with_the_same_lines_is_not_borrowed(proj, tmp_path):
    # after the change `save` (no try: R1 does not apply) and `other` (R1 decided) share
    # line 1; the decision on [1, 1] belongs to `other`
    one_line = (
        "export async function save() { try { await persist(); return true; } "
        "catch (e) { return true; } }\n"
    )
    after = (
        "export async function save() { await persist(); return true; } "
        "export async function other() { try { await persist(); return 1; } "
        "catch (e) { throw e; } }\n"
    )
    _, receipt = _prove(proj, tmp_path, {"web/s.js": one_line}, {"web/s.js": after})
    assert _state(receipt, R1) == ("HOLD", "symbol_ambiguous")


@pytest.mark.parametrize(
    "catch",
    ["    {\n      return true;\n    }\n", "    if (e) {\n      return true;\n    }\n"],
    ids=["nested_block", "under_if"],
)
def test_a_catch_return_r1_does_not_read_is_not_a_fix(proj, tmp_path, catch):
    # the catch still answers success; R1 reads only the catch's own top-level returns
    after = TRUE_SAVE.replace("  } catch (e) {\n    return true;\n", "  } catch (e) {\n" + catch)
    _, receipt = _prove(proj, tmp_path, {"web/s.js": TRUE_SAVE}, {"web/s.js": after})
    assert _state(receipt, R1) == ("HOLD", "rule_not_decided")


def test_a_constant_result_r3_does_not_read_is_not_a_fix(proj, tmp_path):
    # R3 reads a constant only from a body ending in a return
    after = VALIDATE.replace("  return true;\n}\nconst", "  {\n    return true;\n  }\n}\nconst")
    _, receipt = _prove(proj, tmp_path, {"src/a.js": VALIDATE}, {"src/a.js": after})
    assert _state(receipt, R3) == ("HOLD", "rule_not_decided")


R4 = "success_without_effect"
EFFECT = (
    "export {};\nfunction writeRecord(record) {\n  return null;\n}\n"
    "function save(record) {\n  writeRecord(record);\n  return true;\n}\n"
)


def test_a_success_report_r4_does_not_read_is_not_a_fix(proj, tmp_path):
    after = EFFECT.replace(
        "  writeRecord(record);\n  return true;\n",
        "  writeRecord(record);\n  {\n    return true;\n  }\n",
    )
    _, receipt = _prove(proj, tmp_path, {"src/e.js": EFFECT}, {"src/e.js": after})
    assert _state(receipt, R4) == ("HOLD", "rule_not_decided")


def test_a_real_r4_fix_is_still_a_fix_candidate(proj, tmp_path):
    # the callee now stores the record (an effect R4 observes; an unknown call such as
    # db.put would leave R4 undecided, which is held)
    after = EFFECT.replace(
        "  return null;\n}\nfunction save",
        "  record.saved = true;\n  return null;\n}\nfunction save",
    )
    _, receipt = _prove(proj, tmp_path, {"src/e.js": EFFECT}, {"src/e.js": after})
    assert _state(receipt, R4) == ("FIXED_CANDIDATE", "finding_gone")
