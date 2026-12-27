"""The shape of the snapshot file `slop-detector snapshot` writes.

3.23.1 found a 3.25 MB snapshot only by measuring the file: a full JS/TS name
table was stored for every file with findings, though `prove` reads only the
names holding a finding's line. A byte bound would differ per runner (the
snapshot records the environment), so this pins the shape instead: the keys of
the file and of each inventory entry, and which names are stored. A field
added to the snapshot fails here until someone states that `prove` reads it.
"""

from __future__ import annotations

import json

import pytest

from slop_detector.languages import js_analyzer

needs_js = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

# report() holds the finding; helper() holds none, so its name is not stored
WITH_FINDING = (
    'export function report(x) {\n  console.log("x", x);\n  return x;\n}\n\n'
    "export function helper(y) {\n  return y + 1;\n}\n"
)
NO_FINDING = "export function add(a, b) {\n  return a + b;\n}\n"
PY = "def add(a, b):\n    return a + b\n"

TOP_LEVEL = {
    "schema",
    "truncated",
    "items",
    "inventory",
    "excluded",
    "measurement",
    "environment",
    "tests",
    "suppressions",
    "self_digest",
}
ENTRY = {"sha256", "language", "measured", "semantic"}


@pytest.fixture
def written(tmp_path, monkeypatch):
    """The bytes the CLI writes for a project with one JS/TS finding."""
    from slop_detector.cli_prove import run

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    root = tmp_path / "proj"
    for rel, text in {"web/a.js": WITH_FINDING, "web/b.js": NO_FINDING, "app/c.py": PY}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "before.json"
    assert run("snapshot", [str(root), "-o", str(out)]) == 0
    return out.read_bytes()


@needs_js
def test_the_snapshot_file_has_only_the_keys_prove_reads(written):
    snapshot = json.loads(written)
    assert set(snapshot) == TOP_LEVEL
    inventory = snapshot["inventory"]
    assert set(inventory) == {"web/a.js", "web/b.js", "app/c.py"}
    assert [item["file"] for item in snapshot["items"]] == ["web/a.js"]  # the case intended
    # what did nothing already in the function of the finding (service.effect_check)
    assert set(inventory["web/a.js"]) == ENTRY | {"symbols", "idle", "silent", "held_by"}
    assert set(inventory["web/b.js"]) == ENTRY  # no finding: no names
    # the score of a Python file and what it is computed again from (service.score_check)
    assert set(inventory["app/c.py"]) == ENTRY | {"score"}
    metrics = {"value", "ldr", "inflation", "ddc"}
    assert set(inventory["app/c.py"]["score"]) == metrics | {"skipped", "uncounted"}
    assert set(snapshot["measurement"]) == {
        "fingerprint",
        "version",
        "engine",
        "channels",
        "weights",
    }


@needs_js
def test_only_the_name_holding_a_finding_is_written(written):
    symbols = json.loads(written)["inventory"]["web/a.js"]["symbols"]
    assert set(symbols) == {"report"}
    assert b"helper" not in written  # in the file the CLI writes, not only the dict
