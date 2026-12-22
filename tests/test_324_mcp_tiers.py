"""MCP answers in tiers (R-8), each bound to the files it was computed from (R-10).

slop_ai_report answers with everything by default, as before. An agent can ask for less:
detail="summary" (the header, the project values and one short row per item),
detail="items" (a page of the records) or item_id (one record with its code).
slop_analyze_project takes detail="summary" (no per-file bodies).

Every answer built from a scan carries `_meta["ai-slop-detector/evidence"]`. Its
`generation` is a digest of the path and SHA-256 of every analyzed file, so anyone can
compute it again from the files, and two pages of one report can be told to be of one state.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys

import pytest

from slop_detector.mcp.server import _call_tool
from tests.test_319_prove_loop import FILES

EVIDENCE = "ai-slop-detector/evidence"
JS = "function go(a) {\n  console.log(a);\n  return a;\n}\n"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = tmp_path / "root"
    for rel, text in dict(FILES, **{"web/app.js": JS}).items():
        path = root / "proj" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _ok(root, tool, **arguments):
    answer = _call_tool(tool, arguments, root)
    assert answer["isError"] is False, answer
    return answer


def _report(root, **arguments):
    return _ok(root, "slop_ai_report", target="proj", **arguments)


def _items(root):
    """The item records of the full answer (E3)."""
    return _report(root)["structuredContent"]["records"][1:]


def _digest(root, files):
    """The generation as a reader computes it from the files on disk."""
    rows = [
        f"{rel}\0{hashlib.sha256((root / 'proj' / rel).read_bytes()).hexdigest()}\n"
        for rel in sorted(files)
    ]
    return hashlib.sha256("".join(rows).encode("utf-8")).hexdigest()


def _snapshot(root, name="before.json", **extra):
    answer = _ok(root, "slop_snapshot", project_path="proj", output=name, **extra)
    return answer, json.loads((root / name).read_text(encoding="utf-8"))


# --- R-8: the tiers agree -----------------------------------------------------------


def test_the_summary_names_every_item_of_the_full_report(root):
    full = _report(root)["structuredContent"]["records"]
    summary = _report(root, detail="summary")["structuredContent"]
    assert len(full) > 4  # the case intended: a header and several items, in two languages
    assert {r["file"].rsplit(".")[-1] for r in full[1:]} == {"py", "js"}
    keys = ("id", "rule", "severity", "file", "line")
    assert summary["items"] == [{k: r[k] for k in keys} for r in full[1:]]
    # the rules an agent works by are in the header, so the summary keeps all of it
    assert summary["header"] == full[0]
    assert summary["project"]["avg_ldr"] is not None
    assert "ldr_low_density_files" in summary["project"]


@pytest.mark.parametrize("size", [1, 2, 100])
def test_the_pages_add_up_to_the_full_report(root, size):
    seen, offset = [], 0
    while offset is not None:
        page = _report(root, detail="items", offset=offset, limit=size)["structuredContent"]
        assert page["offset"] == offset and 1 <= len(page["records"]) <= size
        assert page["total"] == len(_items(root))
        seen += page["records"]
        assert page["next_offset"] is None or page["next_offset"] > offset
        offset = page["next_offset"]
    assert seen == _items(root)


def test_a_page_past_the_end_is_empty_and_the_last(root):
    page = _report(root, detail="items", offset=999)["structuredContent"]
    assert (page["records"], page["next_offset"]) == ([], None)


def test_one_item_is_the_record_of_the_full_report_with_its_code(root):
    for record in _items(root):
        one = _report(root, item_id=record["id"])["structuredContent"]
        assert one["record"] == record
        code = (root / "proj" / record["file"]).read_text(encoding="utf-8").splitlines()
        assert any(code[record["line"] - 1] in line for line in one["code"])


def test_a_file_changed_after_the_scan_is_not_quoted(root):
    from slop_detector.mcp.tiers import one_item

    record = _items(root)[0]
    path = root / "proj" / record["file"]
    path.write_text("x = 1\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    assert one_item([{}, record], record["id"], root / "proj")["code"] is None


def test_an_unknown_item_is_an_error(root):
    answer = _call_tool("slop_ai_report", {"target": "proj", "item_id": "F000000000000"}, root)
    assert answer["isError"] is True
    assert answer["structuredContent"]["error"] == "item_not_found"


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("slop_ai_report", {"target": "proj", "detail": "everything"}),
        ("slop_ai_report", {"target": "proj", "detail": "items", "offset": -1}),
        ("slop_ai_report", {"target": "proj", "detail": "items", "limit": 0}),
        ("slop_ai_report", {"target": "proj", "offset": 2}),
        ("slop_ai_report", {"target": "proj", "detail": "summary", "item_id": "F0"}),
        ("slop_analyze_project", {"project_path": "proj", "detail": "items"}),
    ],
)
def test_a_selection_that_means_nothing_is_refused(root, tool, arguments):
    answer = _call_tool(tool, arguments, root)
    assert answer["isError"] is True
    assert answer["structuredContent"]["error"] == "invalid_argument"


def test_the_project_summary_has_the_values_and_no_bodies(root):
    full = _ok(root, "slop_analyze_project", project_path="proj")["structuredContent"]
    short = _ok(root, "slop_analyze_project", project_path="proj", detail="summary")
    data = short["structuredContent"]
    assert data["summary"] == full["summary"]
    assert not [k for k in data if k.endswith("file_results")]
    names = {f["file_path"] for k in full if k.endswith("file_results") for f in full[k]}
    assert {f["file"] for f in data["files"]} == names and len(names) == 4
    assert all(set(f) == {"file", "status", "deficit_score", "lines"} for f in data["files"])


def test_without_a_selection_the_answers_are_as_before(root):
    report = _report(root)
    assert set(report["structuredContent"]) == {"schema", "records"}
    lines = [json.loads(line) for line in report["content"][0]["text"].splitlines()]
    assert lines == report["structuredContent"]["records"]
    project = _ok(root, "slop_analyze_project", project_path="proj")
    assert json.loads(project["content"][0]["text"]) == project["structuredContent"]
    assert project["structuredContent"]["file_results"]


@pytest.mark.parametrize("arguments", [{"detail": "summary"}, {"detail": "items"}])
def test_a_client_that_reads_only_the_text_gets_the_same(root, arguments):
    answer = _report(root, **arguments)
    assert json.loads(answer["content"][0]["text"]) == answer["structuredContent"]


# --- R-10: the evidence binding ------------------------------------------------------

SCANS = {
    "slop_analyze_project": {"project_path": "proj"},
    "slop_ai_report": {"target": "proj"},
    "slop_work_order": {"target": "proj"},
    "slop_snapshot": {"project_path": "proj", "output": "other.json"},
    "slop_prove": {"project_path": "proj", "before": "before.json"},
}


@pytest.mark.parametrize("tool", sorted(SCANS))
def test_the_generation_can_be_computed_again_from_the_files(root, tool):
    _, snap = _snapshot(root)
    files = set(snap["inventory"])
    assert "web/app.js" in files and "app/loader.py" in files
    evidence = _ok(root, tool, **SCANS[tool])["_meta"][EVIDENCE]
    assert evidence["generation"] == _digest(root, files)
    assert evidence["files"] == len(files)
    assert evidence["version"] == snap["measurement"]["version"]
    assert evidence["engine"] == snap["measurement"]["engine"]
    assert evidence["measurement_fingerprint"] == snap["measurement"]["fingerprint"]


def test_a_single_file_is_bound_to_its_own_bytes(root):
    data = (root / "proj/app/loader.py").read_bytes()
    row = f"loader.py\0{hashlib.sha256(data).hexdigest()}\n"
    want = hashlib.sha256(row.encode("utf-8")).hexdigest()
    for tool, key in (("slop_analyze_file", "file_path"), ("slop_ai_report", "target")):
        evidence = _ok(root, tool, **{key: "proj/app/loader.py"})["_meta"][EVIDENCE]
        assert (evidence["generation"], evidence["files"]) == (want, 1)


@pytest.mark.parametrize("rel", ["app/store.py", "web/app.js"])
def test_an_edit_or_a_rename_is_another_generation(root, rel):
    def generation():
        return _report(root, detail="summary")["_meta"][EVIDENCE]["generation"]

    first = generation()
    assert generation() == first
    path = root / "proj" / rel
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    edited = generation()
    path.rename(path.with_name("renamed" + path.suffix))
    assert len({first, edited, generation()}) == 3


def test_another_configuration_is_the_same_files_measured_differently(root):
    (root / "other.yaml").write_text("weights:\n  ldr: 0.2\n", encoding="utf-8")
    plain = _report(root)["_meta"][EVIDENCE]
    other = _report(root, config_path="other.yaml")["_meta"][EVIDENCE]
    assert plain["generation"] == other["generation"]
    assert plain["measurement_fingerprint"] != other["measurement_fingerprint"]


def test_the_receipt_names_the_state_before_and_after(root):
    _, snap = _snapshot(root)
    files = set(snap["inventory"])
    before = _digest(root, files)
    path = root / "proj/app/loader.py"
    path.write_text(
        path.read_text(encoding="utf-8").replace("except:", "except OSError:"), encoding="utf-8"
    )
    answer = _ok(root, "slop_prove", project_path="proj", before="before.json")
    after = _digest(root, files)
    assert before != after
    assert answer["structuredContent"]["generations"] == {"before": before, "after": after}
    assert answer["_meta"][EVIDENCE]["generation"] == after


def test_the_sdk_server_passes_the_selection_and_the_evidence(root):
    if sys.version_info < (3, 10):
        pytest.skip("the MCP SDK needs Python 3.10+")
    pytest.importorskip("mcp.server.mcpserver")
    from slop_detector.mcp.server import _build_server

    server = _build_server(root)

    def call(tool, **arguments):
        return asyncio.run(server.call_tool(tool, arguments))

    records = _items(root)
    page = call("slop_ai_report", target="proj", detail="items", offset=1, limit=1)
    assert page.structured_content["records"] == records[1:2]
    one = call("slop_ai_report", target="proj", item_id=records[0]["id"])
    assert one.structured_content["record"] == records[0]
    short = call("slop_analyze_project", project_path="proj", detail="summary")
    assert "file_results" not in short.structured_content
    want = _report(root)["_meta"][EVIDENCE]
    assert [answer.meta[EVIDENCE] for answer in (page, one, short)] == [want] * 3
