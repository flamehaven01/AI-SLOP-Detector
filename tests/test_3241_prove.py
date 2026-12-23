"""3.24.1: a finding that was hidden or whose code was deleted is not a fix.

Each case runs the real commands on a small project: snapshot -> edit -> prove. The
positive controls repair the same code and must stay FIXED_CANDIDATE.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.cli import main

SWALLOW = "    try:\n        return load(x)\n    except OSError:\n        pass\n"
REPAIR = "    try:\n        return load(x)\n    except OSError:\n        return default(x)\n"
PLAIN = "def read(x):\n" + SWALLOW


def _inside(text, indent="    "):
    return "".join(indent + line if line.strip() else line for line in text.splitlines(True))


METHOD = "class Store:\n    def load(self, x):\n" + _inside(SWALLOW)
NESTED = "def outer():\n    def load(x):\n" + _inside(SWALLOW) + "    return load\n"
PROPERTY = (
    "class A:\n    @property\n    def v(self, x=1):\n"
    + _inside(SWALLOW)
    + "\n    @v.setter\n    def v(self, x):\n        self.x = x\n"
)
SETTER = (
    "class A:\n    @property\n    def v(self):\n        return self.x\n\n"
    "    @v.setter\n    def v(self, x):\n" + _inside(SWALLOW)
)
TWINS = "if FLAG:\n    def f(x):\n        return x\nelse:\n    def f(x):\n" + _inside(SWALLOW)
IGNORE = '@slop.ignore(reason="later")\n'


@pytest.fixture
def prove(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    root.mkdir()

    def run(before, after, encoding="utf-8"):
        (root / "a.py").write_text(before, encoding=encoding)
        snap, out = tmp_path / "s.json", tmp_path / "r.json"
        assert main(["snapshot", str(root), "-o", str(snap)]) == 0
        (root / "a.py").write_text(after, encoding=encoding)
        code = main(["prove", str(root), "--before", str(snap), "--format", "json", "-o", str(out)])
        receipt = json.loads(out.read_text(encoding="utf-8"))
        assert code == (0 if receipt["acceptance"] == "REVIEWABLE" else 1)
        (item,) = [i for i in receipt["items"] if i["rule"] == "empty_except"]
        return receipt["acceptance"], item["state"], item["reason"]

    return run


HIDDEN = ("HOLD", "HOLD", "suppressed")
FIXED = ("REVIEWABLE", "FIXED_CANDIDATE", "finding_gone")


@pytest.mark.parametrize(
    "comment",
    ["# slop-disable", "# slop-disable all", "# slop-disable empty_except"],
)
def test_a_block_comment_is_not_a_fix(prove, comment):
    assert prove(PLAIN, comment + "\n" + PLAIN) == HIDDEN


@pytest.mark.parametrize("rules", ["", " all", " empty_except"])
def test_a_next_line_comment_is_not_a_fix(prove, rules):
    hidden = PLAIN.replace(
        "    except OSError", f"    # slop-disable-next-line{rules}\n    except OSError"
    )
    assert prove(PLAIN, hidden) == HIDDEN


@pytest.mark.parametrize("source, name", [(METHOD, "load"), (NESTED, "load")])
def test_an_ignored_method_or_nested_function_is_not_a_fix(prove, source, name):
    line = f"    def {name}("
    assert prove(source, source.replace(line, "    " + IGNORE + line)) == HIDDEN


def test_a_suppressed_property_getter_is_not_a_fix(prove):
    hidden = PROPERTY.replace(
        "        except OSError",
        "        # slop-disable-next-line empty_except\n        except OSError",
    )
    assert prove(PROPERTY, hidden) == HIDDEN


@pytest.mark.parametrize("source", [PLAIN, METHOD, NESTED, PROPERTY, SETTER, TWINS])
def test_the_same_code_repaired_is_a_fix_candidate(prove, source):
    fixed = source.replace("pass\n", "return default(x)\n")
    assert prove(source, fixed) == FIXED


def test_a_deleted_setter_is_not_a_fix(prove):
    without = SETTER.split("\n    @v.setter")[0]
    assert prove(SETTER, without) == ("HOLD", "HOLD", "symbol_ambiguous")


def test_one_of_two_definitions_deleted_is_not_a_fix(prove):
    without = "if FLAG:\n    def f(x):\n        return x\n"
    assert prove(TWINS, without) == ("HOLD", "HOLD", "symbol_ambiguous")


def test_a_function_replaced_by_a_class_of_its_name_is_not_a_fix(prove):
    assert prove(PLAIN, "class read:\n    x = 1\n") == ("HOLD", "HOLD", "symbol_removed")


def test_a_finding_still_there_persists_when_another_definition_goes(prove):
    twins = "if FLAG:\n    def f(x):\n        return x\nelse:\n    def f(x):\n" + _inside(SWALLOW)
    kept = "def f(x):\n" + SWALLOW
    assert prove(twins, kept)[1] == "PERSISTS"


def test_a_file_with_a_byte_order_mark_can_be_fixed(prove):
    assert prove(PLAIN, "def read(x):\n" + REPAIR, encoding="utf-8-sig") == FIXED
