"""Analysis cache for JS/TS files (3.22): a stored result is reused only when it is the
result the analyzer would compute now.

The key is the path string as analyzed (the result carries it), the file's size, mtime
and SHA-256, and an identity of everything else the result depends on: the config
fingerprint, the options the analyzer instance runs with (hollow_enabled is fixed when
the analyzer is created; a later config change does not reach it), the scan root (test
and benchmark paths are read below it), whether the tree-sitter parser ran and its
grammar versions, and the engine version. A hit is restored from JSON and must be
bound to the bytes read now.

Not stored: a result whose hollow channel is UNMEASURED (a parse error, or an analysis
defect that may not recur); one read back is not reused. A stored result carries the
SHA-256 of its JSON: a payload that no longer matches it (accidental damage; anyone who
can write the database can also rewrite the digest) is a miss, like an unreadable entry
or a failing database: the file is analyzed, never skipped. Read-only scans have no
cache (core.SlopDetector).
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Tuple

from slop_detector import analysis_cache
from slop_detector.languages import js_analyzer
from slop_detector.languages.js_analyzer import FunctionMetrics, JSFileAnalysis, JSIssue
from slop_detector.models import MaskedIssue
from slop_detector.project_resolution import current_scan_root
from slop_detector.semantic import SemanticFinding

logger = logging.getLogger(__name__)

LANGUAGE = "javascript"
# Bump with any change to what the JS/TS analyzer or its hollow channel returns.
JS_CACHE_VERSION = "js-cache-v1"
_GRAMMARS = ("tree-sitter", "tree-sitter-javascript", "tree-sitter-typescript")


@lru_cache(maxsize=1)
def _versions() -> str:
    """The installed parser versions (fixed for the process)."""
    from importlib import metadata

    found = []
    for name in _GRAMMARS:
        try:
            found.append(f"{name}={metadata.version(name)}")
        except metadata.PackageNotFoundError:  # not installed: part of the identity too
            found.append(f"{name}=-")
    return ",".join(found)


def engine_version() -> str:
    from slop_detector import __version__

    return f"{analysis_cache.CACHE_ENGINE_VERSION}|{JS_CACHE_VERSION}|{__version__}"


def identity(config: Any, analyzer: Any) -> str:
    root = current_scan_root()
    return "|".join(
        (
            analysis_cache.fingerprint_config(config.config),
            f"hollow:{analyzer.hollow_enabled}",
            f"root:{root.resolve().as_posix() if root is not None else '-'}",
            f"ast:{js_analyzer._TS_AVAILABLE}",
            _versions(),
        )
    )


def restore(payload: str) -> JSFileAnalysis:
    """A JSFileAnalysis from its to_dict() JSON (KeyError / TypeError / ValueError when
    the payload is not one)."""
    data: Dict[str, Any] = json.loads(payload)
    return JSFileAnalysis(
        file_path=data["file_path"],
        language=data["language"],
        total_lines=data["total_lines"],
        code_lines=data["code_lines"],
        comment_lines=data["comment_lines"],
        blank_lines=data["blank_lines"],
        ldr_equivalent=data["ldr_equivalent"],
        issues=[JSIssue(**item) for item in data["issues"]],
        console_log_count=data["console_log_count"],
        var_usage_count=data["var_usage_count"],
        any_type_count=data["any_type_count"],
        double_equals_count=data["double_equals_count"],
        empty_arrow_count=data["empty_arrow_count"],
        max_nesting_depth=data["max_nesting_depth"],
        masked_issues=[MaskedIssue(**item) for item in data["masked_issues"]],
        function_metrics=[FunctionMetrics(**item) for item in data["function_metrics"]],
        max_complexity=data["max_complexity"],
        god_function_count=data["god_function_count"],
        dead_code_count=data["dead_code_count"],
        ast_mode=data["ast_mode"],
        slop_score=data["slop_score"],
        status=data["status"],
        source_sha256=data["source_sha256"],
        content_origin=data["content_origin"],
        semantic_findings=[SemanticFinding(**item) for item in data["semantic_findings"]],
        semantic_coverage=data["semantic_coverage"],
    )


class PendingWrites:
    """Results to store, written in one transaction per FLUSH_ROWS: one commit costs a
    file sync (8.0 ms per one-row transaction against 0.52 ms per read, measured on the
    development machine, 2026-12-06), which a commit per file would add to every file
    of a first scan. Held rows bound the memory (one serialized result each)."""

    FLUSH_ROWS = 200

    def __init__(self, cache: Any) -> None:
        self.cache = cache
        self.rows: List[Tuple[Any, ...]] = []

    def add(self, row: Tuple[Any, ...]) -> None:
        self.rows.append(row)
        if len(self.rows) >= self.FLUSH_ROWS:
            self.flush()

    def flush(self) -> None:
        rows, self.rows = self.rows, []
        if not rows:
            return
        try:
            self.cache.put_languages(rows)
        except sqlite3.Error:
            logger.debug("JS/TS cache write failed (%d results)", len(rows), exc_info=True)


def analyze(
    cache: Any, analyzer: Any, file_path: str, config: Any, writes: PendingWrites
) -> JSFileAnalysis:
    """The analyzer's result for file_path, from the cache when it is the same result;
    a new result to store goes to `writes` (the caller flushes it)."""
    path = Path(file_path)
    try:
        stat = path.stat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return analyzer.analyze(file_path)  # the analyzer reports the read failure
    key = (
        LANGUAGE,
        file_path,
        stat.st_size,
        stat.st_mtime_ns,
        digest,
        identity(config, analyzer),
    )
    version = engine_version()
    try:
        stored = cache.get_language(*key, version)
    except sqlite3.Error:
        logger.debug("JS/TS cache read failed: %s", file_path, exc_info=True)
        stored = None
    if stored is not None:
        payload, payload_digest = stored
        if _sha256(payload) != payload_digest:
            logger.debug("JS/TS cache entry damaged: %s", file_path)
        else:
            try:
                cached = restore(payload)
            except (KeyError, TypeError, ValueError):
                logger.debug("JS/TS cache entry unreadable: %s", file_path)
            else:
                if cached.source_sha256 == digest and _reusable(cached):
                    return cached
    result = analyzer.analyze(file_path)
    if _reusable(result) and result.source_sha256 == digest:  # the bytes the key names
        payload = json.dumps(result.to_dict(), separators=(",", ":"))
        writes.add((*key, version, payload, _sha256(payload)))
    return result


def _reusable(result: JSFileAnalysis) -> bool:
    return result.semantic_coverage.get("state") != "UNMEASURED"


def _sha256(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
