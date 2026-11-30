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
