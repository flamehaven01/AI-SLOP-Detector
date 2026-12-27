"""3.25: a snapshot that lost a part never makes `prove` say more than the whole one does.

`prove` asks what the snapshot gives (which functions did nothing already, how often a name
was defined). A field that was taken out, with the digest computed again, took its question
with it: a change that fixes nothing went from HOLD to REVIEWABLE. Here each field is taken
out, or set to null, one at a time.
"""

from __future__ import annotations

import ast
import copy
import json
import subprocess

import pytest

from slop_detector.cli import main
from slop_detector.service import prove as proving

PY = "def save(x):\n    pass\n"
PY_ERROR = "def save(x):\n    try:\n        send(x)\n    except OSError:\n        pass\n"
JS = "export function save(x) {\n  send(x);\n  console.log(x);\n}\n"
GO = 'package a\n\nfunc Save(x int) {\n\tpanic("not implemented")\n}\n'
PY_PAIR = (
    "class A:\n    @property\n    def size(self):\n        pass\n\n"
    "    @size.setter\n    def size(self, x):\n        send(x)\n"
)
JS_INNER = (
    "export function make(y) {\n  function save(x) {\n    console.log(x);\n  }\n"
    "  return [save, y];\n}\n"
)
GO_TWICE = 'package a\n\nfunc init() {\n\tpanic("TODO")\n}\n\nfunc init() {\n\tsend(1)\n}\n'
# file, before, a change that fixes nothing, a change that does. None of the changes adds a
# finding: one would hold the receipt (regression) whatever the item is taken for.
CASES = {
    "py": ("a.py", PY, "def save(x):\n    _ = x\n", "def save(x):\n    send(x)\n"),
    "py_error": (
        "a.py",
        PY_ERROR,
        PY_ERROR.replace("pass", "0"),
        "def save(x):\n    send(x)\n",
    ),
    "py_pair": (
        "a.py",
        PY_PAIR,
        PY_PAIR.split("\n\n")[0].replace("pass", "return self.rows") + "\n",
        PY_PAIR.replace("pass", "return self.rows"),
    ),
    "js": (
        "a.js",
        JS,
        "export function save(x) {\n  const y = x;\n}\n",
        "export function save(x) {\n  send(x);\n}\n",
    ),
    "js_inner": (
        "a.ts",
        JS_INNER,
        JS_INNER.replace("console.log(x)", "x = 1"),
        JS_INNER.replace("console.log(x)", "send(x)"),
    ),
    "js_module": (
        "a.js",
        "export const a = 1;\nconsole.log(a);\n",
        "export const a = 1;\nconsole.log(a);\nsend(a);\n",
        "export const a = 1;\nsend(a);\n",
    ),
    "go": (
        "a.go",
        GO,
        "package a\n\nfunc Save(x int) {\n\t_ = x\n}\n",
        "package a\n\nfunc Save(x int) {\n\tsend(x)\n}\n",
    ),
    "go_twice": (
        "a.go",
        GO_TWICE,
        GO_TWICE.split("\n\nfunc init() {\n\tsend")[0].replace('panic("TODO")', "send(2)") + "\n",
        None,  # which of the two holds the finding is never told
    ),
}
PARSERS = {"js": "tree_sitter_javascript", "go": "tree_sitter_go"}


@pytest.fixture
def case(request, tmp_path, monkeypatch):
    """(snapshot, judge): judge(snapshot, fixed) is "refused" or the receipt."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    kind = request.param.split("_")[0]
    if kind in PARSERS:
        pytest.importorskip(PARSERS[kind])
    rel, before, same, fixed = CASES[request.param]
    root = tmp_path / "proj"
    root.mkdir()
    (root / rel).write_bytes(before.encode())
    snap = proving.take_snapshot(root)
    scan, scans = proving.scan_snapshot, {}

    def once(target, *args, **kwargs):  # the scan after the change does not depend on `snap`
        text = (root / rel).read_bytes()
        if text not in scans:
            scans[text] = scan(target, *args, **kwargs)
        return copy.deepcopy(scans[text])

    monkeypatch.setattr(proving, "scan_snapshot", once)

    def judge(given, is_fixed=False):
        (root / rel).write_bytes((fixed if is_fixed else same).encode())
        path = tmp_path / "s.json"
        path.write_text(json.dumps(sealed(given)), encoding="utf-8")
        try:
            return proving.prove(root, path)
        except proving.ProveInputError as exc:
            return f"refused: {exc}"

    judge.has_fix = fixed is not None
    return snap, judge


def sealed(snap):
    body = {k: v for k, v in snap.items() if k != "self_digest"}
    return {**body, "self_digest": proving._digest(body)}


def paths(value, at=()):
    """Each key of the dicts and each place of the lists in a snapshot."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield (*at, key)
            yield from paths(inner, (*at, key))
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield (*at, n)
            yield from paths(inner, (*at, n))


def changed(snap, path, null):
    given = copy.deepcopy(snap)
    holder = given
    for key in path[:-1]:
        holder = holder[key]
    if null:
        holder[path[-1]] = None
    else:
        del holder[path[-1]]
    return given


ALL = pytest.mark.parametrize("case", sorted(CASES), indirect=True)


def states(receipt):
    """item id -> what it was taken for; {} when the snapshot is refused."""
    if isinstance(receipt, str):
        return {}
    return {item["id"]: item["state"] for item in receipt["items"]}


@ALL
def test_the_whole_snapshot_tells_the_two_changes_apart(case):
    snap, judge = case
    held = judge(snap)
    assert held["acceptance"] == "HOLD" and not held["new_items"]
    assert set(states(held).values()) - {"FIXED_CANDIDATE"}
    if judge.has_fix:
        assert judge(snap, is_fixed=True)["acceptance"] == "REVIEWABLE"


@ALL
@pytest.mark.parametrize("null", [False, True])
def test_no_part_that_is_gone_turns_a_held_finding_into_a_fix(case, null):
    """Each finding by itself: the receipt can be held for something else (R5)."""
    snap, judge = case
    held = {key for key, state in states(judge(snap)).items() if state != "FIXED_CANDIDATE"}
    tried, passed = 0, []
    for path in paths(snap):
        receipt = judge(changed(snap, path, null))
        tried += 1
        if any(states(receipt).get(key) == "FIXED_CANDIDATE" for key in held):
            passed.append(path)
    assert tried > 40 and passed == []


@ALL
@pytest.mark.parametrize("null", [False, True])
def test_no_field_that_is_gone_breaks_the_check_of_a_real_fix(case, null):
    """Each is refused or judged; none ends in a traceback."""
    snap, judge = case
    for path in paths(snap) if judge.has_fix else ():
        judge(changed(snap, path, null), is_fixed=True)


@ALL
def test_all_that_a_file_gives_about_its_functions_goes_together(case):
    snap, judge = case
    ((rel, entry),) = snap["inventory"].items()
    every = ("symbols", "definitions", "interfaces", "idle", "silent", "held_by")
    fields = [name for name in every if name in entry]
    assert fields[-3:] == ["idle", "silent", "held_by"] and len(fields) in (4, 5)
    for field in fields:
        given = copy.deepcopy(snap)
        del given["inventory"][rel][field]
        assert judge(given) == f"refused: the snapshot does not add up: {rel}: it has no {field}"
    for field in fields:
        snap["inventory"][rel].pop(field)
    receipt = judge(snap, is_fixed=judge.has_fix)
    if rel.endswith(".py"):  # it was measured, so they were read
        assert receipt == f"refused: the snapshot does not add up: {rel}: it has no definitions"
    else:  # as without a parser
        assert receipt["reasons"] == ["no_fix", "symbol_unverifiable"]


@pytest.mark.parametrize("case", ["js", "js_inner", "go"], indirect=True)
def test_a_function_taken_out_of_the_names_is_missed(case):
    """R5: the finding read as one outside any function, or as one of the function around."""
    snap, judge = case
    ((rel, entry),) = snap["inventory"].items()
    ((key, (name, _)),) = entry["held_by"].items()
    del entry["symbols"][name]
    wants = (
        f"refused: the snapshot does not add up: {rel}: it does not name the function {key} is in"
    )
    assert judge(snap) == judge(snap, is_fixed=True) == wants


@pytest.mark.parametrize("case", ["py", "js"], indirect=True)
def test_a_file_of_another_language_than_it_is_scanned_as_is_refused(case):
    snap, judge = case
    ((rel, entry),) = snap["inventory"].items()
    for language in {"python", "javascript", "go", "rust", "x"} - {entry["language"]}:
        entry["language"] = language
        assert str(judge(snap)).startswith("refused: "), language


def test_the_command_says_which_part_is_missing(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    root, path = tmp_path / "proj", tmp_path / "s.json"
    root.mkdir()
    (root / "a.py").write_text(PY_ERROR, encoding="utf-8")
    assert main(["snapshot", str(root), "-o", str(path)]) == 0
    snap = json.loads(path.read_text(encoding="utf-8"))
    del snap["inventory"]["a.py"]["silent"]
    path.write_text(json.dumps(sealed(snap)), encoding="utf-8")
    (root / "a.py").write_text("def save(x):\n    send(x)\n", encoding="utf-8")
    assert main(["prove", str(root), "--before", str(path)]) == 2
    assert "a.py: it has no silent" in capsys.readouterr().err


def _no_definitions(entry):
    entry["definitions"] = {}
    entry["held_by"] = {key: ["save", 0] for key in entry["held_by"]}


def _outside_any_function(entry):
    entry["symbols"] = {}
    entry["held_by"] = {key: ["<module>", 0] for key in entry["held_by"]}


# each adds up: only the original file shows that it is not of this code
FORGED = {
    "py idle": lambda e: e.update(idle={"save": [[90, 91]]}),
    "py definitions": _no_definitions,
    "py interfaces": lambda e: e.update(interfaces=["save"]),
    "py silent": lambda e: e.update(silent={"save": [[90, ""]]}),
    "js symbols": _outside_any_function,
    "js_inner symbols": _outside_any_function,
    "go symbols": _outside_any_function,
}


def test_a_class_and_a_function_are_told_apart():
    names = proving._definitions_of(ast.parse("class C:\n    def m(self): pass\n"))
    assert names == {"C": [(1, 2, "class")], "C.m": [(2, 2, "function")]}


@pytest.mark.parametrize("forged", sorted(FORGED))
def test_what_the_original_does_not_give_is_held(tmp_path, monkeypatch, forged):
    """The part is there and has the right form; the file in git says something else."""
    kind = forged.split()[0]
    if kind[:2] in PARSERS:
        pytest.importorskip(PARSERS[kind[:2]])
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    rel, before, _, fixed = CASES[kind]
    root, path = tmp_path / "proj", tmp_path / "s.json"
    root.mkdir()
    (root / rel).write_bytes(before.encode())
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
        subprocess.run(["git", *who, *args], cwd=root, check=True, capture_output=True)
    snap = proving.take_snapshot(root)
    (root / rel).write_bytes(fixed.encode())
    path.write_text(json.dumps(snap), encoding="utf-8")
    counted = "CONFIRMED" if kind == "py" else "NOT_CHECKED"  # no JS/TS or Go rule runs again
    assert proving.prove(root, path)["origins"][counted] == 1
    FORGED[forged](snap["inventory"][rel])
    path.write_text(json.dumps(sealed(snap)), encoding="utf-8")
    assert "not_in_original" in proving.prove(root, path)["reasons"]
