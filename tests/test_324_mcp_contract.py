"""The MCP tool contract: one form for every failure (R-9), and a catalog that says what
each tool returns and whether it writes.

A failure is `isError` with {error, message, hint, retryable}, as text and as
structuredContent, whoever found it: the tool, the scan, the path check, or the SDK
(a missing argument, a wrong type, an unknown tool), whose failures were plain text.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys

import pytest

if sys.version_info < (3, 10):
    pytest.skip("the MCP SDK needs Python 3.10+", allow_module_level=True)
pytest.importorskip("mcp.server.mcpserver")

from slop_detector.mcp import server as mcp_server  # noqa: E402
from slop_detector.service.scan import ScanFailedError, ScanService  # noqa: E402

ORDER = [
    "slop_schema",
    "slop_analyze_file",
    "slop_analyze_project",
    "slop_ai_report",
    "slop_work_order",
    "slop_snapshot",
    "slop_prove",
]
WRITES = {"slop_snapshot", "slop_prove"}
CATALOG = "ai-slop-detector/catalog"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("SLOP_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    root = tmp_path / "root"
    (root / "proj").mkdir(parents=True)
    (root / "proj/a.py").write_text("def later():\n    pass\n", encoding="utf-8")
    (root / "one.js").write_text("function f() { return 1; }\n", encoding="utf-8")
    (root / "bad.yaml").write_text("weights:\n  ldr: abc\n", encoding="utf-8")
    return root


@pytest.fixture
def call(root):
    server = mcp_server._build_server(root)
    return lambda tool, **arguments: asyncio.run(server.call_tool(tool, arguments))


def _catalog(root):
    return asyncio.run(mcp_server._build_server(root).list_tools())


PROJ, TARGET = {"project_path": "proj"}, {"target": "proj"}
FAILURES = {
    "no such tool": ("slop_nothing", {}, "unknown_tool"),
    "a missing argument": ("slop_ai_report", {}, "invalid_argument"),
    "a wrong type": ("slop_ai_report", dict(TARGET, limit="many"), "invalid_argument"),
    "an unknown detail": ("slop_ai_report", dict(TARGET, detail="x"), "invalid_argument"),
    "an unknown item": ("slop_ai_report", dict(TARGET, item_id="F0"), "item_not_found"),
    "an unknown mode": ("slop_work_order", dict(TARGET, mode="x"), "unknown_mode"),
    "outside the root": ("slop_work_order", {"target": "../.."}, "outside_root"),
    "no file": ("slop_analyze_file", {"file_path": "none.py"}, "file_not_found"),
    "no project": ("slop_analyze_project", {"project_path": "none"}, "project_not_found"),
    "no target": ("slop_work_order", {"target": "none"}, "target_not_found"),
    "a js file alone": ("slop_analyze_file", {"file_path": "one.js"}, "unsupported_language"),
    "a js file alone, report": ("slop_ai_report", {"target": "one.js"}, "unsupported_language"),
    "a bad config": ("slop_analyze_project", dict(PROJ, config_path="bad.yaml"), "config"),
    "a bad config, order": ("slop_work_order", dict(TARGET, config_path="bad.yaml"), "config"),
    "a bad config, snapshot": (
        "slop_snapshot",
        dict(PROJ, output="s.json", config_path="bad.yaml"),
        "config",
    ),
    "a source file as output": (
        "slop_snapshot",
        dict(PROJ, output="proj/a.py"),
        "output_refused",
    ),
    "no snapshot": ("slop_prove", dict(PROJ, before="none.json"), "input_refused"),
}


def _envelope(result):
    assert result.is_error is True
    body = result.structured_content
    assert json.loads(result.content[0].text) == body
    assert isinstance(body["message"], str) and body["message"]
    assert isinstance(body["hint"], str) and body["hint"]
    assert isinstance(body["retryable"], bool)
    return body


@pytest.mark.parametrize("case", sorted(FAILURES))
def test_every_failure_has_the_same_form(call, case):
    tool, arguments, code = FAILURES[case]
    body = _envelope(call(tool, **arguments))
    assert (body["error"], body["retryable"]) == (code, False)


def test_a_rejected_argument_is_named(call):
    assert "target" in _envelope(call("slop_ai_report"))["message"]
    assert "limit" in _envelope(call("slop_ai_report", target="proj", limit="many"))["message"]


def test_only_a_busy_scanner_is_worth_the_same_call_again(call, monkeypatch):
    def busy(self, request):
        raise ScanFailedError("busy", "another scan is running in this process", "request")

    monkeypatch.setattr(ScanService, "run", busy)
    for tool, arguments in (("slop_ai_report", TARGET), ("slop_analyze_project", PROJ)):
        body = _envelope(call(tool, **arguments))
        assert (body["error"], body["retryable"]) == ("busy", True)


def test_a_crash_has_the_form_too_and_does_not_show_its_text(call, monkeypatch):
    def crash(self, request):
        raise ZeroDivisionError("private detail")

    monkeypatch.setattr(ScanService, "run", crash)
    result = call("slop_ai_report", target="proj")
    assert _envelope(result)["error"] == "internal"
    assert "private detail" not in result.content[0].text


def test_the_catalog_has_one_order_and_says_what_writes(root):
    tools = _catalog(root)
    assert [t.name for t in tools] == ORDER
    for tool in tools:
        hints = tool.annotations
        assert hints.read_only_hint is (tool.name not in WRITES), tool.name
        # an older snapshot or receipt at `output` is replaced
        assert hints.destructive_hint is (tool.name in WRITES), tool.name
        assert hints.open_world_hint is False and hints.idempotent_hint is True


def test_every_answer_fits_the_schema_its_tool_publishes(root, call):
    from jsonschema import Draft202012Validator

    schemas = {t.name: t.output_schema for t in _catalog(root)}
    # its document is text only (a client that prefers structuredContent would drop it)
    assert [name for name, schema in schemas.items() if schema is None] == ["slop_work_order"]
    answers = [
        ("slop_schema", {}),
        ("slop_analyze_file", {"file_path": "proj/a.py"}),
        ("slop_analyze_project", PROJ),
        ("slop_analyze_project", dict(PROJ, detail="summary")),
        ("slop_ai_report", TARGET),
        ("slop_ai_report", dict(TARGET, detail="summary")),
        ("slop_ai_report", dict(TARGET, detail="items")),
        ("slop_snapshot", dict(PROJ, output="s.json")),
        ("slop_prove", dict(PROJ, before="s.json")),
    ]
    results = [(tool, call(tool, **arguments)) for tool, arguments in answers]
    assert not [tool for tool, result in results if result.is_error]
    results += [(tool, call(tool, **a)) for tool, a, _ in FAILURES.values() if schemas.get(tool)]
    for tool, result in results:
        Draft202012Validator(schemas[tool]).validate(result.structured_content)
    for name, schema in schemas.items():
        if schema is not None:
            assert schema["type"] == "object"
            assert not Draft202012Validator(schema).is_valid({}), name  # it says something


def test_every_answer_names_the_catalog_it_came_from(root, call):
    dumped = [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in _catalog(root)]
    text = json.dumps(dumped, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    want = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert call("slop_schema").meta[CATALOG] == want
    assert call("slop_analyze_project", project_path="proj").meta[CATALOG] == want
    assert call("slop_ai_report").meta[CATALOG] == want  # a failure too
