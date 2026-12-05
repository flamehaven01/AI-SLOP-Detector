"""MCP configuration integrity: one resolved config per request, across six tools."""

from __future__ import annotations

import json

import pytest

from slop_detector.history import measurement_provenance
from slop_detector.mcp.server import _call_tool
from slop_detector.service.scan import ScanService

TOOLS = (
    "slop_analyze_file",
    "slop_analyze_project",
    "slop_ai_report",
    "slop_work_order",
    "slop_snapshot",
    "slop_prove",
)


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = tmp_path / "root"
    project = root / "project"
    project.mkdir(parents=True)
    (project / "a.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    return root


def _write_config(path, value):
    path.write_text(f"weights:\n  ldr: {value}\n", encoding="utf-8")
    return path


def _arguments(tool, root):
    project = root / "project"
    if tool == "slop_analyze_file":
        return {"file_path": str(project / "a.py")}
    if tool in ("slop_ai_report", "slop_work_order"):
        return {"target": str(project)}
    args = {"project_path": str(project)}
    if tool == "slop_snapshot":
        args["output"] = str(root / "before.json")
    if tool == "slop_prove":
        args["before"] = str(root / "before.json")
    return args


@pytest.mark.parametrize("policy", ["default", "project", "explicit", "environment"])
def test_all_mcp_scans_consume_one_effective_config(root, monkeypatch, policy):
    project = root / "project"
    expected = None
    extra = {}
    if policy != "default":
        expected = _write_config(project / ".slopconfig.yaml", 0.2)
    if policy in ("explicit", "environment"):
        expected = _write_config(root / "explicit.yaml", 0.3)
        extra = {"config_path": "explicit.yaml"}
    if policy == "environment":
        expected = _write_config(root / "env.yaml", 0.4)
        monkeypatch.chdir(root)
        monkeypatch.setenv("SLOP_CONFIG", "env.yaml")

    original = ScanService.run
    observed = []

    def capture(self, request, *args, **kwargs):
        result = original(self, request, *args, **kwargs)
        observed.append((result.config_path_used, result.config))
        return result

    monkeypatch.setattr(ScanService, "run", capture)
    for tool in TOOLS:
        result = _call_tool(tool, dict(_arguments(tool, root), **extra), root)
        assert result["isError"] is False, result
    assert len(observed) == len(TOOLS)
    assert all(path == (str(expected.resolve()) if expected else None) for path, _ in observed)
    assert all(config.config == observed[0][1].config for _, config in observed)
    snapshot = json.loads((root / "before.json").read_text(encoding="utf-8"))
    assert (
        snapshot["measurement"]["fingerprint"]
        == measurement_provenance(observed[0][1], project).measurement_fingerprint
    )


@pytest.mark.parametrize("tool", TOOLS)
def test_discovered_config_symlink_outside_root_is_refused(root, tmp_path, tool):
    outside = _write_config(tmp_path / "outside.yaml", 0.2)
    if tool == "slop_prove":
        assert not _call_tool("slop_snapshot", _arguments("slop_snapshot", root), root)["isError"]
    try:
        (root / "project" / ".slopconfig.yaml").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    result = _call_tool(tool, _arguments(tool, root), root)
    assert result["isError"] and result["structuredContent"]["error"] == "outside_root"


def test_resolved_config_is_not_overridden_inside_scan(root, tmp_path, monkeypatch):
    selected = _write_config(root / "project" / ".slopconfig.yaml", 0.2)
    outside = _write_config(tmp_path / "other.yaml", 0.4)
    original = ScanService.run
    observed = []

    def late_environment(self, request, *args, **kwargs):
        monkeypatch.setenv("SLOP_CONFIG", str(outside))
        result = original(self, request, *args, **kwargs)
        observed.append(result.config.get_weights()["ldr"])
        return result

    monkeypatch.setattr(ScanService, "run", late_environment)
    result = _call_tool("slop_analyze_project", _arguments("slop_analyze_project", root), root)
    assert result["isError"] is False
    assert selected.exists()
    assert observed == [0.2]


def test_resolved_defaults_do_not_rediscover_config_in_snapshot(root, monkeypatch):
    original = ScanService.run
    observed = []

    def late_file(self, request, *args, **kwargs):
        _write_config(root / "project" / ".slopconfig.yaml", 0.2)
        result = original(self, request, *args, **kwargs)
        observed.append(result.config_path_used)
        return result

    monkeypatch.setattr(ScanService, "run", late_file)
    result = _call_tool("slop_snapshot", _arguments("slop_snapshot", root), root)
    assert result["isError"] is False
    assert observed == [None]


# Implementation controls: a config that cannot be used is an error on every tool, never
# a scan on defaults.


def _refused(tool, arguments, root):
    try:
        result = _call_tool(tool, arguments, root)
    except Exception as exc:  # the analysis tools raise the scan's config error
        return "config" in str(exc) or "not found" in str(exc)
    return result["isError"] and result["structuredContent"]["error"] == "config"


@pytest.mark.parametrize("tool", TOOLS)
def test_invalid_resolved_config_is_an_error_on_every_tool(root, tool):
    if tool == "slop_prove":
        assert not _call_tool("slop_snapshot", _arguments("slop_snapshot", root), root)["isError"]
    (root / "project" / ".slopconfig.yaml").write_text("weights:\n  ldr: abc\n", encoding="utf-8")
    assert _refused(tool, _arguments(tool, root), root)


@pytest.mark.parametrize("tool", TOOLS)
def test_missing_environment_config_is_an_error_on_every_tool(root, monkeypatch, tool):
    if tool == "slop_prove":
        assert not _call_tool("slop_snapshot", _arguments("slop_snapshot", root), root)["isError"]
    monkeypatch.chdir(root)
    monkeypatch.setenv("SLOP_CONFIG", "missing.yaml")
    assert _refused(tool, _arguments(tool, root), root)
