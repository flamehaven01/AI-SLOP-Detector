"""The docs say what the MCP server actually does on the specification's stdio framing.

The MCP specification's stdio transport is newline-delimited JSON. Before 3.19 the
server framed messages with a Content-Length header, so a client that followed the
specification got no reply, and the docs warned about it. This test starts the
real server as its own process, sends one newline-delimited `initialize`, and holds
the docs to the measured result. On an interpreter with the official SDK (the
[mcp] extra, Python 3.10+) the server must reply, and the docs must name the extra
and carry no warning. Without the SDK the server must end with an explicit error.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WARNING = "a client that follows the specification gets no reply"
DOCS = [
    "README.md",
    "claude-skills/slop-detector/SKILL.md",
    "docs/GUIDE.md",
    "docs/CLAUDE_CODE_SKILL.md",
    "docs/CLI_USAGE.md",
    "docs/AGENT_WORKFLOW.md",
    "npm-wrapper/README.md",
]


def _newline_initialize(tmp_path):
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "spec-client", "version": "0"},
        },
    }
    env = dict(os.environ, HOME=str(tmp_path), USERPROFILE=str(tmp_path))
    env["PYTHONPATH"] = str(REPO / "src")
    done = subprocess.run(
        [sys.executable, "-m", "slop_detector.cli", "mcp"],
        input=(json.dumps(request) + "\n").encode("utf-8"),
        capture_output=True,
        env=env,
        timeout=120,
    )
    return done


def _flat(rel: str) -> str:
    return " ".join((REPO / rel).read_text(encoding="utf-8").split())


def _has_sdk() -> bool:
    if sys.version_info < (3, 10):
        return False
    try:
        import mcp  # noqa: F401
    except ImportError:
        return False
    return True


def test_the_docs_match_the_server_on_newline_framing(tmp_path):
    done = _newline_initialize(tmp_path)
    if not _has_sdk():
        assert done.returncode == 2 and b"[mcp]" in done.stderr, done.stderr
        assert not done.stdout.strip()
        return
    assert (
        json.loads(done.stdout.splitlines()[0])["result"]["serverInfo"]["name"]
        == "ai-slop-detector"
    )
    for rel in DOCS:
        text = _flat(rel)
        assert WARNING not in text, f"{rel}: the server replies; remove the warning"
        assert "[mcp]" in text, f"{rel}: say that the server needs the [mcp] extra"
