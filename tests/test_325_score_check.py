"""3.25: which findings a snapshot may list as adding no penalty, each condition alone.

A finding added to a snapshot has no weight in the score when it is listed as `uncounted`,
so `prove` accepts that only for the reasons the scorer has. test_325_backward_check.py
covers the check as a whole; here each condition fails by itself, beside a control where all
of them hold.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.cli import main
from slop_detector.metrics.hallucination_deps import namespace_import_names
from slop_detector.service import score_check as check


def _finding(item_id, rule, severity="medium", line=3, subject="", evidence=""):
    item = {"id": item_id, "rule": rule, "severity": severity, "line": line}
    item.update(kind="FINDING", file="a.py", symbol="<module>", evidence=evidence)
    return {**item, "cause_key": check._cause_of(item, subject)}


def _accepted(item, given, *others, uncounted=()):
    score = {"uncounted": {item["id"]: given, **dict.fromkeys(uncounted)}}
    return check._may_not_count(item, score, {f["id"]: f for f in (item, *others)})


def _nested(rule="nested_complexity", line=3):
    return _finding("F2", rule, "critical", line)


def test_a_deep_nesting_counts_with_the_nested_complexity_of_its_line():
    deep, given = _finding("F1", "deep_nesting", "high"), {"by": "F2", "about": []}
    assert _accepted(deep, given, _nested())
    assert not _accepted(deep, given, _nested(line=9))
    assert not _accepted(deep, given, _nested(rule="god_function"))


def test_the_finding_it_counts_with_is_there_and_counts():
    deep, given = _finding("F1", "deep_nesting", "high"), {"by": "F2", "about": []}
    assert not _accepted(deep, given)
    assert not _accepted(deep, given, _nested(), uncounted=["F2"])


def _import(item_id, subject, rule="undeclared_dependency", severity="medium", evidence=""):
    return _finding(item_id, rule, severity, subject=subject, evidence=evidence)


def _pair(first="pkg.a", second="pkg.b", about=None, one=None, two=None):
    given = {"by": "F2", "about": about or [first, second, "pkg"]}
    return _accepted(
        _import("F1", first, **(one or {})), given, _import("F2", second, **(two or {}))
    )


def test_import_findings_of_one_package_count_once():
    assert _pair()
    assert _pair(one={"severity": "high"}, two={"severity": "high"})
    assert not _pair(one={"severity": "high"})  # the one that counts weighs less
    assert not _pair(two={"rule": "phantom_import"})
    assert not _pair(one={"rule": "bare_except"}, two={"rule": "bare_except"})
    assert not _pair(second="other.b")


@pytest.mark.parametrize("rule", ["provider_conflict", "runtime_unavailable_dependency"])
def test_so_do_those_about_the_environment(rule):
    assert _pair(one={"rule": rule}, two={"rule": rule})


@pytest.mark.parametrize(
    "about", [["pkg.a", "pkg.b"], ["pkg.x", "pkg.b", "pkg"], ["pkg.a", "pkg.x", "pkg"]]
)
def test_the_names_are_those_of_the_records(about):
    assert not _pair(about=about)


def test_a_finding_about_the_environment_counts_with_no_other():
    assert _accepted(_finding("F1", "provider_conflict"), None)
    assert not _accepted(_finding("F1", "bare_except"), None)


def test_what_a_file_was_not_scored_for_is_told():
    assert check._problem({"measured": True}, {}, []) == "it has no score"
    assert check._problem({"measured": False}, {}, []) == ""
    told = check._problem({"score": {"uncounted": {"F9": None}}, "measured": True}, {}, [])
    assert told == "F9 is listed as not counted, but it has to count"


def test_below_a_namespace_both_findings_name_the_package():
    top = sorted(namespace_import_names())[0]
    first, second, named = f"{top}.a", f"{top}.b", {"evidence": "from 'Pkg'"}
    about = [first, second, "pkg"]
    assert _pair(first, first, [first, first, "pkg"])
    assert not _pair(first, second, about)
    assert _pair(first, second, about, named, named)
    assert not _pair(first, second, about, named)
    assert not _pair(first, second, about, two=named)


def test_a_weight_may_be_zero_but_not_all():
    assert check.weights_shape({"ldr": 1, "inflation": 0, "ddc": 0, "purity": 0})
    assert not check.weights_shape(dict.fromkeys(check.WEIGHTS, 0))
    assert not check.weights_shape({"ldr": 1, "inflation": -0.1, "ddc": 0, "purity": 0})


@pytest.mark.parametrize("weight", [True, "1", None, 10**400, float("inf"), float("nan")])
def test_a_weight_is_a_number(weight):
    assert not check.weights_shape({"ldr": weight, "inflation": 1, "ddc": 1, "purity": 1})


def test_the_weights_have_a_sum():
    assert not check.weights_shape(dict.fromkeys(check.WEIGHTS, 1e308))


@pytest.mark.parametrize(
    "given, right",
    [
        (None, True),
        ({"by": "F2", "about": []}, True),
        (5, False),
        (["by", "about"], False),
        ({"by": "F2"}, False),
        ({"by": "F2", "about": [], "more": 1}, False),
        ({"by": 2, "about": []}, False),
        ({"by": "F2", "about": 3}, False),
        ({"by": "F2", "about": [3]}, False),
    ],
)
def test_the_shape_of_what_it_counts_with(given, right):
    values = {"value": 0.0, "ldr": 1.0, "inflation": 0.0, "ddc": 1.0, "skipped": []}
    assert check.score_shape({**values, "uncounted": {"F1": given}}) is right


def test_what_adds_no_penalty_is_given_by_id():
    values = {"value": 0.0, "ldr": 1.0, "inflation": 0.0, "ddc": 1.0, "skipped": []}
    assert not check.score_shape({**values, "uncounted": ["F1"]})


def test_a_severity_no_finding_has_is_told():
    entry = {"score": {"uncounted": {}}, "measured": True}
    told = check._problem(entry, {}, [_finding("F1", "bare_except", "grave")])
    assert told == "F1 has no severity a finding has"


def test_each_nesting_of_a_scan_is_named_with_its_own(tmp_path, monkeypatch):
    """Two functions nested too deep, after another finding: the right one stands for each."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    root.mkdir()
    # each `for` holds an `if`, which holds the next `for`
    body, pad = "", 1
    for n in range(4):
        body += f"{'    ' * pad}for x{n} in a:\n{'    ' * (pad + 1)}if x{n} and b or c:\n"
        pad += 2
    body += f"{'    ' * pad}send(x0, x3)\n"
    text = "try:\n    import json\nexcept:\n    json = None\n\n\n"
    text += "\n\n".join(f"def {name}(a, b, c):\n{body}" for name in ("one", "two"))
    (root / "a.py").write_text(text, encoding="utf-8")
    out = tmp_path / "before.json"
    assert main(["snapshot", str(root), "-o", str(out)]) == 0
    snap = json.loads(out.read_text(encoding="utf-8"))
    items = {i["id"]: i for i in snap["items"]}
    uncounted = snap["inventory"]["a.py"]["score"]["uncounted"]
    pairs = [(items[i], items[given["by"]]) for i, given in uncounted.items()]
    assert sorted(one["symbol"] for one, _ in pairs) == ["one", "two"]
    for one, other in pairs:
        assert (one["rule"], other["rule"]) == ("deep_nesting", "nested_complexity")
        assert one["symbol"] == other["symbol"]


def test_a_score_off_by_exactly_the_tolerance_is_accepted():
    """0 against 1e-6 is exact: no rounding decides it."""
    values = {"ldr": 1.0, "inflation": 0.0, "ddc": 1.0, "skipped": [], "uncounted": []}
    weights = {"ldr": 0.4, "inflation": 0.3, "ddc": 0.2, "purity": 0.1}
    assert check.recomputed_score(values, weights, []) == 0.0
    entry = {"measured": True, "score": {**values, "value": check._TOLERANCE}}
    assert check._problem(entry, weights, []) == ""
    entry["score"]["value"] = 2 * check._TOLERANCE
    assert "its findings and values give" in check._problem(entry, weights, [])
