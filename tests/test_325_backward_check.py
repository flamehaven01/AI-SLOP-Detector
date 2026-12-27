"""3.25 backward check: `prove` does not judge from a snapshot whose own numbers do not
hold, and does not call a finding fixed when the original file never had it.

The gap it closes (3.24.2): a finding that was never there is written into a snapshot,
`self_digest` is computed again, one comment is added to the file, and `prove` answers
FIXED_CANDIDATE and REVIEWABLE.

Two checks, both inside `prove`; no new command and no new record file:

1. Arithmetic. A snapshot (ai-slop-proof-snapshot/2) carries the score of each Python
   file, the values it was computed from and the weights. `prove` computes the score
   again with its own copy of the formula. A snapshot that does not add up is refused:
   exit 2, no receipt.
2. Origin. For a finding that is gone, the file as it was is looked up in git by its
   SHA-256 and scanned again. A finding the original does not have is held
   (`not_in_original`). Without the original the item says so (`origin: NOT_CHECKED`)
   and is judged as before.

What this does not do: it does not find findings the scan missed, and the origin check
runs the same detector, so it does not find a wrong rule.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import random
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Dict, Optional, Tuple

import pytest

from slop_detector.cli import main

APP = "app/calc.py"
CLEAN = "def add(a, b):\n    return a + b\n"
# the except hides every error: bare_except (critical) at this line
BAD = (
    "import json\n\n\ndef load(path):\n    try:\n        return json.loads(path)\n"
    "    except:\n        return {}\n"
)
FIXED = BAD.replace("    except:\n", "    except ValueError:\n")
COMMENT = "\n# a comment that fixes nothing\n"


@pytest.fixture
def proj(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    (root / "app").mkdir(parents=True)
    (root / "app" / "__init__.py").write_text("", encoding="utf-8")
    return root


def _write(root: Path, text: str, rel: str = APP) -> None:
    (root / rel).write_bytes(text.encode("utf-8"))


def _snapshot(root: Path) -> Dict[str, Any]:
    out = root.parent / "before.json"
    assert main(["snapshot", str(root), "-o", str(out)]) == 0
    return json.loads(out.read_text(encoding="utf-8"))


def _seal(snap: Dict[str, Any]) -> Dict[str, Any]:
    """The snapshot with a self_digest that matches, as anyone can compute it."""
    body = {k: v for k, v in snap.items() if k != "self_digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {**body, "self_digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}


def _prove(root: Path, snap: Dict[str, Any]) -> Tuple[int, Optional[Dict[str, Any]]]:
    before, out = root.parent / "edited.json", root.parent / "receipt.json"
    before.write_text(json.dumps(snap), encoding="utf-8")
    if out.exists():
        out.unlink()
    code = main(["prove", str(root), "--before", str(before), "-o", str(out)])
    return code, json.loads(out.read_text(encoding="utf-8")) if out.exists() else None


def _git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    settings = ["-c", "core.autocrlf=false", "-c", "commit.gpgsign=false"]
    subprocess.run(
        ["git", *identity, *settings, *args],
        cwd=str(root),
        check=True,
        capture_output=True,
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"},
    )


def _commit(root: Path, message: str = "x") -> None:
    if not (root / ".git").exists():
        _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


def _only(receipt: Dict[str, Any], rule: str) -> Dict[str, Any]:
    found = [i for i in receipt["items"] if i["rule"] == rule]
    assert len(found) == 1, receipt["items"]
    return found[0]


# -- 1. what a snapshot carries ------------------------------------------------------


def test_a_snapshot_carries_the_score_its_inputs_and_the_weights(proj):
    from slop_detector.core import SlopDetector

    _write(proj, BAD)
    (proj / ".slopconfig.yaml").write_text(
        "weights:\n  ldr: 0.1\n  inflation: 0.2\n  ddc: 0.3\n  purity: 0.4\n", encoding="utf-8"
    )
    snap = _snapshot(proj)
    scanned = SlopDetector(config_path=str(proj / ".slopconfig.yaml"), read_only=True).analyze_file(
        str(proj / APP)
    )
    assert snap["schema"] == "ai-slop-proof-snapshot/2"
    weights = {"ldr": 0.1, "inflation": 0.2, "ddc": 0.3, "purity": 0.4}
    assert snap["measurement"]["weights"] == weights
    score = snap["inventory"][APP]["score"]
    assert score["value"] == pytest.approx(scanned.deficit_score, abs=1e-9)
    assert score["ldr"] == pytest.approx(scanned.ldr.ldr_score, abs=1e-12)
    assert (score["skipped"], score["uncounted"]) == ([], {})


def test_an_older_snapshot_is_refused_with_what_to_do(proj, capsys):
    _write(proj, BAD)
    snap = _snapshot(proj)
    old = copy.deepcopy(snap)
    old["schema"] = "ai-slop-proof-snapshot/1"
    old["measurement"].pop("weights", None)
    for entry in old["inventory"].values():
        entry.pop("score", None)
    capsys.readouterr()
    code, receipt = _prove(proj, _seal(old))
    assert (code, receipt) == (2, None)
    assert "take the snapshot again" in capsys.readouterr().err


def test_a_line_with_the_same_finding_twice_can_be_recorded(proj):
    """3.24.2: both got one id, and `snapshot` of the whole project ended in a traceback."""
    _write(proj, "def add(a, b):\n    return a + b  # " + "TODO: x # " + "TODO: x\n")
    items = [i for i in _snapshot(proj)["items"] if i["rule"] == "todo_comment"]
    assert len({i["id"] for i in items}) == len(items) == 2


@pytest.mark.parametrize(
    "comment", ["# type: ignore  # noqa", "# noqa: E501  # pylint: disable=all"]
)
def test_a_comment_that_silences_two_tools_can_be_recorded(proj, comment):
    """Its two findings had one id: no report and no snapshot of the whole project."""
    _write(proj, f"def add(a, b):\n    return a + b  {comment}\n")
    items = [i for i in _snapshot(proj)["items"] if i["rule"] == "lint_escape"]
    assert len({i["id"] for i in items}) == len(items) == 2


def test_one_finding_reported_twice_is_still_told_as_a_defect():
    import ast

    from slop_detector.finding_identity import locate
    from slop_detector.patterns.placeholder import TodoCommentPattern

    text = "x = 1  # " + "TODO: x\n"
    tree = ast.parse(text)
    twice = [TodoCommentPattern().create_issue(Path("m.py"), 1, 7) for _ in range(2)]
    locate(twice, tree, text)
    assert twice[0].locator == twice[1].locator


# -- 2. arithmetic: a snapshot that does not add up is refused -----------------------


def _add_finding(snap: Dict[str, Any]) -> None:
    extra = copy.deepcopy(next(i for i in snap["items"] if i["rule"] == "bare_except"))
    extra.update(id="F000000000000", semantic_key="0" * 16, cause_key="1" * 16, line=6)
    extra["locator"] = "body[1]/made_up"
    snap["items"].append(extra)


def _drop_finding(snap: Dict[str, Any]) -> None:
    snap["items"] = [i for i in snap["items"] if i["rule"] != "bare_except"]


def _lower_severity(snap: Dict[str, Any]) -> None:
    next(i for i in snap["items"] if i["rule"] == "bare_except")["severity"] = "low"


def _lower_score(snap: Dict[str, Any]) -> None:
    snap["inventory"][APP].setdefault("score", {})["value"] = 0.0


def _raise_ldr(snap: Dict[str, Any]) -> None:
    snap["inventory"][APP].setdefault("score", {})["ldr"] = 0.5


def _change_weights(snap: Dict[str, Any]) -> None:
    snap["measurement"]["weights"] = {"ldr": 0.1, "inflation": 0.1, "ddc": 0.1, "purity": 0.9}


TAMPERS: Dict[str, Callable[[Dict[str, Any]], None]] = {
    "a finding added": _add_finding,
    "a finding removed": _drop_finding,
    "a severity lowered": _lower_severity,
    "a score lowered": _lower_score,
    "an input changed": _raise_ldr,
    "the weights changed": _change_weights,
}


@pytest.mark.parametrize("name", sorted(TAMPERS))
def test_a_snapshot_that_does_not_add_up_is_refused(proj, capsys, name):
    _write(proj, BAD)
    snap = _snapshot(proj)
    TAMPERS[name](snap)
    _write(proj, FIXED)
    capsys.readouterr()
    code, receipt = _prove(proj, _seal(snap))
    assert (code, receipt) == (2, None), receipt and (receipt["acceptance"], receipt["reasons"])
    assert APP in capsys.readouterr().err  # says which file does not add up


def _hide_as_uncounted(snap: Dict[str, Any]) -> None:
    """A made-up finding of no weight in the score, by saying it adds nothing."""
    _add_finding(snap)
    snap["items"][-1]["severity"] = "medium"
    snap["inventory"][APP]["score"]["uncounted"] = {snap["items"][-1]["id"]: None}


def _drop_score(snap: Dict[str, Any]) -> None:
    _add_finding(snap)
    del snap["inventory"][APP]["score"]


def _drop_score_unmeasured(snap: Dict[str, Any]) -> None:
    _drop_score(snap)
    snap["inventory"][APP]["measured"] = False


def _other_file(snap: Dict[str, Any]) -> None:
    _add_finding(snap)
    snap["items"][-1]["file"] = "app/none.py"


def _candidate_in_another_file(snap: Dict[str, Any]) -> None:
    from slop_detector.service.score_check import _id_of

    _other_file(snap)
    item = snap["items"][-1]
    item["kind"] = "REVIEW_CANDIDATE"
    item["id"] = _id_of(item)  # the id is right: only its file is missing


@pytest.mark.parametrize(
    "tamper, says",
    [
        (_hide_as_uncounted, "not counted"),
        (_drop_score, "no score"),
        (_drop_score_unmeasured, "no score"),
        (_other_file, "not in the inventory"),
        (_candidate_in_another_file, "not in the inventory"),
    ],
)
def test_the_ways_around_the_arithmetic_are_refused(proj, capsys, tamper, says):
    _write(proj, BAD)
    snap = _snapshot(proj)
    tamper(snap)
    _write(proj, FIXED)
    capsys.readouterr()
    assert _prove(proj, _seal(snap)) == (2, None)
    assert says in capsys.readouterr().err


@pytest.mark.parametrize(
    "weights", [None, {}, dict.fromkeys(("ldr", "inflation", "ddc", "purity"), 0)]
)
def test_weights_that_cannot_weigh_are_refused(proj, weights):
    _write(proj, BAD)
    snap = _snapshot(proj)
    snap["measurement"]["weights"] = weights
    assert _prove(proj, _seal(snap)) == (2, None)


def test_a_scan_that_contradicts_itself_writes_no_snapshot(proj, monkeypatch, capsys):
    """Found when the snapshot is taken, not after the code it is of has changed."""
    from slop_detector.service import prove

    right = prove._score_entry
    monkeypatch.setattr(
        prove, "_score_entry", lambda f, root: {**right(f, root), "value": f.deficit_score + 1}
    )
    _write(proj, BAD)
    out = proj.parent / "before.json"
    assert main(["snapshot", str(proj), "-o", str(out)]) == 2
    assert "does not add up" in capsys.readouterr().err and not out.exists()


def test_a_file_that_does_not_parse_has_no_score_and_is_no_contradiction(proj):
    _write(proj, BAD)
    _write(proj, "def broken(:\n", "app/broken.py")
    snap = _snapshot(proj)
    assert "score" not in snap["inventory"]["app/broken.py"]
    _write(proj, FIXED)
    code, receipt = _prove(proj, _seal(snap))
    assert receipt is not None and _only(receipt, "bare_except")["state"] == "FIXED_CANDIDATE"


def test_findings_that_add_no_penalty_are_named(proj):
    """Three imports of one undeclared package are one cause: two add nothing."""
    (proj / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "1"\n', "utf-8")
    lines = "".join(f"import no_such_pkg_{'x' * 9}.m{n}\n" for n in range(3))
    _write(proj, lines + "\n\ndef f():\n    return no_such_pkg_xxxxxxxxx\n")
    snap = _snapshot(proj)
    imports = [i for i in snap["items"] if i["file"] == APP and "import" in i["rule"]]
    assert len(imports) == 3
    assert len(snap["inventory"][APP]["score"]["uncounted"]) == 2
    code, receipt = _prove(proj, snap)
    assert code == 1 and receipt is not None  # judged, not refused


def test_a_finding_about_the_environment_adds_no_penalty_and_is_accepted(proj):
    """Declared, but not installed where the scan runs: nothing stands for it."""
    text = '[project]\nname = "demo"\nversion = "1"\ndependencies = ["zz-not-installed"]\n'
    (proj / "pyproject.toml").write_text(text, "utf-8")
    _write(proj, "import zz_not_installed\n\n\ndef f():\n    return zz_not_installed.x\n")
    snap = _snapshot(proj)
    (item,) = [i for i in snap["items"] if i["file"] == APP]
    assert item["rule"] == "runtime_unavailable_dependency"
    assert snap["inventory"][APP]["score"]["uncounted"] == {item["id"]: None}
    code, receipt = _prove(proj, snap)
    assert code == 1 and receipt is not None  # judged, not refused


def test_the_same_snapshot_untouched_is_accepted(proj):
    """The control of the refusals above: nothing but the tampering refuses."""
    _write(proj, BAD)
    snap = _snapshot(proj)
    _write(proj, FIXED)
    code, receipt = _prove(proj, _seal(snap))
    assert code == 0 and receipt is not None
    assert _only(receipt, "bare_except")["state"] == "FIXED_CANDIDATE"


# -- 3. origin: a finding the original file never had ---------------------------------


def _snapshot_of_other_code(root: Path, original: str, other: str) -> Dict[str, Any]:
    """A snapshot that adds up, taken of `other`, but says it is of `original`."""
    _write(root, other)
    snap = _snapshot(root)
    sha = hashlib.sha256(original.encode("utf-8")).hexdigest()
    was = snap["inventory"][APP]["sha256"]
    _write(root, original)
    return _seal(json.loads(json.dumps(snap).replace(was, sha)))


def test_a_finding_the_original_never_had_is_not_fixed(proj):
    _write(proj, FIXED)
    _commit(proj)
    snap = _snapshot_of_other_code(proj, original=FIXED, other=BAD)
    _write(proj, FIXED + COMMENT)
    code, receipt = _prove(proj, snap)
    assert code == 1 and receipt is not None
    item = _only(receipt, "bare_except")
    assert (item["state"], item["reason"]) == ("HOLD", "not_in_original")
    assert "not_in_original" in receipt["reason_meanings"]


@pytest.mark.parametrize("committed", [False, True], ids=["fix uncommitted", "fix committed"])
def test_a_real_fix_is_confirmed_against_the_original(proj, committed):
    """An agent often commits its fix before `prove`: the original is then not HEAD."""
    _write(proj, BAD)
    _commit(proj, "before")
    snap = _snapshot(proj)
    _write(proj, FIXED)
    if committed:
        _commit(proj, "fix")
    code, receipt = _prove(proj, snap)
    assert code == 0 and receipt is not None
    item = _only(receipt, "bare_except")
    assert (item["state"], item["origin"]) == ("FIXED_CANDIDATE", "CONFIRMED")


def test_an_original_stored_with_other_line_ends_is_found(proj):
    _write(proj, BAD.replace("\n", "\r\n"))
    _write(proj, "* text eol=crlf\n", ".gitattributes")
    _commit(proj, "before")
    snap = _snapshot(proj)
    _write(proj, FIXED.replace("\n", "\r\n"))
    code, receipt = _prove(proj, snap)
    assert receipt is not None and _only(receipt, "bare_except")["origin"] == "CONFIRMED"


def test_an_import_finding_the_original_does_not_show_is_not_called_made_up(proj):
    """Its rule reads the declarations and the installed packages, which can have changed."""
    from slop_detector.service.origin_check import NOT_CHECKED, NOT_IN_ORIGINAL, Origin

    class Detector:
        def analyze_code_string(self, *_):
            return SimpleNamespace(file_path=str(proj / APP), pattern_issues=[])

    _write(proj, BAD)
    _commit(proj)
    sha = hashlib.sha256(BAD.encode("utf-8")).hexdigest()
    origin = Origin(proj, Detector(), lambda _: {}, lambda *_: {})
    entry = {"sha256": sha}
    item = {"id": "F1", "file": APP, "rule": "undeclared_dependency"}
    assert origin.state(item, entry) == NOT_CHECKED
    assert origin.state({**item, "rule": "bare_except"}, entry) == NOT_IN_ORIGINAL


def test_the_markdown_receipt_shows_the_origin(proj, capsys):
    _write(proj, BAD)
    _snapshot(proj)
    _write(proj, FIXED)
    capsys.readouterr()
    before = str(proj.parent / "before.json")
    assert main(["prove", str(proj), "--before", before, "--format", "md"]) == 0
    text = capsys.readouterr().out
    assert text.count("finding_gone (origin: NOT_CHECKED)") == 2  # changed items, all items


def test_without_the_original_the_receipt_says_it_was_not_checked(proj):
    _write(proj, BAD)
    snap = _snapshot(proj)
    _write(proj, FIXED)
    code, receipt = _prove(proj, snap)
    assert code == 0 and receipt is not None
    item = _only(receipt, "bare_except")
    assert (item["state"], item["origin"]) == ("FIXED_CANDIDATE", "NOT_CHECKED")


# -- 4. two copies of one formula, bound together --------------------------------------


def test_the_check_has_its_own_formula(proj):
    """It must not call the code it checks: a bug there would pass on both sides."""
    import ast

    from slop_detector.service import score_check

    tree = ast.parse(Path(score_check.__file__).read_text(encoding="utf-8"))
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in imported if "core" in m or "gate" in m or m.endswith("prove")]


def test_both_formulas_give_one_score():
    from slop_detector.core_scoring import calculate_slop_status
    from slop_detector.service.score_check import recomputed_score

    rng = random.Random(325)
    edges = [0.0, 1e-5, 1e-4, 0.3, 0.5, 1.0]
    for case in range(400):
        ldr, ddc = (rng.choice(edges) if case % 3 == 0 else rng.random() for _ in range(2))
        inflation = rng.choice([0.0, 0.5, 1.0, 1.999, 2.0, 2.5, 10.0, rng.random() * 3])
        severities = rng.choices(
            ["critical", "high", "medium", "low"], k=rng.choice([0, 1, 2, 3, 12])
        )
        skip = frozenset(n for n in ("ldr", "inflation", "ddc") if rng.random() < 0.2)
        weights = {k: rng.random() + 0.01 for k in ("ldr", "inflation", "ddc", "purity")}
        issues = [
            SimpleNamespace(
                severity=SimpleNamespace(value=severity),
                pattern_id="bare_except",
                file="m.py",
                line=n,
                column=0,
                evidence=None,
            )
            for n, severity in enumerate(severities)
        ]
        want = calculate_slop_status(
            weights,
            SimpleNamespace(ldr_score=ldr),
            SimpleNamespace(inflation_score=inflation),
            SimpleNamespace(usage_ratio=ddc, scored_usage_ratio=ddc, fake_imports=[]),
            issues,
            skip,
        )[0]
        entry = {
            "ldr": ldr,
            "inflation": inflation,
            "ddc": ddc,
            "skipped": sorted(skip),
            "uncounted": {},
        }
        findings = [{"id": str(n), "severity": s} for n, s in enumerate(severities)]
        assert recomputed_score(entry, weights, findings) == pytest.approx(want, abs=1e-9), entry


# -- 5. the governance commands it replaces ---------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [["verify-governance"], ["verify-governance", "./.cr-ep"], ["--project", ".", "--governance"]],
)
def test_the_removed_commands_say_where_they_went(proj, monkeypatch, capsys, argv):
    _write(proj, CLEAN)
    monkeypatch.chdir(proj)
    assert main(argv) == 2
    out = capsys.readouterr()
    assert out.out == "" and out.err.count("\n") == 1
    assert "removed in 3.25.0" in out.err and "snapshot" in out.err and "prove" in out.err
    assert not (proj / ".cr-ep").exists()
