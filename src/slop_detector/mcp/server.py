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
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, overload

from slop_detector import __version__
from slop_detector.api.models import AgentFileResponse, AgentProjectResponse, AgentSurfaceManifest
from slop_detector.evidence_binding import evidence, import_context, scan_evidence
from slop_detector.mcp.contract import (
    OUTPUT_SCHEMAS,
    ToolFailureError,
    catalog_digest,
    failure,
    tool_hints,
)
from slop_detector.service.scan import ScanFailedError, ScanRequest, ScanService, WritePolicy

logger = logging.getLogger(__name__)

NEEDS_SDK = (
    "[!] the MCP server needs the official MCP SDK on Python 3.10+: "
    "pip install 'ai-slop-detector[mcp]'"
)
# `_meta` keys: of every answer built from a scan (evidence_binding), and of every answer
# of the server (the digest of the tools/list it serves).
EVIDENCE = "ai-slop-detector/evidence"
CATALOG = "ai-slop-detector/catalog"
# What an agent is told on connect (MCP instructions) and by slop_schema.
_LOOP = (
    "To review or fix code: call slop_ai_report with detail='summary' for the rules and "
    "one short row per finding, then with item_id for one finding's evidence and code "
    "(detail='items' gives a page of them); slop_work_order is every finding in one "
    "markdown document. Call slop_snapshot before any edit; fix; then call slop_prove "
    "with that snapshot. Its receipt is a candidate for a person to review, never an "
    "approval. slop_analyze_file and slop_analyze_project return metric snapshots "
    "without finding ids, not a work list."
)
_SNAPSHOT_NOTE = (
    " A metric snapshot without finding ids; to review or fix code use slop_ai_report "
    "(detail='summary' first) or slop_work_order."
)
_TOOLS = {
    "slop_schema": "Return the AI-SLOP Detector agent surface manifest: the tools and their order.",
    "slop_analyze_file": "Analyze a single file and return its structured snapshot."
    + _SNAPSHOT_NOTE,
    "slop_analyze_project": "Analyze a project and return its structured snapshot; "
    "detail='summary' leaves out the per-file bodies (one short row per file)." + _SNAPSHOT_NOTE,
    "slop_ai_report": (
        "Return the AI report ai-slop-report/1 (JSON Lines) of a file or project: a header "
        "with measurement state and the shared verify / forbid / prove rules, then one "
        "record per finding or hollow review candidate bound to its file's SHA-256. "
        "For less at a time: detail='summary' (the header and one short row per item), "
        "detail='items' with offset and limit (a page of records), or item_id (one record "
        "with its code)."
    ),
    "slop_work_order": (
        "Return the markdown work order of a file or project (mode auditor: read-only, "
        "evidence excerpts; agent: locators and the preconditions to fix)."
    ),
    "slop_snapshot": (
        "Before a fix: record the project's state (ai-slop-proof-snapshot/2) in `output`. "
        "With `config_path` it scans with that file (SLOP_CONFIG still wins); pass the same "
        "one to slop_prove."
    ),
    "slop_prove": (
        "After a fix: re-scan read-only and compare with the snapshot. The receipt says "
        "REVIEWABLE (a candidate for a person to review, never an approval) or HOLD with "
        "the reasons: a suppression, a deleted function, a changed measurement, new "
        "findings, a changed test file and more; `reason_meanings` explains each reason. "
        "`origins` counts the fix candidates the original file in git confirms (CONFIRMED) and "
        "those it could not be looked up for (NOT_CHECKED: not verified, so "
        "name them and leave them to a person). A call that succeeds is not an acceptance: read "
        "`acceptance` and the state of each item. "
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


def _tool_result(
    payload: Dict[str, Any],
    is_error: bool = False,
    bound: Optional[Dict[str, Any]] = None,
    compact: bool = False,
) -> Dict[str, Any]:
    """`payload` as text and structuredContent; `bound`: the evidence it was computed from."""
    form: Dict[str, Any] = {"separators": (",", ":")} if compact else {"indent": 2}
    answer: Dict[str, Any] = {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, **form)}],
        "structuredContent": payload,
        "isError": is_error,
    }
    return _bound(answer, bound) if bound is not None else answer


def _bound(answer: Dict[str, Any], bound: Dict[str, Any]) -> Dict[str, Any]:
    return dict(answer, _meta={EVIDENCE: bound})


def _scan(target: Path, mode: str, config_path: Optional[str]) -> Any:
    """The ScanOutcome of a read-only scan with the request's resolved config: nothing
    written, no history.

    A failure is a ScanFailedError.
    """
    request = ScanRequest(
        target=target,
        mode=mode,
        config_path=Path(config_path) if config_path else None,
        config_resolved=True,
        writes=WritePolicy.READ_ONLY,
    )
    return ScanService().run(request)


def _analyze_file(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    file_path = _inside(arguments["file_path"], root)
    if not file_path.exists():
        raise ToolFailureError(
            "file_not_found", f"{file_path} does not exist", file_path=str(file_path)
        )
    if file_path.is_dir():
        raise ToolFailureError(
            "invalid_argument",
            f"file_path: {file_path} is a folder; slop_analyze_project reads one",
            file_path=str(file_path),
        )
    outcome = _scan(file_path, "python_file", arguments.get("config_path"))
    return _tool_result(
        AgentFileResponse.from_result(outcome.result).model_dump(), bound=scan_evidence(outcome)
    )


def _no_project(path: Path) -> ToolFailureError:
    return ToolFailureError(
        "project_not_found", f"{path} is not an existing folder", project_path=str(path)
    )


def _no_target(path: Path) -> ToolFailureError:
    return ToolFailureError("target_not_found", f"{path} does not exist", target=str(path))


def _analyze_project(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    from slop_detector.mcp import tiers

    project_path = _inside(arguments["project_path"], root)
    tiers.check_project_selection(arguments)
    if not project_path.exists():
        raise _no_project(project_path)
    outcome = _scan(project_path, "project", arguments.get("config_path"))
    snapshot = AgentProjectResponse.from_result(outcome.result).model_dump()
    if arguments.get("detail") is None:
        return _tool_result(snapshot, bound=scan_evidence(outcome))
    return _tool_result(
        tiers.project_summary(snapshot, outcome.result), bound=scan_evidence(outcome), compact=True
    )


def _scan_target(target: Path, mode: str, arguments: Dict[str, Any]) -> Any:
    try:
        return _scan(target, mode, arguments.get("config_path"))
    except ScanFailedError as exc:
        if exc.kind != "unsupported_language":
            raise
        raise ToolFailureError(
            exc.kind, exc.message, target=str(target), detail=exc.detail
        ) from None


def _ai_report(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    """The validated AI report: JSON Lines as text, the records as structuredContent; or
    the part of it that `detail` or `item_id` selects (tiers)."""
    from slop_detector.ai_report import render_ai_report
    from slop_detector.mcp import tiers

    target = _inside(arguments["target"], root)
    tiers.check_report_selection(arguments)
    detail, item_id = arguments.get("detail"), arguments.get("item_id")
    selected = detail is not None or item_id is not None
    if not target.exists():
        raise _no_target(target)
    mode = "project" if target.is_dir() else "python_file"
    outcome = _scan_target(target, mode, arguments)
    text = render_ai_report(outcome.result, None if selected else arguments.get("limit"))
    records = [json.loads(line) for line in text.splitlines()]
    bound = scan_evidence(outcome)
    if not selected:
        full = {
            "content": [{"type": "text", "text": text}],
            "structuredContent": {"schema": records[0]["schema"], "records": records},
            "isError": False,
        }
        return _bound(full, bound)
    if item_id is not None:
        part = tiers.one_item(records, item_id, target if mode == "project" else target.parent)
    elif detail == "summary":
        part = tiers.report_summary(records, outcome.result)
    else:
        part = tiers.report_page(records, arguments.get("offset"), arguments.get("limit"))
    return _tool_result(part, bound=bound, compact=True)


def _work_order(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    """The markdown work order as text (the same document as `scan --format ai-md`)."""
    from slop_detector.ai_report_md import render_ai_report_md

    target = _inside(arguments["target"], root)
    mode = arguments.get("mode") or "auditor"
    if not target.exists():
        raise _no_target(target)
    if mode not in ("auditor", "agent"):
        raise ToolFailureError("unknown_mode", f"unknown work-order mode {mode!r}", mode=mode)
    kind = "project" if target.is_dir() else "python_file"
    outcome = _scan_target(target, kind, arguments)
    text = render_ai_report_md(outcome.result, mode=mode)
    # Text only: a client that shows structuredContent instead of the text would drop the document.
    answer = {"content": [{"type": "text", "text": text}], "isError": False}
    return _bound(answer, scan_evidence(outcome))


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


def _refused(message: str) -> ToolFailureError:
    return ToolFailureError("output_refused", message, detail=message)


def _check_output(output: Path, before: Optional[Path] = None) -> None:
    from slop_detector.service.prove import ProveInputError, check_output

    if output.is_dir() or not output.parent.is_dir():
        raise _refused(f"{output} is a folder, or its folder does not exist")
    try:
        check_output(output, before)
    except ProveInputError as exc:
        raise _refused(str(exc)) from None


def _write(output: Path, body: Dict[str, Any]) -> None:
    try:
        output.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        raise _refused(f"{output} could not be written: {exc.strerror}") from None


def _snapshot(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    from slop_detector.service.prove import scan_snapshot

    project = _inside(arguments["project_path"], root)
    output = _inside(arguments["output"], root)
    if not project.is_dir():
        raise _no_project(project)
    _check_output(output)
    snap, result = scan_snapshot(project, _config(arguments), config_resolved=True)
    _write(output, snap)
    return _tool_result(
        {"output": str(output), "self_digest": snap["self_digest"], "items": len(snap["items"])},
        bound=_snapshot_evidence(snap, result),
    )


def _prove(arguments: Dict[str, Any], root: Optional[Path]) -> Dict[str, Any]:
    from slop_detector.service.prove import prove_scan

    project = _inside(arguments["project_path"], root)
    before = _inside(arguments["before"], root)
    decisions = _inside(arguments.get("decisions"), root)
    output = _inside(arguments.get("output"), root)
    if not project.is_dir():
        raise _no_project(project)
    if output is not None:
        _check_output(output, before)
    receipt, after, result = prove_scan(
        project, before, decisions, _config(arguments), config_resolved=True
    )
    if output is not None:
        _write(output, receipt)
    return _tool_result(receipt, bound=_snapshot_evidence(after, result))


def _snapshot_evidence(snap: Dict[str, Any], result: Any) -> Dict[str, Any]:
    from slop_detector.service.prove import inventory_files

    fingerprint = snap["measurement"]["fingerprint"]
    return evidence(inventory_files(snap), fingerprint, import_context(result.file_results))


_HANDLERS = {
    "slop_analyze_file": ("file_path", _analyze_file),
    "slop_analyze_project": ("project_path", _analyze_project),
    "slop_ai_report": ("target", _ai_report),
    "slop_work_order": ("target", _work_order),
    "slop_snapshot": ("project_path", _snapshot),
    "slop_prove": ("project_path", _prove),
}


def _failure_of(exc: Exception, root: Optional[Path]) -> Optional[Dict[str, Any]]:
    """The failure a known exception stands for; None for one nobody expected."""
    from slop_detector.ai_report import AiReportInvalidError
    from slop_detector.mcp.tiers import ItemNotFoundError, SelectionError
    from slop_detector.service.prove import ProveInputError

    text = str(exc)
    if isinstance(exc, ToolFailureError):
        return failure(exc.code, text, **exc.context)
    if isinstance(exc, _OutsideRootError):
        return failure("outside_root", f"{text} is outside {root}", path=text, root=str(root))
    if isinstance(exc, SelectionError):
        return failure("invalid_argument", text)
    if isinstance(exc, ItemNotFoundError):
        return failure("item_not_found", f"no item {text} in this report", item_id=text)
    if isinstance(exc, ProveInputError):
        return failure("input_refused", text, detail=text)
    if isinstance(exc, AiReportInvalidError):
        return failure("ai_report_invalid", text, detail=text)
    if isinstance(exc, ScanFailedError):
        return failure(exc.kind, exc.message, detail=exc.detail)
    return None


def _call_tool(
    name: str, arguments: Optional[Dict[str, Any]], root: Optional[Path] = None
) -> Dict[str, Any]:
    arguments = arguments or {}
    if name == "slop_schema":
        return _tool_result(_surface_manifest().model_dump())
    if name not in _HANDLERS:
        unknown = failure("unknown_tool", f"no tool named {name!r}", tool_name=name)
        return _tool_result(unknown, is_error=True)
    required, handler = _HANDLERS[name]
    try:
        if required not in arguments:
            raise ToolFailureError("invalid_argument", f"{required}: a required argument")
        target = _inside(arguments[required], root)
        config = _effective_config(target, arguments.get("config_path"), root)
        # Every handler scans with exactly this file (or defaults): the one that was checked.
        arguments = dict(arguments, config_path=str(config) if config is not None else None)
        return handler(arguments, root)
    except Exception as exc:
        known = _failure_of(exc, root)
        if known is None:
            raise
        return _tool_result(known, is_error=True)


def _sdk_failure(name: str, exc: Exception, known: List[str]) -> Dict[str, Any]:
    """A failure the SDK found. The text of an unexpected exception goes to the server's
    log (stderr), not into the answer."""
    from pydantic import ValidationError

    cause = exc.__cause__
    if name not in known:
        return failure("unknown_tool", f"no tool named {name!r}", tool_name=name)
    if isinstance(cause, ValidationError):
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in cause.errors()]
        return failure("invalid_argument", "; ".join(problems))
    logger.error("tool %s failed", name, exc_info=cause)
    return failure("internal", f"{name} failed: {type(cause).__name__}")


def _build_server(root: Path) -> Any:
    """The SDK server: one tool per handler, each answering with _call_tool's result."""
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent, ToolAnnotations

    from slop_detector.analysis_cache import SessionAnalysisCache, session_cache_scope

    cache = SessionAnalysisCache()  # unchanged files are not analyzed again in this session

    def result(payload: Dict[str, Any]) -> CallToolResult:
        return CallToolResult(
            content=[TextContent(type="text", text=payload["content"][0]["text"])],
            structured_content=payload.get("structuredContent"),
            is_error=payload["isError"],
            _meta=payload.get("_meta"),
        )

    class Server(MCPServer):
        """MCPServer with the published output schemas, and its own failures (an unknown
        tool, rejected arguments, a crash) in the form of every other one."""

        async def list_tools(self):
            return [
                tool.model_copy(update={"output_schema": OUTPUT_SCHEMAS.get(tool.name)})
                for tool in await super().list_tools()
            ]

        async def call_tool(self, name, arguments, context=None):
            try:
                answered = await super().call_tool(name, arguments, context)
            except ToolError as exc:
                known = [tool.name for tool in await self.list_tools()]
                answered = result(_tool_result(_sdk_failure(name, exc, known), is_error=True))
            tools = [
                tool.model_dump(mode="json", by_alias=True, exclude_none=True)
                for tool in await self.list_tools()
            ]
            meta = dict(answered.meta or {}, **{CATALOG: catalog_digest(tools)})
            return answered.model_copy(update={"meta": meta})

    server = Server(name="ai-slop-detector", version=__version__, instructions=_LOOP)

    def answer(name: str, arguments: Dict[str, Any]) -> CallToolResult:
        with session_cache_scope(cache):
            given = {k: v for k, v in arguments.items() if v is not None}
            return result(_call_tool(name, given, root))

    def slop_schema():
        return answer("slop_schema", {})

    def slop_analyze_file(file_path: str, config_path: Optional[str] = None):
        return answer("slop_analyze_file", {"file_path": file_path, "config_path": config_path})

    def slop_analyze_project(
        project_path: str, config_path: Optional[str] = None, detail: Optional[str] = None
    ):
        return answer(
            "slop_analyze_project",
            {"project_path": project_path, "config_path": config_path, "detail": detail},
        )

    def slop_ai_report(
        target: str,
        config_path: Optional[str] = None,
        limit: Optional[int] = None,
        detail: Optional[str] = None,
        offset: Optional[int] = None,
        item_id: Optional[str] = None,
    ):
        return answer(
            "slop_ai_report",
            {
                "target": target,
                "config_path": config_path,
                "limit": limit,
                "detail": detail,
                "offset": offset,
                "item_id": item_id,
            },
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
            fn,
            name=fn.__name__,
            description=_TOOLS[fn.__name__],
            annotations=ToolAnnotations(**tool_hints(fn.__name__)),
            structured_output=False,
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
