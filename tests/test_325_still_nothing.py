"""3.25 `prove`: a change after which the code still does nothing is not a fix.

Until 3.24.2 an empty function went from HOLD to REVIEWABLE with a change that gives it no
behavior: a decorator, a docstring, `if True: pass`, `y = x`. The rule that reported it
reads one spelling of "empty"; the finding went with the spelling.

`prove` now asks one question of the code as it is now: does it do anything. It is asked of
the function a gone finding sat in, and of the exception handler a gone finding was about.
The rules and the score do not change; a function left empty on purpose is held for a
person too.

Also here: numbers a snapshot gives that can be shown to be wrong are never REVIEWABLE, and
a receipt says at its top how many fixes were confirmed in the original file.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from slop_detector.cli import main

EMPTY = "def process(data):\n    pass\n"
HEAD = "def process(data):\n"
WRAP = "def wrapper(fn):\n    return fn\n\n\n"
SWALLOW = (
    "def load(path):\n    text = ''\n    try:\n        text = open(path).read()\n"
    "    except OSError:\n        pass\n    return text\n"
)
OVERLOADS = (
    "from typing import overload\n\n\n@overload\ndef process(data: int) -> int: ...\n\n\n"
    "@overload\ndef process(data: str) -> str: ...\n\n\n"
)


@pytest.fixture
def run(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    root.mkdir()

    def go(before, after, edit=None, git=False, rel="a.py", fmt="json"):
        (root / rel).write_bytes(before.encode("utf-8"))
        if git:
            for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
                who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
                subprocess.run(["git", *who, *args], cwd=root, check=True, capture_output=True)
        snap, out = tmp_path / "s.json", tmp_path / "r.out"
        assert main(["snapshot", str(root), "-o", str(snap)]) == 0
        if edit is not None:
            _edit(snap, edit)
        (root / rel).write_bytes(after.encode("utf-8"))
        args = ["prove", str(root), "--before", str(snap), "--format", fmt, "-o", str(out)]
        code = main(args)
        if not out.exists():
            return code, None
        text = out.read_text(encoding="utf-8")
        out.unlink()
        return code, json.loads(text) if fmt == "json" else text

    return go


def _edit(path: Path, change) -> None:
    snap = json.loads(path.read_text(encoding="utf-8"))
    change(snap)
    body = {k: v for k, v in snap.items() if k != "self_digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    body["self_digest"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    path.write_text(json.dumps(body), encoding="utf-8")


def _reasons(receipt, rule):
    return {i["reason"] for i in receipt["items"] if i["rule"] == rule}


# --- an empty function ---------------------------------------------------------------------

STILL_EMPTY = {
    "decorator": WRAP + "@wrapper\n" + EMPTY,
    "docstring": HEAD + '    """Process the data."""\n',
    "docstring_says_so": HEAD + '    """Does nothing."""\n',
    "if_true": HEAD + "    if True:\n        pass\n",
    "if_argument": HEAD + "    if data:\n        pass\n",
    "assign": HEAD + "    y = data\n",
    "assign_annotated": HEAD + "    y: int = 1\n",
    "bare_name": HEAD + "    data\n",
    "constant": HEAD + "    0\n",
    "arithmetic": HEAD + "    data + 1\n",
    "empty_loop": HEAD + "    for _ in ():\n        pass\n",
    "delete": HEAD + "    del data\n",
    "assert_true": HEAD + "    assert True\n",
    "nested": HEAD + "    def inner():\n        return data.strip()\n",
    "import": HEAD + "    import json\n",
    "global": HEAD + "    global process\n",
    "try": HEAD + "    try:\n        pass\n    finally:\n        data\n",
    "dead_branch": HEAD + "    if False:\n        return data.strip()\n",
    "after_return": HEAD + "    return None\n    return data.strip()\n",
    "after_if_return": HEAD + "    if True:\n        return\n    return data.strip()\n",
    "lambda": HEAD + "    f = lambda: data.strip()\n",
}


@pytest.mark.parametrize("name", sorted(STILL_EMPTY))
def test_a_function_that_still_does_nothing_is_not_fixed(run, name):
    code, receipt = run(EMPTY, STILL_EMPTY[name])
    assert (code, receipt["acceptance"]) == (1, "HOLD")


@pytest.mark.parametrize("name", ["decorator", "docstring", "if_true", "assign", "delete"])
def test_the_reason_says_what_is_wrong(run, name):
    _, receipt = run(EMPTY, STILL_EMPTY[name])
    assert _reasons(receipt, "pass_placeholder") == {"does_nothing"}
    assert "does nothing" in receipt["reason_meanings"]["does_nothing"]


FIXED = {
    "returns": HEAD + "    return data.strip()\n",
    "calls": HEAD + "    print(data)\n",
    "sets_attribute": HEAD + "    data.done = True\n",
    "sets_item": HEAD + "    data['done'] = True\n",
    "deletes_item": HEAD + "    del data['x']\n",
    "refuses": HEAD + "    raise ValueError(data)\n",
    "checks": HEAD + "    assert data\n",
    "refuses_always": HEAD + "    assert False\n",
    "yields": HEAD + "    yield data\n",
    "sets_global": "count = 0\n\n\n" + HEAD + "    global count\n    count = data\n",
    "registers_inner": WRAP + HEAD + "    @wrapper\n    def inner():\n        return data\n",
    "loops": HEAD + "    for row in data:\n        row.save()\n",
    "with": HEAD + "    with data.lock():\n        pass\n",
    "decorated": WRAP + "@wrapper\n" + HEAD + "    return data.strip()\n",
}


@pytest.mark.parametrize("name", sorted(FIXED))
def test_a_function_that_does_something_now_is_a_fix(run, name):
    code, receipt = run(EMPTY, FIXED[name])
    assert _reasons(receipt, "pass_placeholder") == {"finding_gone"}, receipt["reasons"]


def test_the_overloads_beside_a_fixed_function_do_not_hold_it(run):
    body = HEAD + "    return data.strip()\n"
    code, receipt = run(OVERLOADS + EMPTY, OVERLOADS + body)
    assert (code, _reasons(receipt, "pass_placeholder")) == (0, {"finding_gone"})


def test_the_overloads_do_not_hide_a_function_that_is_still_empty(run):
    code, receipt = run(OVERLOADS + EMPTY, OVERLOADS + HEAD + '    """Later."""\n')
    assert (code, _reasons(receipt, "pass_placeholder")) == (1, {"does_nothing"})


def test_a_function_whose_code_was_taken_out_is_not_fixed(run):
    after = 'def load(path):\n    """Load it."""\n'
    code, receipt = run(SWALLOW, after)
    assert (code, _reasons(receipt, "empty_except")) == (1, {"does_nothing"})


def test_a_class_whose_methods_still_do_nothing_is_not_fixed(run):
    before = (
        "class Store:\n    def load(self):\n        pass\n\n    def save(self):\n        pass\n"
    )
    after = before.replace("        pass\n", "        0\n")
    code, receipt = run(before, after)
    assert (code, _reasons(receipt, "interface_only_class")) == (1, {"does_nothing"})


def test_what_the_score_calls_empty_does_nothing():
    """The rule of the score (is_empty_function) is one spelling of the same thing."""
    from slop_detector.metrics.ldr import is_empty_function
    from slop_detector.service.effect_check import does_nothing

    bodies = ["pass", "...", "'''d'''", "return", "return None", "x = None\n    return x"]
    for body in bodies:
        node = ast.parse(HEAD + "    " + body + "\n").body[0]
        assert is_empty_function(node) and does_nothing(node), body


# --- an exception handler ------------------------------------------------------------------

STILL_SILENT = {
    "constant": SWALLOW.replace("        pass\n", "        '...'\n"),
    "unread_name": SWALLOW.replace("        pass\n", "        failed = None\n"),
    "error_name": SWALLOW.replace("OSError:\n        pass", "OSError as e:\n        e"),
    "if_true": SWALLOW.replace("        pass\n", "        if True:\n            pass\n"),
    "suppress": (
        "from contextlib import suppress\n\n\ndef load(path):\n    text = ''\n"
        "    with suppress(OSError):\n        text = open(path).read()\n    return text\n"
    ),
    "suppress_module": (
        "import contextlib\n\n\ndef load(path):\n    text = ''\n"
        "    with contextlib.suppress(OSError):\n        text = open(path).read()\n    return text\n"
    ),
    "suppress_renamed": (
        "from contextlib import suppress as quiet\n\n\ndef load(path):\n    text = ''\n"
        "    with quiet(OSError):\n        text = open(path).read()\n    return text\n"
    ),
}


@pytest.mark.parametrize("name", sorted(STILL_SILENT))
def test_an_error_that_is_still_dropped_is_not_fixed(run, name):
    code, receipt = run(SWALLOW, STILL_SILENT[name])
    assert (code, _reasons(receipt, "empty_except")) == (1, {"does_nothing"})


def test_a_bare_except_that_still_drops_the_error_is_not_fixed(run):
    before = SWALLOW.replace("except OSError:", "except:")
    code, receipt = run(before, STILL_SILENT["constant"])
    assert (code, _reasons(receipt, "bare_except")) == (1, {"does_nothing"})


HANDLED = {
    "fallback": SWALLOW.replace("        pass\n", "        text = None\n"),
    "says_so": SWALLOW.replace("        pass\n", "        print(path)\n"),
    "raises": SWALLOW.replace("        pass\n", "        raise\n"),
    "returns": SWALLOW.replace("        pass\n", "        return None\n"),
    "no_try": "def load(path):\n    return open(path).read()\n",
}


@pytest.mark.parametrize("name", sorted(HANDLED))
def test_a_handled_error_is_a_fix(run, name):
    code, receipt = run(SWALLOW, HANDLED[name])
    assert (code, _reasons(receipt, "empty_except")) == (0, {"finding_gone"}), receipt["reasons"]


def test_a_module_level_fallback_is_a_fix(run):
    before = "try:\n    import yaml\nexcept ImportError:\n    pass\n\nprint(yaml)\n"
    code, receipt = run(before, before.replace("    pass\n", "    yaml = None\n"))
    assert _reasons(receipt, "empty_except") == {"finding_gone"}
    code, receipt = run(before, before.replace("    pass\n", "    0\n"))
    assert _reasons(receipt, "empty_except") == {"does_nothing"}


def test_another_silent_handler_does_not_hold_a_fixed_one(run):
    other = "    try:\n        path.touch()\n    except AttributeError:\n        0\n"
    before = SWALLOW.replace("    return text\n", other + "    return text\n")
    after = before.replace("        pass\n", "        text = None\n")
    code, receipt = run(before, after)
    assert (code, _reasons(receipt, "empty_except")) == (0, {"finding_gone"})
    code, receipt = run(before, before.replace("        pass\n", "        1\n"))
    assert (code, _reasons(receipt, "empty_except")) == (1, {"does_nothing"})


def test_a_handler_that_did_something_already_is_judged_by_the_other_places(run):
    """The `suppress` was there before and has no finding: it does not hold the fixed one."""
    before = (
        "from contextlib import suppress\n\n\ndef load(path):\n    text = ''\n"
        "    with suppress(OSError):\n        path.touch()\n    try:\n"
        "        text = open(path).read()\n    except:\n        text = None\n    return text\n"
    )
    code, receipt = run(before, before.replace("except:", "except OSError:"))
    assert (code, _reasons(receipt, "bare_except")) == (0, {"finding_gone"})


def test_another_finding_at_a_silent_handler_does_not_count_for_its_error(run):
    """The note at the second handler went; its error is dropped as before, with no finding."""
    other = "    try:\n        path.touch()\n    except AttributeError:  # noqa\n        0\n"
    before = SWALLOW.replace("    return text\n", other + "    return text\n")
    after = before.replace("        pass\n", "        text = None\n", 1).replace("  # noqa", "")
    code, receipt = run(before, after)
    rules = {i["rule"] for i in receipt["items"] if i["reason"] == "finding_gone"}
    assert rules == {"empty_except", "lint_escape"}, receipt["items"]


def test_one_of_two_empty_functions_of_a_name_is_fixed(run):
    """The finding of the other is still there: only the one that went is asked about."""
    before = "if FAST:\n    def process(data):\n        pass\nelse:\n    def process(data):\n        ...\n"
    code, receipt = run(before, before.replace("pass\n", "send(data)\n"))
    states = {i["rule"]: (i["state"], i["reason"]) for i in receipt["items"]}
    assert states["pass_placeholder"] == ("FIXED_CANDIDATE", "finding_gone"), states
    assert states["ellipsis_placeholder"][0] != "FIXED_CANDIDATE", states


def test_what_did_nothing_is_kept_for_the_findings_only():
    """Of the errors a function drops, those of a call with a finding and of a handler."""
    from slop_detector.service import prove

    silent = {"f": [[3, "a.Close"], [5, "b.Close"], [7, ""]], "g": [[13, ""]]}
    item = {"rule": "go_ignored_error", "file": "a.go", "symbol": "f", "line": 3}
    entry = {"language": "go", "symbols": {"f": [[1, 9, "function"]], "g": [[11, 15, "function"]]}}
    other = {**item, "rule": "go_empty_func", "line": 5}
    kept = prove._idle_evidence(({"f": [[1, 9]], "g": [[11, 15]]}, silent), [item, other], entry)
    assert kept == {"idle": {"f": [[1, 9]]}, "silent": {"f": [[3, "a.Close"], [7, ""]]}}


@pytest.mark.parametrize(
    "name, was, now, held",
    [
        ("f", {"idle": {}}, ({}, {}), None),
        ("f", {"idle": {}}, None, "symbol_unverifiable"),
        (None, {"idle": {}}, ({}, {}), "symbol_unverifiable"),
        ("f", {}, ({}, {}), "symbol_unverifiable"),
    ],
)
def test_what_cannot_be_read_is_not_a_fix(name, was, now, held):
    from slop_detector.service import prove

    rec = {"rule": "pass_placeholder", "symbol": "f", "line": 1}
    was = {"language": "python", **was}
    assert prove._does_nothing_still(rec, name, [rec], was, now) == held


# --- numbers that can be shown to be wrong ---------------------------------------------------

PHANTOM = (
    "import nonexistent_module_xyz\n\n\ndef process(data):\n"
    "    return nonexistent_module_xyz.trim(data)\n"
)
REAL = HEAD + "    return data.strip()\n"


@pytest.mark.parametrize("git", [True, False])
def test_an_id_that_is_not_the_one_of_its_record_is_refused(run, capsys, git):
    def edit(snap):
        snap["items"][0]["id"] = "F123456789abc"

    assert run(EMPTY, REAL, edit, git) == (2, None)
    assert "F123456789abc" in capsys.readouterr().err


@pytest.mark.parametrize("where", ["metric", "weight"])
def test_a_number_too_large_to_compute_with_is_refused(run, capsys, where):
    def edit(snap):
        if where == "metric":
            snap["inventory"]["a.py"]["score"]["ldr"] = 10**400
        else:
            snap["measurement"]["weights"]["ldr"] = 10**400

    assert run(EMPTY, REAL, edit) == (2, None)
    assert "wrong type" in capsys.readouterr().err


OTHER = PHANTOM.replace(
    "import nonexistent_module_xyz\n", "import nonexistent_module_xyz\nimport other_missing_abc\n"
)
TWICE = PHANTOM + (
    "\n\ndef other():\n    import nonexistent_module_xyz\n\n    return nonexistent_module_xyz\n"
)


def _free(snap, by, about):
    """The first finding adds nothing, for the reason given; the score fits."""
    item = snap["items"][0]
    score = snap["inventory"]["a.py"]["score"]
    given = None if by is None else {"by": snap["items"][by]["id"], "about": about}
    score["uncounted"] = {item["id"]: given}
    score["value"] -= 5.0


NAMES = ["nonexistent_module_xyz", "other_missing_abc", "nonexistent_module_xyz"]


@pytest.mark.parametrize(
    "before, by, about",
    [
        (PHANTOM, None, None),  # not about the environment
        (PHANTOM, 0, [NAMES[0]] * 3),  # stands for itself
        (OTHER, 1, NAMES),  # the same rule, another package
        (OTHER, 1, [NAMES[0]] * 3),  # and a name that is not the one of the record
        (OTHER, 1, []),
    ],
)
def test_a_finding_that_should_have_counted_is_refused(run, capsys, before, by, about):
    assert run(before, REAL, lambda snap: _free(snap, by, about)) == (2, None)
    assert "has to count" in capsys.readouterr().err


def test_a_second_line_of_one_import_is_not_counted_and_accepted(run):
    seen = []

    def look(snap):
        seen.append((snap["items"], snap["inventory"]["a.py"]["score"]["uncounted"]))

    code, receipt = run(TWICE, REAL, look)
    ((items, uncounted),) = seen
    ((left_out, given),) = uncounted.items()
    assert receipt is not None and given["about"] == [NAMES[0]] * 3
    assert {left_out, given["by"]} == {i["id"] for i in items if i["rule"] == "phantom_import"}


@pytest.mark.parametrize("field", ["skipped", "inflation"])
def test_values_the_original_does_not_have_are_held(run, field):
    """They agree with each other; the original in git shows they are not of this code."""
    from slop_detector.service.score_check import recomputed_score

    def edit(snap):
        score = snap["inventory"]["a.py"]["score"]
        score[field] = ["ldr"] if field == "skipped" else 0.5
        found = [i for i in snap["items"] if i["kind"] == "FINDING"]
        score["value"] = recomputed_score(score, snap["measurement"]["weights"], found)

    code, receipt = run(EMPTY, REAL, edit, git=True)
    assert (code, _reasons(receipt, "pass_placeholder")) == (1, {"not_in_original"})


# --- how much of it was confirmed ------------------------------------------------------------


@pytest.mark.parametrize("git, seen", [(True, "CONFIRMED"), (False, "NOT_CHECKED")])
def test_the_receipt_counts_what_was_confirmed(run, git, seen):
    code, receipt = run(EMPTY, REAL, git=git)
    assert code == 0
    assert receipt["origins"] == {"CONFIRMED": 0, "NOT_CHECKED": 0, seen: 1}


def test_the_count_stands_at_the_top_of_the_markdown_receipt(run):
    _, text = run(EMPTY, REAL, fmt="md")
    head = text.split("|")[0]
    assert "confirmed in the original file: 0, not checked: 1" in head
    assert "not checked is not verified" in head


def test_a_receipt_without_a_fix_counts_none(run):
    code, receipt = run(EMPTY, EMPTY + "\n")
    assert (code, receipt["origins"]) == (1, {"CONFIRMED": 0, "NOT_CHECKED": 0})


def test_the_tool_text_says_what_not_checked_means():
    from slop_detector.mcp import server

    assert "NOT_CHECKED" in server._TOOLS["slop_prove"]
    assert copy.deepcopy(server._TOOLS["slop_prove"]).count("not verified") == 1


# --- JS/TS and Go ----------------------------------------------------------------------------

JS_LOG = "export function save(a) {\n  send(a);\n  console.log(a);\n  return a;\n}\n"
JS_FUNCTION = "export function save(a, b) {%s}\n"
JS_NOTHING = {
    "emptied": "\n",
    "constant": " 0; ",
    "variable": " let y = a; y = 2; ",
    "argument": " a; ",
    "parameter_set": " a = 1; ",
    "if": " if (a) {} else {} ",
    "dead_branch": " if (false) { send(a); } ",
    "after_return": " return; send(a); ",
    "undefined": " return undefined; ",
    "null": " return null; ",
    "try": " try {} catch (e) {} finally {} ",
    "loop": " for (const k of []) {} ",
    "inner": " const f = () => send(a); ",
}
JS_SOMETHING = {
    "call": " send(a); ",
    "value": " return a; ",
    "attribute": " a.done = true; ",
    "deletes": " delete a.x; ",
    "outer": " total = a; ",
    "throws": " throw a; ",
    "class": " return new Map(); ",
    "switch": " switch (a) { case 1: send(b); } ",
}


def _parser(name):
    return pytest.importorskip(name)


@pytest.mark.parametrize("suffix", ["js", "ts"])
@pytest.mark.parametrize("name", sorted(JS_NOTHING))
def test_a_js_function_emptied_is_not_fixed(run, name, suffix):
    _parser("tree_sitter_typescript"), _parser("tree_sitter_javascript")
    code, receipt = run(JS_LOG, JS_FUNCTION % JS_NOTHING[name], rel=f"a.{suffix}")
    assert (code, _reasons(receipt, "js_console_log")) == (1, {"does_nothing"})


@pytest.mark.parametrize("name", sorted(JS_SOMETHING))
def test_a_js_function_that_does_something_is_a_fix(run, name):
    _parser("tree_sitter_typescript"), _parser("tree_sitter_javascript")
    code, receipt = run(JS_LOG, JS_FUNCTION % JS_SOMETHING[name], rel="a.ts")
    assert _reasons(receipt, "js_console_log") == {"finding_gone"}, receipt["reasons"]


GO = (
    "package a\n\nfunc Save(x int, m map[int]int) (out error) {\n%s\treturn nil\n}\n\n"
    "func Other(x int) error {\n\treturn send(x)\n}\n"
)
GO_NOTHING = {
    "nil": "",
    "blank": "\t_ = x\n",
    "if": "\tif x > 0 {\n\t}\n",
    "variable": "\ty := 1\n\ty++\n\t_ = y\n",
    "dead_branch": "\tif false {\n\t\tsend(x)\n\t}\n",
    "loop": "\tfor i := 0; i < 3; i++ {\n\t}\n",
}
GO_SOMETHING = {
    "call": "\tstore(x)\n",
    "result": "\tout = problem\n",
    "item": "\tm[x] = 1\n",
    "receive": "\t<-done\n",
}


@pytest.mark.parametrize("name", sorted(GO_NOTHING))
def test_a_go_function_that_does_nothing_is_not_fixed(run, name):
    _parser("tree_sitter_go")
    before = GO % '\tpanic("not implemented")\n'
    code, receipt = run(before, GO % GO_NOTHING[name], rel="a.go")
    assert (code, _reasons(receipt, "go_panic")) == (1, {"does_nothing"})


@pytest.mark.parametrize("name", sorted(GO_SOMETHING))
def test_a_go_function_that_does_something_is_a_fix(run, name):
    _parser("tree_sitter_go")
    before = GO % '\tpanic("not implemented")\n'
    code, receipt = run(before, GO % GO_SOMETHING[name], rel="a.go")
    assert (code, _reasons(receipt, "go_panic")) == (0, {"finding_gone"})


GO_DROPPED = {
    "call_alone": "\tsend(x)\n",
    "defer": "\tdefer send(x)\n",
    "empty_if": "\tif err := send(x); err != nil {\n\t}\n",
    "empty_if_after": "\terr := send(x)\n\tif err != nil {\n\t}\n",
    "blank_later": "\terr := send(x)\n\t_ = err\n",
}
GO_HANDLED = {
    "returned": "\tif err := send(x); err != nil {\n\t\treturn err\n\t}\n",
    "logged": "\tif err := send(x); err != nil {\n\t\tlog(err)\n\t}\n",
    "set": "\tout = send(x)\n\tstore(x)\n",
}


@pytest.mark.parametrize("name", sorted(GO_DROPPED))
def test_a_go_error_that_is_still_dropped_is_not_fixed(run, name):
    _parser("tree_sitter_go")
    after = GO % ("\tstore(x)\n" + GO_DROPPED[name])
    code, receipt = run(GO % "\tstore(x)\n\t_ = send(x)\n", after, rel="a.go")
    assert (code, _reasons(receipt, "go_ignored_error")) == (1, {"does_nothing"})


@pytest.mark.parametrize("name", sorted(GO_HANDLED))
def test_a_go_error_that_is_handled_is_a_fix(run, name):
    _parser("tree_sitter_go")
    after = GO % ("\tstore(x)\n" + GO_HANDLED[name])
    code, receipt = run(GO % "\tstore(x)\n\t_ = send(x)\n", after, rel="a.go")
    assert (code, _reasons(receipt, "go_ignored_error")) == (0, {"finding_gone"})


def test_each_finding_that_went_has_to_stop_dropping_its_error():
    from slop_detector.service.effect_check import still_dropped

    before = [[1, "send"], [2, "send"], [3, "store"]]
    assert not still_dropped(1, [1], before, [[2, "send"], [3, "store"]])
    assert still_dropped(1, [1], before, [[1, "send"], [2, "send"]])
    assert still_dropped(1, [1, 2], before, [[2, "send"]])
    assert not still_dropped(1, [1, 2], before, [[3, "store"], [4, "store"]])


# --- the comparison is made with what was reviewed -------------------------------------------


def test_a_finding_inside_a_function_does_not_look_changed_since_the_review(tmp_path, monkeypatch):
    """`config propose` took its scan without the names of functions, so its digest was never
    that of a snapshot with a finding in one."""
    from slop_detector.service.proposal_compare import _scan
    from slop_detector.service.prove import take_snapshot

    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.py").write_text(SWALLOW + "\n\n" + EMPTY, encoding="utf-8")
    assert _scan(root, None)[0]["self_digest"] == take_snapshot(root)["self_digest"]
