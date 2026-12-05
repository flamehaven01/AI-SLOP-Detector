"""MCP stdio server on the official MCP SDK (the [mcp] extra, Python 3.10+).

`slop-detector mcp [--root DIR]` and `slop-mcp [--root DIR]` start it. The tools
call the services the CLI uses (ScanService read-only, the AI report, the work
order, snapshot and prove), so an agent gets the same results over MCP as on the
command line. Every path a tool reads or writes must be inside the root (default:
the working directory); anything else is refused as `outside_root`. Without the
SDK, or below Python 3.10, the server ends with an explicit error (exit 2).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, overload

from slop_detector import __version__
from slop_detector.api.models import AgentFileResponse, AgentProjectResponse, AgentSurfaceManifest
from slop_detector.service.scan import ScanFailedError, ScanRequest, ScanService, WritePolicy

NEEDS_SDK = (
    "[!] the MCP server needs the official MCP SDK on Python 3.10+: "
    "pip install 'ai-slop-detector[mcp]'"
)
# What an agent is told on connect (MCP instructions) and by slop_schema.
_LOOP = (
    "To review or fix code: call slop_work_order for the findings with their evidence "
    "and rules; call slop_snapshot before any edit; fix; then call slop_prove with that "
    "snapshot. Its receipt is a candidate for a person to review, never an approval. "
    "slop_ai_report gives the same findings as JSON Lines records with their ids. "
    "slop_analyze_file and slop_analyze_project return metric snapshots without "
    "finding ids, not a work list."
)
_SNAPSHOT_NOTE = (
    " A metric snapshot without finding ids; to review or fix code use slop_work_order."
)
_TOOLS = {
    "slop_schema": "Return the AI-SLOP Detector agent surface manifest: the tools and their order.",
    "slop_analyze_file": "Analyze a single file and return its structured snapshot."
    + _SNAPSHOT_NOTE,
    "slop_analyze_project": "Analyze a project and return its structured snapshot."
    + _SNAPSHOT_NOTE,
    "slop_ai_report": (
        "Return the AI report ai-slop-report/1 (JSON Lines) of a file or project: a header "
        "with measurement state and the shared verify / forbid / prove rules, then one "
        "record per finding or hollow review candidate bound to its file's SHA-256."
    ),
    "slop_work_order": (
        "Return the markdown work order of a file or project (mode auditor: read-only, "
        "evidence excerpts; agent: locators and the preconditions to fix)."
    ),
    "slop_snapshot": (
        "Before a fix: record the project's state (ai-slop-proof-snapshot/1) in `output`. "
        "With `config_path` it scans with that file (SLOP_CONFIG still wins); pass the same "
        "one to slop_prove."
    ),
    "slop_prove": (
        "After a fix: re-scan read-only and compare with the snapshot. The receipt says "
        "REVIEWABLE (a candidate for a person to review, never an approval) or HOLD with "
        "the reasons: a suppression, a deleted function, a changed measurement, new "
        "findings, a changed test file and more; `reason_meanings` explains each reason. "
        "Tests are not run. With `output` the receipt is also kept in that file; "
        "`config_path` as for slop_snapshot."
    ),
}


class _OutsideRootError(Exception):
    pass


@overload
def _inside(raw: str, root: Optional[Path]) -> Path: ...


@overload
def _inside(raw: Optional[str], root: Optional[Path]) -> Optional[Path]: ...


def _inside(raw: Optional[str], root: Optional[Path]) -> Optional[Path]:
    """`raw` as a path; _OutsideRootError when it resolves (links included) outside `root`
    (None: no root, the tools called in-process)."""
    if raw is None:
        return None
    path = Path(raw)
    if root is not None:
        resolved = (path if path.is_absolute() else root / path).resolve()
        if resolved != root and root not in resolved.parents:
            raise _OutsideRootError(raw)
        return resolved
    return path


def _surface_manifest() -> AgentSurfaceManifest:
    return AgentSurfaceManifest(
        capabilities=[
            "work order",
            "AI report records with finding ids",
            "before / after fix verification (snapshot, prove)",
            "file and project metric snapshots",
        ],
        endpoints=[
            {"path": f"tool:{name}", "method": "CALL", "description": text}
            for name, text in _TOOLS.items()
        ],
        notes=[
            _LOOP,
            "slop_work_order answers with the document as text only; the other tools "
            "answer with JSON, as text and as structuredContent.",
        ],
    )


def _tool_result(payload: Dict[str, Any], is_error: bool = False) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def _scan(target: Path, mode: str, config_path: Optional[str]) -> Any:
    """Read-only scan with the request's resolved config: no analysis cache, no history.

    An unsupported language is raised as ScanFailedError; any other failure is
    raised with the underlying error's text.
    """
    request = ScanRequest(
        target=target,
        mode=mode,
        config_path=Path(config_path) if config_path else None,
        config_resolved=True,
        writes=WritePolicy.READ_ONLY,
    )
    try:
        return ScanService().run(request).result
    except ScanFailedError as exc:
        if exc.kind == "unsupported_language":
            raise
        raise RuntimeError(exc.detail) from None


def _analyze_file(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    file_path = _inside(arguments["file_path"], root)
    if not file_path.exists():
        return _tool_result({"error": "file_not_found", "file_path": str(file_path)}, is_error=True)
    try:
        result = _scan(file_path, "python_file", arguments.get("config_path"))
    except ScanFailedError as exc:
        return _tool_result(
            {
                "error": "unsupported_language",
                "file_path": str(file_path),
                "detail": exc.detail,
                "hint": "use slop_analyze_project on the file's folder",
            },
            is_error=True,
        )
    return _tool_result(AgentFileResponse.from_result(result).model_dump())


def _analyze_project(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    project_path = _inside(arguments["project_path"], root)
    if not project_path.exists():
        return _tool_result(
            {"error": "project_not_found", "project_path": str(project_path)}, is_error=True
        )
    result = _scan(project_path, "project", arguments.get("config_path"))
    return _tool_result(AgentProjectResponse.from_result(result).model_dump())


def _ai_report(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    """The validated AI report: JSON Lines as text, the records as structuredContent."""
    from slop_detector.ai_report import AiReportInvalidError, render_ai_report

    target = _inside(arguments["target"], root)
    if not target.exists():
        return _tool_result({"error": "target_not_found", "target": str(target)}, is_error=True)
    mode = "project" if target.is_dir() else "python_file"
    try:
        text = render_ai_report(
            _scan(target, mode, arguments.get("config_path")), arguments.get("limit")
        )
    except ScanFailedError as exc:
        return _tool_result(
            {"error": "unsupported_language", "target": str(target), "detail": exc.detail},
            is_error=True,
        )
    except AiReportInvalidError as exc:
        return _tool_result({"error": "ai_report_invalid", "detail": str(exc)}, is_error=True)
    records = [json.loads(line) for line in text.splitlines()]
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": {"schema": records[0]["schema"], "records": records},
        "isError": False,
    }


def _work_order(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    """The markdown work order as text (the same document as `scan --format ai-md`)."""
    from slop_detector.ai_report import AiReportInvalidError
    from slop_detector.ai_report_md import render_ai_report_md

    target = _inside(arguments["target"], root)
    mode = arguments.get("mode") or "auditor"
    if not target.exists():
        return _tool_result({"error": "target_not_found", "target": str(target)}, is_error=True)
    if mode not in ("auditor", "agent"):
        return _tool_result({"error": "unknown_mode", "mode": mode}, is_error=True)
    kind = "project" if target.is_dir() else "python_file"
    try:
        text = render_ai_report_md(_scan(target, kind, arguments.get("config_path")), mode=mode)
    except ScanFailedError as exc:
        return _tool_result(
            {"error": "unsupported_language", "target": str(target), "detail": exc.detail},
            is_error=True,
        )
    except AiReportInvalidError as exc:
        return _tool_result({"error": "ai_report_invalid", "detail": str(exc)}, is_error=True)
    # Text only: a client that shows structuredContent instead of the text would drop the document.
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _effective_config(
    target: Path, config_path: Optional[str], root: Optional[Path]
) -> Optional[Path]:
    """The one config every scan of a request reads (None: defaults), in the scan's order:
    SLOP_CONFIG (from the working dir), then `config_path`, then the project's
    .slopconfig.yaml (in the folder, or next to the file). Checked against the root with
    links resolved; the scan reads exactly this file (ScanRequest.config_resolved)."""
    from slop_detector.service.policy import resolve_config_path

    env = os.environ.get("SLOP_CONFIG")
    if env:
        return _inside(str(Path(env).resolve()), root)
    if config_path is not None:
        return _inside(config_path, root)
    found = resolve_config_path(target, target.is_dir(), None) if target.exists() else None
    return _inside(str(Path(found).resolve()), root) if found else None


def _config(arguments: Dict[str, Any]) -> Optional[Path]:
    raw = arguments.get("config_path")
    return Path(raw) if raw else None


def _snapshot(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    from slop_detector.service.prove import ProveInputError, check_output, take_snapshot

    project = _inside(arguments["project_path"], root)
    output = _inside(arguments["output"], root)
    if not project.is_dir():
        return _tool_result(
            {"error": "project_not_found", "project_path": str(project)}, is_error=True
        )
    try:
        check_output(output)
    except ProveInputError as exc:
        return _tool_result({"error": "output_refused", "detail": str(exc)}, is_error=True)
    try:
        snap = take_snapshot(project, _config(arguments), config_resolved=True)
    except ScanFailedError as exc:
        return _tool_result({"error": exc.kind, "detail": exc.detail}, is_error=True)
    output.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return _tool_result(
        {"output": str(output), "self_digest": snap["self_digest"], "items": len(snap["items"])}
    )


def _prove(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    from slop_detector.service.prove import ProveInputError, check_output, prove

    project = _inside(arguments["project_path"], root)
    before = _inside(arguments["before"], root)
    decisions = _inside(arguments.get("decisions"), root)
    output = _inside(arguments.get("output"), root)
    if not project.is_dir():
        return _tool_result(
            {"error": "project_not_found", "project_path": str(project)}, is_error=True
        )
    try:
        if output is not None:
            check_output(output)
    except ProveInputError as exc:
        return _tool_result({"error": "output_refused", "detail": str(exc)}, is_error=True)
    try:
        receipt = prove(project, before, decisions, _config(arguments), config_resolved=True)
    except ProveInputError as exc:
        return _tool_result({"error": "input_refused", "detail": str(exc)}, is_error=True)
    except ScanFailedError as exc:
        return _tool_result({"error": exc.kind, "detail": exc.detail}, is_error=True)
    if output is not None:
        output.write_text(
            json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return _tool_result(receipt)


_HANDLERS = {
    "slop_analyze_file": ("file_path", _analyze_file),
    "slop_analyze_project": ("project_path", _analyze_project),
    "slop_ai_report": ("target", _ai_report),
    "slop_work_order": ("target", _work_order),
    "slop_snapshot": ("project_path", _snapshot),
    "slop_prove": ("project_path", _prove),
}


def _call_tool(
    name: str, arguments: Optional[Dict[str, Any]], root: Optional[Path] = None
) -> Dict[str, Any]:
    arguments = arguments or {}
    if name == "slop_schema":
        return _tool_result(_surface_manifest().model_dump())
    if name not in _HANDLERS:
        return _tool_result({"error": "unknown_tool", "tool_name": name}, is_error=True)
    required, handler = _HANDLERS[name]
    if required not in arguments:
        return _tool_result({"error": f"missing_{required}"}, is_error=True)
    try:
        target = _inside(arguments[required], root)
        config = _effective_config(target, arguments.get("config_path"), root)
        # Every handler scans with exactly this file (or defaults): the one that was checked.
        arguments = dict(arguments, config_path=str(config) if config is not None else None)
        return handler(arguments, root)
    except _OutsideRootError as exc:
        return _tool_result(
            {"error": "outside_root", "path": str(exc), "root": str(root)}, is_error=True
        )


def _build_server(root: Path) -> Any:
    """The SDK server: one tool per handler, each answering with _call_tool's result."""
    from mcp.server.mcpserver import MCPServer
    from mcp.types import CallToolResult, TextContent

    server = MCPServer(name="ai-slop-detector", version=__version__, instructions=_LOOP)

    def answer(name: str, arguments: Dict[str, Any]) -> CallToolResult:
        payload = _call_tool(name, {k: v for k, v in arguments.items() if v is not None}, root)
        return CallToolResult(
            content=[TextContent(type="text", text=payload["content"][0]["text"])],
            structured_content=payload.get("structuredContent"),
            is_error=payload["isError"],
        )

    def slop_schema():
        return answer("slop_schema", {})

    def slop_analyze_file(file_path: str, config_path: Optional[str] = None):
        return answer("slop_analyze_file", {"file_path": file_path, "config_path": config_path})

    def slop_analyze_project(project_path: str, config_path: Optional[str] = None):
        return answer(
            "slop_analyze_project", {"project_path": project_path, "config_path": config_path}
        )

    def slop_ai_report(target: str, config_path: Optional[str] = None, limit: Optional[int] = None):
        return answer(
            "slop_ai_report", {"target": target, "config_path": config_path, "limit": limit}
        )

    def slop_work_order(target: str, mode: str = "auditor", config_path: Optional[str] = None):
        return answer(
            "slop_work_order", {"target": target, "mode": mode, "config_path": config_path}
        )

    def slop_snapshot(project_path: str, output: str, config_path: Optional[str] = None):
        return answer(
            "slop_snapshot",
            {"project_path": project_path, "output": output, "config_path": config_path},
        )

    def slop_prove(
        project_path: str,
        before: str,
        decisions: Optional[str] = None,
        output: Optional[str] = None,
        config_path: Optional[str] = None,
    ):
        return answer(
            "slop_prove",
            {
                "project_path": project_path,
                "before": before,
                "decisions": decisions,
                "output": output,
                "config_path": config_path,
            },
        )

    for fn in (
        slop_schema,
        slop_analyze_file,
        slop_analyze_project,
        slop_ai_report,
        slop_work_order,
        slop_snapshot,
        slop_prove,
    ):
        server.add_tool(
            fn, name=fn.__name__, description=_TOOLS[fn.__name__], structured_output=False
        )
    return server


def run_stdio_server(argv: Optional[list] = None) -> int:
    """Serve over stdio until the client closes it; exit 2 without the SDK."""
    parser = argparse.ArgumentParser(prog="slop-detector mcp")
    parser.add_argument("--root", default=".", help="every tool path must stay inside it")
    args = parser.parse_args(list(argv or []))
    if sys.version_info < (3, 10):
        print(NEEDS_SDK, file=sys.stderr)
        return 2
    try:
        server = _build_server(Path(args.root).resolve())
    except ImportError:
        print(NEEDS_SDK, file=sys.stderr)
        return 2
    server.run("stdio")
    return 0


def main() -> int:
    """Script entry point (`slop-mcp`)."""
    return run_stdio_server(sys.argv[1:])
