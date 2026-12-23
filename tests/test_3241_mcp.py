"""3.24.1: what an MCP answer says it was computed from, and failures that name the cause."""

from __future__ import annotations

import asyncio
import json
import sys

import pytest

if sys.version_info < (3, 10):
    pytest.skip("the MCP SDK needs Python 3.10+", allow_module_level=True)
pytest.importorskip("mcp.server.mcpserver")

from slop_detector.mcp import server as mcp_server  # noqa: E402

EVIDENCE = "ai-slop-detector/evidence"
PYPROJECT = '[project]\nname = "demo"\nversion = "0.1"\ndependencies = [{}]\n'


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    root = tmp_path / "root"
    (root / "proj").mkdir(parents=True)
    (root / "proj/pyproject.toml").write_text(PYPROJECT.format('"nolib3241"'), encoding="utf-8")
    (root / "proj/a.py").write_text(
        "import nolib3241\n\n\ndef later():\n    return nolib3241.x\n", encoding="utf-8"
    )
    return root


@pytest.fixture
def call(root):
    server = mcp_server._build_server(root)

    def run(tool, **arguments):
        answer = asyncio.run(server.call_tool(tool, arguments))
        return answer.structured_content, (answer.meta or {}).get(EVIDENCE), answer.is_error

    return run


def _report(call):
    body, bound, error = call("slop_ai_report", target="proj", detail="summary")
    assert not error, body
    return {i["rule"] for i in body["items"]}, bound


def test_a_changed_dependency_declaration_is_another_context(call, root):
    rules, bound = _report(call)
    assert _report(call) == (rules, bound)
    (root / "proj/pyproject.toml").write_text(PYPROJECT.format(""), encoding="utf-8")
    changed, now = _report(call)
    assert changed != rules
    assert now["generation"] == bound["generation"]
    assert now["measurement_fingerprint"] == bound["measurement_fingerprint"]
    assert now["context"] != bound["context"]


def test_every_tool_that_scans_gives_the_same_context(call):
    _, bound = _report(call)
    answers = [
        call("slop_analyze_project", project_path="proj"),
        call("slop_snapshot", project_path="proj", output="s.json"),
        call("slop_prove", project_path="proj", before="s.json"),
    ]
    assert [a[1]["context"] for a in answers] == [bound["context"]] * 3


def _failure(call, tool, **arguments):
    body, _, error = call(tool, **arguments)
    assert error, body
    return body


@pytest.mark.parametrize("tool", ["slop_snapshot", "slop_prove"])
def test_an_output_in_no_folder_is_refused_before_the_scan(call, tool, monkeypatch):
    arguments = {"project_path": "proj"}
    if tool == "slop_prove":
        call("slop_snapshot", project_path="proj", output="s.json")
        arguments["before"] = "s.json"
    monkeypatch.setattr(mcp_server.ScanService, "run", lambda *_: pytest.fail("scanned"))
    body = _failure(call, tool, output="none/s.json", **arguments)
    assert body["error"] == "output_refused"
    assert "none" in body["message"]


def test_an_output_the_system_does_not_write_is_refused(root):
    with pytest.raises(mcp_server.ToolFailureError) as refused:
        mcp_server._write(root / "proj", {})  # a folder: write_text raises an OSError
    assert refused.value.code == "output_refused"


def test_a_folder_given_as_a_file_is_the_callers_to_correct(call):
    body = _failure(call, "slop_analyze_file", file_path="proj")
    assert body["error"] == "invalid_argument"
    assert "folder" in body["message"]


def test_a_refused_input_never_asks_for_a_new_snapshot_after_the_fix(call):
    body = _failure(call, "slop_prove", project_path="proj", before="none.json")
    assert body["error"] == "input_refused"
    assert "again" not in body["hint"]


def test_the_receipt_never_replaces_its_own_snapshot(call, root):
    call("slop_snapshot", project_path="proj", output="s.json")
    kept = (root / "s.json").read_bytes()
    body = _failure(call, "slop_prove", project_path="proj", before="s.json", output="./s.json")
    assert body["error"] == "output_refused"
    assert (root / "s.json").read_bytes() == kept
    json.loads(kept)


def test_an_unsupported_file_names_its_target(call, root):
    (root / "one.js").write_text("function f() { return 1; }\n", encoding="utf-8")
    body = _failure(call, "slop_ai_report", target="one.js")
    assert body["error"] == "unsupported_language"
    assert body["target"].endswith("one.js")
