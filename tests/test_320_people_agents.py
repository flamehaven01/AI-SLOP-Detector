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

from tests.test_319_prove_loop import (  # noqa: E402
    FILES,
    LOADER,
    STORE,
    _fix_loader,
    _prove,
    _snapshot,
)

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


# E3. slop_snapshot and slop_prove read only the project's own .slopconfig.yaml, so an
# agent could not prove a fix under the config the other tools scanned with. Both take
# `config_path` now, passed as ScanRequest.config_path (snapshot and prove alike, MCP
# and CLI `--config`). The precedence is the scan's: SLOP_CONFIG beats config_path,
# which beats the project's file. The MCP root boundary applies to the config a scan
# actually reads, SLOP_CONFIG included (resolved as Config resolves it, from the
# working directory).

NO_BARE = "patterns:\n  disabled:\n    - bare_except\n"
NO_TODO = "patterns:\n  disabled:\n    - todo_comment\n"


@pytest.fixture
def mcp_root(tmp_path, monkeypatch):
    """An MCP root holding the prove-loop project; HOME isolated, no SLOP_CONFIG."""
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    root = (tmp_path / "root").resolve()
    for rel, text in FILES.items():
        (root / "proj" / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / "proj" / rel).write_text(text, encoding="utf-8")
    return root


def _mcp(name, root, **arguments):
    from slop_detector.mcp.server import _call_tool

    return _call_tool(name, arguments, root)


def _snapshot_rules(path):
    return {r["rule"] for r in json.loads(path.read_text(encoding="utf-8"))["items"]}


def test_e3_snapshot_and_prove_scan_with_the_config_path(mcp_root):
    proj, cfg = mcp_root / "proj", mcp_root / "cfg.yaml"
    cfg.write_text(NO_BARE, encoding="utf-8")
    plain, with_cfg = mcp_root / "plain.json", mcp_root / "cfg.json"
    assert not _mcp("slop_snapshot", mcp_root, project_path=str(proj), output=str(plain))["isError"]
    answer = _mcp(
        "slop_snapshot",
        mcp_root,
        project_path=str(proj),
        output=str(with_cfg),
        config_path="cfg.yaml",
    )
    assert answer["isError"] is False
    assert LOADER[0] in _snapshot_rules(plain) and LOADER[0] not in _snapshot_rules(with_cfg)
    same = _mcp(
        "slop_prove", mcp_root, project_path=str(proj), before=str(with_cfg), config_path=str(cfg)
    )["structuredContent"]
    assert same["measurement_changes"] == []
    assert LOADER[0] not in {i["rule"] for i in same["items"]}
    mixed = _mcp(
        "slop_prove", mcp_root, project_path=str(proj), before=str(plain), config_path=str(cfg)
    )["structuredContent"]
    assert "configuration, detector or engine" in mixed["measurement_changes"]


def test_e3_the_cli_snapshot_takes_the_same_config(mcp_root):
    from tests.test_319_prove_loop import _run

    proj, cfg = mcp_root / "proj", mcp_root / "cfg.yaml"
    cfg.write_text(NO_BARE, encoding="utf-8")
    cli, mcp = mcp_root / "cli.json", mcp_root / "mcp.json"
    assert _run(["snapshot", str(proj), "--config", str(cfg), "-o", str(cli)]) == 0
    _mcp("slop_snapshot", mcp_root, project_path=str(proj), output=str(mcp), config_path=str(cfg))
    assert json.loads(cli.read_text(encoding="utf-8")) == json.loads(
        mcp.read_text(encoding="utf-8")
    )
    _fix_loader(proj)
    assert _run(
        ["prove", str(proj), "--before", str(cli), "--config", str(cfg), "-o", str(mcp)]
    ) in (
        0,
        1,
    )
    assert json.loads(mcp.read_text(encoding="utf-8"))["measurement_changes"] == []


def test_e3_slop_config_beats_config_path(mcp_root, monkeypatch):
    proj = mcp_root / "proj"
    (mcp_root / "no_bare.yaml").write_text(NO_BARE, encoding="utf-8")
    (mcp_root / "no_todo.yaml").write_text(NO_TODO, encoding="utf-8")
    monkeypatch.setenv("SLOP_CONFIG", str(mcp_root / "no_todo.yaml"))
    out = mcp_root / "snap.json"
    answer = _mcp(
        "slop_snapshot",
        mcp_root,
        project_path=str(proj),
        output=str(out),
        config_path=str(mcp_root / "no_bare.yaml"),
    )
    assert answer["isError"] is False
    rules = _snapshot_rules(out)
    assert LOADER[0] in rules and "todo_comment" not in rules


def test_e3_a_slop_config_outside_the_root_is_refused(mcp_root, tmp_path, monkeypatch):
    proj = mcp_root / "proj"
    outside = tmp_path / "outside.yaml"
    outside.write_text(NO_BARE, encoding="utf-8")
    out = mcp_root / "snap.json"
    assert not _mcp("slop_snapshot", mcp_root, project_path=str(proj), output=str(out))["isError"]
    monkeypatch.setenv("SLOP_CONFIG", str(outside))
    calls = {
        "slop_snapshot": {"project_path": str(proj), "output": str(mcp_root / "s2.json")},
        "slop_prove": {"project_path": str(proj), "before": str(out)},
        "slop_ai_report": {"target": str(proj)},
        "slop_analyze_project": {"project_path": str(proj)},
    }
    for name, arguments in calls.items():
        answer = _mcp(name, mcp_root, **arguments)
        assert answer["isError"] is True, name
        assert answer["structuredContent"]["error"] == "outside_root", name
    assert not (mcp_root / "s2.json").exists()


def test_e3_a_relative_slop_config_is_checked_where_it_is_read(mcp_root, tmp_path, monkeypatch):
    """Config reads a relative SLOP_CONFIG from the working directory: that file, outside
    the root, is refused even though the same name exists inside the root."""
    (mcp_root / "cfg.yaml").write_text(NO_TODO, encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "cfg.yaml").write_text(NO_BARE, encoding="utf-8")
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("SLOP_CONFIG", "cfg.yaml")
    answer = _mcp(
        "slop_snapshot",
        mcp_root,
        project_path=str(mcp_root / "proj"),
        output=str(mcp_root / "snap.json"),
    )
    assert answer["isError"] is True and answer["structuredContent"]["error"] == "outside_root"


def test_e3_the_sdk_tools_take_config_path(mcp_root):
    """Over the official client, the snapshot and prove tools accept config_path."""
    from tests.test_319_mcp import HAS_SDK, _call, _session

    if not HAS_SDK:
        pytest.skip("the official MCP SDK needs Python 3.10+ and the [mcp] extra")
    proj, cfg = mcp_root / "proj", mcp_root / "cfg.yaml"
    cfg.write_text(NO_BARE, encoding="utf-8")
    out = mcp_root / "snap.json"
    (mcp_root.parent / "home").mkdir(exist_ok=True)

    async def steps(client):
        snap = await _call(
            client,
            "slop_snapshot",
            {"project_path": str(proj), "output": str(out), "config_path": str(cfg)},
        )
        receipt = await _call(
            client,
            "slop_prove",
            {"project_path": str(proj), "before": str(out), "config_path": str(cfg)},
        )
        return snap, receipt

    snap, receipt = _session("cli", mcp_root, steps)
    assert snap[0] is False and LOADER[0] not in _snapshot_rules(out)
    assert receipt[0] is False and receipt[1]["measurement_changes"] == []
