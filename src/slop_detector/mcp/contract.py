"""What the MCP tools promise besides their answers: the one form of a failure, the shape
of each structured answer, and whether a tool writes.

A failure is `isError` with {error, message, hint, retryable} and the context a code had
before (a path, a mode, `detail`). `retryable` is true only when the same call can succeed
later with nothing changed.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Mapping

# Every error code and what to do about it.
HINTS = {
    "unknown_tool": "call slop_schema for the tools of this server",
    "invalid_argument": "correct the named argument; the tool's input schema lists them",
    "outside_root": "use a path inside `root`, or start the server with another --root",
    "file_not_found": "check the path; a relative path is read from the server's root",
    "project_not_found": "give an existing folder; a relative path is read from the server's root",
    "target_not_found": "check the path; a relative path is read from the server's root",
    "unsupported_language": "use slop_analyze_project on the file's folder",
    "unknown_mode": "mode is 'auditor' or 'agent'",
    "item_not_found": "the code changed or the id is of another target: "
    "call slop_ai_report with detail='summary' for the ids now",
    "output_refused": "give a new path, or the path of an earlier snapshot or receipt",
    "input_refused": "correct `before` or `decisions` as the message says; the snapshot is the "
    "one taken before the fix, and one taken after it cannot show a fix",
    "config": "correct the configuration file the message names",
    "ai_report_invalid": "a defect of the detector, not of the code: report it",
    "invalid_request": "correct the option the message names",
    "busy": "another scan is running in this server: make the same call again",
    "internal": "a defect of the detector, not of the code: report it",
}
RETRYABLE = frozenset({"busy"})


class ToolFailureError(Exception):
    """A failure of a tool, with its code (HINTS) and context."""

    def __init__(self, code: str, message: str, **context: Any) -> None:
        super().__init__(message)
        self.code = code
        self.context = context


def failure(code: str, message: str, **context: Any) -> Dict[str, Any]:
    return {
        "error": code,
        "message": message,
        "hint": HINTS[code],
        "retryable": code in RETRYABLE,
        **context,
    }


def _shape(**fields: str) -> Dict[str, Any]:
    """The output schema of an answer with these fields (name -> JSON type), or a failure."""
    return {
        "type": "object",
        "anyOf": [
            {
                "properties": {name: {"type": kind} for name, kind in fields.items()},
                "required": list(fields),
            },
            {"required": ["error", "message", "hint", "retryable"]},
        ],
    }


# slop_work_order has none: its document is text only.
OUTPUT_SCHEMAS = {
    "slop_schema": _shape(capabilities="array", endpoints="array", notes="array"),
    "slop_analyze_file": _shape(kind="string", file_path="string", status="string"),
    "slop_analyze_project": _shape(kind="string", project_path="string", summary="object"),
    "slop_ai_report": _shape(schema="string"),
    "slop_snapshot": _shape(output="string", self_digest="string", items="integer"),
    "slop_prove": _shape(schema="string", acceptance="string", reasons="array", items="array"),
}
# These write the file named by `output`, replacing an earlier snapshot or receipt there.
WRITES = frozenset({"slop_snapshot", "slop_prove"})


def tool_hints(name: str) -> Dict[str, Any]:
    return {
        "read_only_hint": name not in WRITES,
        "destructive_hint": name in WRITES,
        "idempotent_hint": True,
        "open_world_hint": False,
    }


def catalog_digest(tools: List[Mapping[str, Any]]) -> str:
    """The SHA-256 of tools/list as sent, in its order (canonical JSON)."""
    text = json.dumps(tools, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
