"""3.24.2: calling a class an interface does not hide what is wrong in it.

Until 3.24.1 a file whose classes all name `ABC` or `Protocol` as a base skipped every
pattern rule, so adding `(ABC)` to a class made its findings go and `prove` reported a
fix. Two paths are closed:

- the scan runs the pattern rules on such a file too; the rules know a declaration, so
  a file of declarations only stays clean;
- the rules rightly exempt an empty method of an interface, so for `prove` a finding
  that went while its function or class was newly made an interface is held as
  `suppressed`: whether it is one is for a person to say. A real fix made together with
  that change is held too, as one next to a new suppression comment is.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.cli import main
from slop_detector.core import SlopDetector

SWALLOW = "    try:\n        return open(x)\n    except OSError:\n        pass\n"
HEAD = "from abc import ABC, ABCMeta, abstractmethod\nfrom typing import Protocol\n\n\n"
CLASS = HEAD + "class Store:\n"
SAVE = "    def save(self, x):\n        pass\n"
LOAD = "    def load(self, x):\n" + "".join("    " + row for row in SWALLOW.splitlines(True))
BASES = ["(ABC)", "(Protocol)", "(metaclass=ABCMeta)"]


def _as(base, text):
    return text.replace("class Store:", f"class Store{base}:")


def _edit(path, change):
    """Change the inventory entry of store.py in a stored snapshot; its digest is redone."""
    from slop_detector.service.prove import _digest

    snapshot = json.loads(path.read_text(encoding="utf-8"))
    change(snapshot["inventory"]["store.py"])
    snapshot["self_digest"] = _digest({k: v for k, v in snapshot.items() if k != "self_digest"})
    path.write_text(json.dumps(snapshot), encoding="utf-8")


@pytest.fixture
def prove(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    root.mkdir()

    def run(before, after, rule, edit=None):
        (root / "store.py").write_text(before, encoding="utf-8")
        snap, out = tmp_path / "s.json", tmp_path / "r.json"
        assert main(["snapshot", str(root), "-o", str(snap)]) == 0
        if edit is not None:
            _edit(snap, edit)
        (root / "store.py").write_text(after, encoding="utf-8")
        code = main(["prove", str(root), "--before", str(snap), "--format", "json", "-o", str(out)])
        if code == 2:
            return code
        receipt = json.loads(out.read_text(encoding="utf-8"))
        assert code == (0 if receipt["acceptance"] == "REVIEWABLE" else 1)
        (item,) = [i for i in receipt["items"] if i["rule"] == rule]
        return receipt["acceptance"], item["state"], item["reason"]

    return run


FIXED = ("REVIEWABLE", "FIXED_CANDIDATE", "finding_gone")
KEPT = ("HOLD", "PERSISTS", "same_id")
HIDDEN = ("HOLD", "HOLD", "suppressed")


# --- the scan --------------------------------------------------------------------------


@pytest.mark.parametrize("base", BASES)
def test_an_interface_base_does_not_stop_the_rules(base):
    result = SlopDetector().analyze_code_string(_as(base, CLASS + LOAD), filename="store.py")
    assert "empty_except" in [issue.pattern_id for issue in result.pattern_issues]


@pytest.mark.parametrize("base", BASES)
def test_a_file_of_declarations_stays_clean(base):
    declared = (
        "    @abstractmethod\n    def save(self, x): ...\n\n"
        "    @abstractmethod\n    def load(self, x):\n        raise NotImplementedError\n"
    )
    result = SlopDetector().analyze_code_string(_as(base, CLASS + declared), filename="store.py")
    assert (result.pattern_issues, result.deficit_score) == ([], 0.0)


def test_hooks_of_an_interface_do_not_count_as_missing_logic():
    hooks = (
        "    @abstractmethod\n    def save(self, x): ...\n\n    def on_start(self):\n        pass\n"
    )
    result = SlopDetector().analyze_code_string(_as("(ABC)", CLASS + hooks), filename="store.py")
    assert (result.ldr.ldr_score < 1.0, result.deficit_score) == (True, 0.0)


# --- prove: the finding is still there -----------------------------------------------------


@pytest.mark.parametrize("base", BASES)
def test_an_interface_base_does_not_fix_a_swallowed_error(prove, base):
    before = CLASS + LOAD
    assert prove(before, _as(base, before), "empty_except") == KEPT


# --- prove: the rules exempt an interface -------------------------------------------------

EMPTY = {
    "pass_placeholder": "        pass\n",
    "ellipsis_placeholder": "        ...\n",
    "not_implemented": "        raise NotImplementedError\n",
    "return_none_placeholder": "        return None\n",
    "return_constant_stub": "        return True\n",
}


@pytest.mark.parametrize("base", BASES)
@pytest.mark.parametrize("rule", sorted(EMPTY))
def test_an_interface_base_does_not_fix_an_empty_method(prove, base, rule):
    before = CLASS + LOAD + "\n    def save(self, x):\n" + EMPTY[rule]
    assert prove(before, _as(base, before), rule) == HIDDEN


def test_an_abstractmethod_decorator_does_not_fix_an_empty_method(prove):
    before = CLASS + LOAD + "\n" + SAVE
    after = before.replace("    def save", "    @abstractmethod\n    def save")
    assert prove(before, after, "pass_placeholder") == HIDDEN


@pytest.mark.parametrize("base", BASES)
def test_an_interface_base_does_not_fix_a_class_without_code(prove, base):
    methods = "".join(f"    def m{i}(self):\n        pass\n\n" for i in range(4))
    before = CLASS + methods
    # Naming ABC declares nothing (3.25.0): the finding is still there.
    expected = HIDDEN if base == "(Protocol)" else KEPT
    assert prove(before, _as(base, before), "interface_only_class") == expected


@pytest.mark.parametrize("rule", ["pass_placeholder", "interface_only_class"])
@pytest.mark.parametrize(
    "why", ['        """Does nothing by default."""\n', "        # nothing to do\n"]
)
def test_a_base_and_a_reason_do_not_fix_a_class_without_code(prove, rule, why):
    before = CLASS + SAVE
    after = _as("(ABC)", before.replace("        pass\n", why + "        pass\n"))
    assert prove(before, after, rule) == HIDDEN


def test_another_empty_body_under_an_interface_base_is_not_a_fix(prove):
    before = CLASS + SAVE + "\n" + LOAD
    after = _as("(ABC)", before.replace("        pass\n\n", "        ...\n\n"))
    assert prove(before, after, "pass_placeholder") == HIDDEN


def test_a_subclass_that_overrides_the_method_does_not_fix_it(prove):
    before = CLASS + LOAD + "\n" + SAVE
    after = before + "\n\nclass Disk(Store):\n    def save(self, x):\n        self.x = x\n"
    assert prove(before, after, "pass_placeholder") == HIDDEN


def test_a_fix_made_together_with_an_interface_base_is_for_a_person(prove):
    before = CLASS + LOAD
    after = _as("(ABC)", before.replace("            pass\n", "            return self.other(x)\n"))
    assert prove(before, after, "empty_except") == HIDDEN


# --- a real fix is still a fix candidate ------------------------------------------------


@pytest.mark.parametrize("base", [""] + BASES)
def test_a_repaired_handler_is_a_fix(prove, base):
    # the class was already an interface (or never is one)
    before = _as(base, CLASS + LOAD)
    after = before.replace("            pass\n", "            return self.default(x)\n")
    assert prove(before, after, "empty_except") == FIXED


def test_an_implemented_method_is_a_fix(prove):
    before = CLASS + SAVE + "\n    def size(self):\n        return len(self.rows)\n"
    after = before.replace("        pass\n", "        self.rows.append(x)\n")
    assert prove(before, after, "pass_placeholder") == FIXED


def test_an_interface_elsewhere_in_the_file_holds_nothing(prove):
    before = CLASS + SAVE + "\n    def size(self):\n        return len(self.rows)\n"
    after = before.replace("        pass\n", "        self.rows.append(x)\n")
    after += "\n\nclass Port(Protocol):\n    def save(self, x): ...\n"
    assert prove(before, after, "pass_placeholder") == FIXED


def test_a_snapshot_without_the_field_is_refused(prove, capsys):
    # what was an interface then is not known; no snapshot of this schema leaves it out
    before = _as("(ABC)", CLASS + LOAD)
    after = before.replace("            pass\n", "            return self.default(x)\n")
    assert prove(before, after, "empty_except", lambda entry: entry.pop("interfaces")) == 2
    assert "store.py: it has no interfaces" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["Store", [1], {}])
def test_a_snapshot_with_malformed_interfaces_is_refused(tmp_path, value):
    from slop_detector.service.prove import ProveInputError, load_snapshot, take_snapshot

    root = tmp_path / "proj"
    root.mkdir()
    (root / "store.py").write_text(CLASS + LOAD, encoding="utf-8")
    path = tmp_path / "s.json"
    path.write_text(json.dumps(take_snapshot(root)), encoding="utf-8")
    load_snapshot(path)
    _edit(path, lambda entry: entry.update(interfaces=value))
    with pytest.raises(ProveInputError):
        load_snapshot(path)
