"""The MCP server on the official SDK, driven by the official SDK client over stdio.

`slop-detector mcp` and `slop-mcp` start the same server (the [mcp] extra, Python
3.10+). Its tools call the services the CLI uses, so the snapshot -> fix -> prove
loop gives the same receipt over MCP as on the command line. Every path a tool
reads or writes must be inside the server's root (--root, default the working
directory). Without the SDK, or below Python 3.10, the server ends with an
explicit error.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import slop_detector
from tests.test_319_prove_loop import FILES, LOADER, _fix_loader, _run

REPO = Path(__file__).resolve().parents[1]
SRC = str(Path(slop_detector.__file__).resolve().parents[1])
SCRIPTS = Path(sys.executable).parent
HAS_SDK = sys.version_info >= (3, 10)
if HAS_SDK:
    try:
        from mcp import Client, StdioServerParameters
    except ImportError:  # pragma: no cover - the [mcp] extra is not installed
        HAS_SDK = False
needs_sdk = pytest.mark.skipif(
    not HAS_SDK, reason="the official MCP SDK needs Python 3.10+ and the [mcp] extra"
)

TOOLS = {
    "slop_schema",
    "slop_analyze_file",
    "slop_analyze_project",
    "slop_ai_report",
    "slop_work_order",
    "slop_snapshot",
    "slop_prove",
}


def _env(home: Path) -> dict:
    return dict(
        os.environ,
        HOME=str(home),
        USERPROFILE=str(home),
        PYTHONPATH=SRC,  # the server runs the code this test imported
        PYTHONIOENCODING="utf-8",
    )


def _entry(kind: str, root: Path) -> list:
    if kind == "cli":
        return [sys.executable, "-m", "slop_detector.cli", "mcp", "--root", str(root)]
    return [str(SCRIPTS / ("slop-mcp.exe" if os.name == "nt" else "slop-mcp")), "--root", str(root)]


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    proj = root / "proj"
    for rel, text in FILES.items():
        (proj / rel).parent.mkdir(parents=True, exist_ok=True)
        (proj / rel).write_text(text, encoding="utf-8")
    (tmp_path / "home").mkdir()
    return root


def _session(kind: str, root: Path, steps):
    """Start the server as its own process and run `steps(client)` over stdio."""
    command = _entry(kind, root)
    params = StdioServerParameters(
        command=command[0],
        args=command[1:],
        env=_env(root.parent / "home"),
        cwd=str(root.parent / "home"),
    )

    async def run():
        async with Client(
            params, read_timeout_seconds=float(os.environ.get("SLOP_MCP_TEST_TIMEOUT", "300"))
        ) as client:
            return await steps(client)

    return asyncio.run(run())


async def _call(client, name: str, arguments: dict):
    result = await client.call_tool(name, arguments)
    return result.is_error, result.structured_content, result.content[0].text


def _shown(answer) -> str:
    """What a client that prefers structuredContent over the text shows the agent."""
    _, structured, text = answer
    return text if structured is None else json.dumps(structured, ensure_ascii=False)


@needs_sdk
@pytest.mark.parametrize("kind", ["cli", "script"])
def test_b12_the_loop_runs_over_the_official_client(root, kind):
    proj = root / "proj"

    async def steps(client):
        listed = {t["name"] for t in (await client.list_tools()).model_dump()["tools"]}
        snap = await _call(
            client,
            "slop_snapshot",
            {"project_path": str(proj), "output": str(root / "before.json")},
        )
        _fix_loader(proj)
        receipt = await _call(
            client, "slop_prove", {"project_path": str(proj), "before": str(root / "before.json")}
        )
        report = await _call(client, "slop_ai_report", {"target": str(proj)})
        work = await _call(client, "slop_work_order", {"target": str(proj), "mode": "agent"})
        return listed, snap, receipt, report, work

    listed, snap, receipt, report, work = _session(kind, root, steps)
    assert TOOLS <= listed
    assert (
        snap[0] is False
        and snap[1]["self_digest"]
        == json.loads((root / "before.json").read_text(encoding="utf-8"))["self_digest"]
    )
    assert receipt[0] is False and receipt[1]["acceptance"] == "REVIEWABLE"
    assert [i["state"] for i in receipt[1]["items"] if (i["rule"], i["file"]) == LOADER] == [
        "FIXED_CANDIDATE"
    ]
    assert report[0] is False and report[1]["schema"] == "ai-slop-report/1"
    assert (
        work[0] is False
        and _shown(work).startswith("# AI-SLOP WORK ORDER")
        and "PRECONDITIONS" in _shown(work)
    )


@needs_sdk
def test_b12_cli_and_mcp_give_the_same_receipt(root, monkeypatch):
    proj = root / "proj"
    monkeypatch.setenv("HOME", str(root.parent / "home"))
    monkeypatch.setenv("USERPROFILE", str(root.parent / "home"))
    assert _run(["snapshot", str(proj), "-o", str(root / "before.json")]) == 0
    _fix_loader(proj)
    assert (
        _run(
            [
                "prove",
                str(proj),
                "--before",
                str(root / "before.json"),
                "-o",
                str(root / "cli.json"),
            ]
        )
        == 0
    )

    async def steps(client):
        return await _call(
            client, "slop_prove", {"project_path": str(proj), "before": str(root / "before.json")}
        )

    is_error, receipt, _ = _session("cli", root, steps)
    assert is_error is False
    assert receipt == json.loads((root / "cli.json").read_text(encoding="utf-8"))


@needs_sdk
def test_b12_paths_outside_the_root_are_refused(root, tmp_path):
    proj = root / "proj"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.py").write_text("def f():\n    pass\n", encoding="utf-8")

    async def steps(client):
        await _call(
            client,
            "slop_snapshot",
            {"project_path": str(proj), "output": str(root / "before.json")},
        )
        return [
            await _call(client, "slop_analyze_project", {"project_path": str(outside)}),
            await _call(
                client,
                "slop_snapshot",
                {"project_path": str(proj), "output": str(outside / "b.json")},
            ),
            await _call(
                client,
                "slop_prove",
                {"project_path": str(proj), "before": str(root / ".." / "outside" / "b.json")},
            ),
            await _call(
                client,
                "slop_ai_report",
                {"target": str(proj), "config_path": str(outside / "c.yaml")},
            ),
        ]

    for is_error, payload, _ in _session("cli", root, steps):
        assert is_error is True
        assert payload["error"] == "outside_root"
    assert not (outside / "b.json").exists()


@needs_sdk
def test_b12_a_project_config_linked_outside_the_root_is_refused(root, tmp_path):
    proj = root / "proj"
    outside = tmp_path / "outside.yaml"
    outside.write_text("patterns:\n  disabled:\n    - bare_except\n", encoding="utf-8")
    try:
        os.symlink(outside, proj / ".slopconfig.yaml")
    except OSError:
        pytest.skip("this system does not allow creating symbolic links")

    async def steps(client):
        return await _call(
            client,
            "slop_snapshot",
            {"project_path": str(proj), "output": str(root / "before.json")},
        )

    is_error, payload, _ = _session("cli", root, steps)
    assert is_error is True and payload["error"] == "outside_root"
    assert not (root / "before.json").exists()


def test_b12_without_the_sdk_the_server_says_so(tmp_path):
    """Python below 3.10 runs the real server; on 3.10+ the SDK import is blocked."""
    code = (
        "import sys; sys.modules['mcp'] = None; "
        "from slop_detector.cli import main; raise SystemExit(main(['mcp']))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=_env(tmp_path),
        timeout=120,
        stdin=subprocess.DEVNULL,
    )
    assert done.returncode == 2
    assert "[mcp]" in done.stderr
    assert done.stdout == ""


def test_b12_a_relative_config_path_is_read_where_it_was_checked(root, tmp_path, monkeypatch):
    """--root and the working directory differ: the config checked inside the root is the
    one read, not a file at the same relative path beside the working directory."""
    from slop_detector.mcp.server import _call_tool

    proj = root / "proj"
    (proj / "cfg.yaml").write_text("patterns:\n  disabled:\n    - bare_except\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "proj").mkdir(parents=True)
    (elsewhere / "proj" / "cfg.yaml").write_text(
        "patterns:\n  disabled:\n    - todo_comment\n", encoding="utf-8"
    )
    monkeypatch.chdir(elsewhere)
    result = _call_tool(
        "slop_ai_report", {"target": str(proj), "config_path": "proj/cfg.yaml"}, root.resolve()
    )
    rules = {r["rule"] for r in result["structuredContent"]["records"][1:]}
    assert "bare_except" not in rules and "todo_comment" in rules


def test_b12_the_snapshot_tool_never_overwrites_a_source_file(root):
    from slop_detector.mcp.server import _call_tool

    source = root / "proj" / "app" / "store.py"
    text = source.read_text(encoding="utf-8")
    result = _call_tool(
        "slop_snapshot", {"project_path": str(root / "proj"), "output": str(source)}, root.resolve()
    )
    assert result["isError"] is True and result["structuredContent"]["error"] == "output_refused"
    assert source.read_text(encoding="utf-8") == text


def _proved(root, **extra):
    from slop_detector.mcp.server import _call_tool

    proj = root / "proj"
    before = {"project_path": str(proj), "output": str(root / "before.json")}
    assert _call_tool("slop_snapshot", before, root.resolve())["isError"] is False
    _fix_loader(proj)
    arguments = dict({"project_path": str(proj), "before": str(root / "before.json")}, **extra)
    return _call_tool("slop_prove", arguments, root.resolve())


def test_b12_the_prove_tool_keeps_the_receipt_it_answered(root):
    result = _proved(root, output=str(root / "receipt.json"))
    assert result["isError"] is False
    saved = json.loads((root / "receipt.json").read_text(encoding="utf-8"))
    assert saved == result["structuredContent"]


def test_b12_the_prove_tool_never_overwrites_a_source_file(root):
    source = root / "proj" / "app" / "store.py"
    text = source.read_text(encoding="utf-8")
    result = _proved(root, output=str(source))
    assert result["isError"] is True and result["structuredContent"]["error"] == "output_refused"
    assert source.read_text(encoding="utf-8") == text


def test_b12_every_reason_in_a_receipt_is_explained_in_it(root):
    receipt = _proved(root)["structuredContent"]
    used = set(receipt["reasons"]) | {i["reason"] for i in receipt["items"]}
    assert used and set(receipt["reason_meanings"]) == used
    assert all(receipt["reason_meanings"][code].strip() for code in used)


@needs_sdk
def test_b12_the_server_tells_an_agent_the_loop(root):
    # 3.19 D2: the agent's first call was slop_schema, which listed snapshots and
    # hotspots but not the order work order -> snapshot -> fix -> prove; the
    # server sent no instructions, and the manifest said every tool answers with
    # structuredContent (the work order answers with text only).
    async def steps(client):
        tools = {
            t["name"]: t["description"] for t in (await client.list_tools()).model_dump()["tools"]
        }
        schema = await _call(client, "slop_schema", {})
        return client.instructions, tools, schema

    instructions, tools, schema = _session("cli", root, steps)
    order = [instructions.index(n) for n in ("slop_work_order", "slop_snapshot", "slop_prove")]
    assert order == sorted(order), instructions
    # 3.24: the short list and one item at a time come first; the work order is
    # every finding in one document.
    assert instructions.index("detail='summary'") < instructions.index("item_id")
    assert instructions.index("item_id") < instructions.index("slop_work_order")
    assert "slop_ai_report" in instructions
    manifest = _shown(schema)
    assert instructions in manifest  # the tool names alone are in the endpoint list

    assert "JSON text plus structuredContent" not in manifest
    for name in ("slop_analyze_file", "slop_analyze_project"):
        assert "slop_work_order" in tools[name], tools[name]
        assert "slop_ai_report" in tools[name], tools[name]
