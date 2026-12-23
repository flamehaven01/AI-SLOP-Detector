"""Smaller answers of the MCP tools: a summary, a page of items, one item with its code.

They select from the records of the full answer (ai_report.build_records) and never
compute an item of their own, so an id means the same in every tier. The text of a
selected answer is the same JSON as its structuredContent: a client may show either.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

PAGE_ITEMS = 20  # items of a page when `limit` is not given
_ROW = ("id", "rule", "severity", "file", "line")


class SelectionError(Exception):
    """A combination of detail, offset, limit and item_id that selects nothing."""


class ItemNotFoundError(Exception):
    pass


def check_report_selection(arguments: Dict[str, Any]) -> None:
    detail, item, offset, limit = (
        arguments.get(k) for k in ("detail", "item_id", "offset", "limit")
    )
    if detail not in (None, "summary", "items"):
        raise SelectionError(f"detail is 'summary' or 'items', not {detail!r}")
    if item is not None and (detail, offset, limit) != (None, None, None):
        raise SelectionError("item_id selects one item: give it without detail, offset or limit")
    if offset is not None and detail != "items":
        raise SelectionError("offset needs detail='items'")
    if detail == "items":
        _check_page(offset, limit)


def _check_page(offset: Optional[int], limit: Optional[int]) -> None:
    if (offset or 0) < 0 or (limit is not None and limit < 1):
        raise SelectionError("offset is 0 or more and limit is 1 or more")


def check_project_selection(arguments: Dict[str, Any]) -> None:
    if arguments.get("detail") not in (None, "summary"):
        raise SelectionError(f"detail is 'summary', not {arguments['detail']!r}")


def report_summary(records: List[Dict[str, Any]], result: Any) -> Dict[str, Any]:
    """The header, the project values (None for one file) and one short row per item."""
    project = None
    if hasattr(result, "project_path"):
        project = {
            key: getattr(result, key)
            for key in (
                "weighted_deficit_score",
                "avg_ldr",
                "ldr_low_density_share",
                "ldr_low_density_files",
            )
        }
    return {
        "schema": records[0]["schema"],
        "detail": "summary",
        "header": records[0],
        "project": project,
        "items": [{key: r[key] for key in _ROW} for r in records[1:]],
    }


def report_page(
    records: List[Dict[str, Any]], offset: Optional[int], limit: Optional[int]
) -> Dict[str, Any]:
    items, start = records[1:], offset or 0
    end = start + (limit or PAGE_ITEMS)
    return {
        "schema": records[0]["schema"],
        "detail": "items",
        "offset": start,
        "total": len(items),
        "next_offset": end if end < len(items) else None,
        "records": items[start:end],
    }


def one_item(records: List[Dict[str, Any]], item_id: str, root: Path) -> Dict[str, Any]:
    """The record and the code of its function; `code` is None when the file is no longer
    the one that was scanned (its SHA-256 differs) or cannot be read."""
    from slop_detector.ai_report_md import _code

    record = next((r for r in records[1:] if r["id"] == item_id), None)
    if record is None:
        raise ItemNotFoundError(item_id)
    try:
        data = (root / record["file"]).read_bytes()
    except OSError:
        data = b""
    same = hashlib.sha256(data).hexdigest() == record["source_sha256"]
    text = data.decode("utf-8-sig", errors="replace")
    return {
        "schema": records[0].get("schema"),
        "detail": "item",
        "record": record,
        "code": _code(text, record["line"], record["file"]) if same else None,
    }


def project_summary(snapshot: Dict[str, Any], result: Any) -> Dict[str, Any]:
    """The project snapshot without its per-file bodies: one short row per file."""
    from slop_detector.core_project import result_slop_score, result_total_lines
    from slop_detector.language_registry import all_file_results

    kept = {k: v for k, v in snapshot.items() if not k.endswith("file_results")}
    return {
        **kept,
        "detail": "summary",
        "files": [
            {
                "file": f.file_path,
                "status": getattr(f.status, "value", str(f.status)),
                "deficit_score": result_slop_score(f),
                "lines": result_total_lines(f),
            }
            for f in all_file_results(result)
        ],
    }
