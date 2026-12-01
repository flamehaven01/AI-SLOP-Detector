"""3.20 people and agents.

E1. A person reading report.md or report.html could not name the item a receipt
or a verify record speaks of: the reports had no ids. They now show the AI
report's own id of each item (ai_report.item_id, the one identity path), for the
same scope: a project scan names files from the project root, a single-file scan
from that file's folder, so the same finding has a different id in each.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from slop_detector.ai_report import render_ai_report
from slop_detector.core import SlopDetector
from slop_detector.renderer_html import generate_html_report
from slop_detector.renderer_markdown import generate_markdown_report

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo_project"
_ID = re.compile(r"\b[FC][0-9a-f]{12}\b")


def _records(result):
    lines = render_ai_report(result).splitlines()
    return [json.loads(line) for line in lines[1:]]


def test_e1_project_reports_show_the_ai_report_ids():
    result = SlopDetector(read_only=True).analyze_project(str(DEMO))
    ids = {r["id"] for r in _records(result)}
    assert ids
    assert set(_ID.findall(generate_markdown_report(result))) == ids
    assert set(_ID.findall(generate_html_report(result))) == ids


def test_e1_a_single_file_report_uses_that_scan_s_ids(tmp_path):
    source = tmp_path / "app.py"
    source.write_text(
        "def load(path, cache={}):\n    try:\n        return open(path).read()\n"
        "    except:\n        pass\n\n\ndef todo():\n    pass\n",
        encoding="utf-8",
    )
    result = SlopDetector(read_only=True).analyze_file(str(source))
    ids = {r["id"] for r in _records(result)}
    assert ids
    assert set(_ID.findall(generate_markdown_report(result))) == ids
    assert set(_ID.findall(generate_html_report(result))) == ids


def test_e1_each_markdown_finding_row_carries_its_own_id():
    result = SlopDetector(read_only=True).analyze_project(str(DEMO))
    by_place = {(r["file"], r["line"], r["rule"]): r["id"] for r in _records(result)}
    text = generate_markdown_report(result)
    rows = [line for line in text.splitlines() if line.startswith("| ") and _ID.search(line)]
    assert len(rows) == len(by_place)
    for (file, line, rule), fid in by_place.items():
        hits = [row for row in rows if fid in row]
        assert len(hits) == 1 and f"{file}:{line}" in hits[0] and f"`{rule}`" in hits[0], fid


def test_e1_the_work_order_names_items_by_the_same_ids():
    from slop_detector.ai_report_md import render_ai_report_md

    result = SlopDetector(read_only=True).analyze_project(str(DEMO))
    ids = {r["id"] for r in _records(result)}
    assert set(_ID.findall(render_ai_report_md(result, mode="agent"))) == ids


def test_e1_the_reports_render_without_reading_a_source_file(monkeypatch):
    result = SlopDetector(read_only=True).analyze_project(str(DEMO))

    def no_read(*_a, **_k):
        raise AssertionError("a report read a file while rendering")

    monkeypatch.setattr(Path, "read_text", no_read)
    monkeypatch.setattr(Path, "read_bytes", no_read)
    assert _ID.search(generate_html_report(result))
    assert _ID.search(generate_markdown_report(result))


# E2. A receipt lists every item of the snapshot; on a real project most of them
# PERSIST (77 of 79 in an agent run), so what the fix changed was hard to find. The
# receipt adds `changed`, derived from its own items: counts by state, the ids of
# the items that changed (every state but PERSISTS same_id: a finding that moved is
# listed), and the number of new findings (the sum of the new_items counts, not the
# number of semantic keys). The markdown receipt also names the measurement changes.
# Nothing else in the receipt changes; REVIEWABLE is still not an approval.

import pytest  # noqa: E402

from tests.test_319_prove_loop import FILES, LOADER, STORE, _prove, _snapshot  # noqa: E402

TWICE = (
    "\n\ndef twice(record):\n    try:\n        save(record)\n    except:\n        pass\n"
    "    try:\n        save(record)\n    except:\n        pass\n"
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    """The prove-loop project of tests/test_319_prove_loop.py, with an isolated HOME."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    root = tmp_path / "proj"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def _mixed_edit(root):
    """The loader's bare except moves (a statement before its try), store.py gains two
    bare excepts under one semantic key, and a new file changes the analyzed files."""
    loader = root / LOADER[1]
    text = loader.read_text(encoding="utf-8")
    loader.write_text(
        text.replace("def load(path):\n", "def load(path):\n    path = str(path)\n", 1),
        encoding="utf-8",
    )
    store = root / STORE[1]
    store.write_text(store.read_text(encoding="utf-8") + TWICE, encoding="utf-8")
    (root / "app" / "extra.py").write_text("VALUE = 1\n", encoding="utf-8")


def _mixed_receipt(root):
    before = _snapshot(root)
    _mixed_edit(root)
    return _prove(root, before)


def test_e2_the_receipt_summarizes_what_changed_from_its_own_items(project):
    receipt = _mixed_receipt(project)
    changed = receipt["changed"]
    states = [i["state"] for i in receipt["items"]]
    assert changed["counts"] == {s: states.count(s) for s in sorted(set(states))}
    moved = [i for i in receipt["items"] if i["reason"] == "moved"]
    assert [i["rule"] for i in moved] == [LOADER[0]]
    assert changed["ids"] == [
        i["id"] for i in receipt["items"] if (i["state"], i["reason"]) != ("PERSISTS", "same_id")
    ]
    assert moved[0]["id"] in changed["ids"]
    counts = [n["count"] for n in receipt["new_items"]]
    assert 2 in counts and len(counts) < sum(counts)
    assert changed["new_findings"] == sum(counts)


def test_e2_the_markdown_receipt_leads_with_the_changed_items(project):
    from slop_detector.cli_prove import _markdown

    receipt = _mixed_receipt(project)
    assert receipt["measurement_changes"] == ["analyzed files"]
    text = _markdown(receipt)
    head, _, full = text.partition("| id | state | reason | rule | file | symbol |")
    assert "changed items" in head
    assert f"new findings: {receipt['changed']['new_findings']}" in head
    assert "measurement changed: analyzed files" in head
    for fid in receipt["changed"]["ids"]:
        assert f"| {fid} |" in head, fid
    unchanged = [i["id"] for i in receipt["items"] if i["reason"] == "same_id"]
    assert unchanged and all(f"| {fid} |" not in head for fid in unchanged)
    assert all(f"| {i['id']} |" in full for i in receipt["items"])  # the full table stays
