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
  held as before. Go and Rust findings stay `symbol_unverifiable`.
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
    snapshot, _ = _prove(proj, tmp_path, {"web/store.js": SAVE + OTHER, "web/clean.js": OTHER}, {})
    inventory = snapshot["inventory"]
    assert inventory["web/store.js"]["symbols"] == {"save": [[1, 8]], "other": [[9, 11]]}
    assert "symbols" not in inventory["web/clean.js"]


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
            entry.pop("symbols", None)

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
    assert js_symbols.symbol_spans(path, digest) == {"save": [[1, 8]]}
    assert js_symbols.symbol_spans(path, "0" * 64) is None


def test_a_snapshot_with_malformed_names_is_refused(proj, tmp_path):
    from slop_detector.service.prove import ProveInputError

    def strip(snapshot):
        snapshot["inventory"]["web/store.js"]["symbols"] = {"save": [1, 8]}

    with pytest.raises(ProveInputError):
        _prove(proj, tmp_path, {"web/store.js": SAVE}, {"web/store.js": FIXED_SAVE}, strip=strip)


# --- Go stays as it was --------------------------------------------------------------------

GO = 'package main\n\nimport "fmt"\n\nfunc Run() {\n\tfmt.Println("x")\n}\n'


def test_a_go_finding_that_is_gone_is_still_unverifiable(proj, tmp_path):
    fixed = GO.replace('\tfmt.Println("x")\n', "\treturn\n").replace('import "fmt"\n\n', "")
    _, receipt = _prove(proj, tmp_path, {"cmd/main.go": GO}, {"cmd/main.go": fixed})
    gone = [(i["state"], i["reason"]) for i in receipt["items"] if i["file"] == "cmd/main.go"]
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
