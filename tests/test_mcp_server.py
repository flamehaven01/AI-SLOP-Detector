"""Tests for the MCP tool surface (the handlers behind the SDK server).

The protocol itself (initialize, tools/list, stdio framing) is the official SDK's;
test_319_mcp.py drives the real server with the official client over stdio.
"""

from __future__ import annotations

from slop_detector.mcp.server import _TOOLS, _call_tool


def test_the_tool_surface_names_every_tool():
    assert set(_TOOLS) == {
        "slop_schema",
        "slop_analyze_file",
        "slop_analyze_project",
        "slop_ai_report",
        "slop_work_order",
        "slop_snapshot",
        "slop_prove",
    }
    endpoints = {e["path"] for e in _call_tool("slop_schema", {})["structuredContent"]["endpoints"]}
    assert endpoints == {f"tool:{name}" for name in _TOOLS}


def test_tools_call_analyze_file_returns_structured_content(tmp_path):
    file_path = tmp_path / "sample.py"
    file_path.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    result = _call_tool("slop_analyze_file", {"file_path": str(file_path)})

    assert result["isError"] is False
    assert result["structuredContent"]["kind"] == "agent_file_analysis"
    assert result["structuredContent"]["file_path"].endswith("sample.py")


def test_tools_call_analyze_project_returns_structured_content(tmp_path):
    project_path = tmp_path / "proj"
    project_path.mkdir()
    (project_path / "a.py").write_text("def a():\n    return 1\n", encoding="utf-8")

    result = _call_tool("slop_analyze_project", {"project_path": str(project_path)})

    assert result["isError"] is False
    assert result["structuredContent"]["kind"] == "agent_project_analysis"
    assert result["structuredContent"]["project_path"].endswith("proj")


def test_tools_call_unknown_tool_returns_error_result():
    result = _call_tool("unknown_tool", {})

    assert result["isError"] is True
    assert result["structuredContent"]["error"] == "unknown_tool"
