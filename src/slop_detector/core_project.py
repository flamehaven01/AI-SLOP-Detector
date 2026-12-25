"""Project discovery, scope reporting, and result factories for ``core``."""

from __future__ import annotations

import fnmatch
import logging
import math
import os
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from slop_detector import language_registry as registry
from slop_detector.ast_index import source_lines
from slop_detector.config import Config
from slop_detector.diagnostic_bands import classify_deficit
from slop_detector.file_role import role_skips
from slop_detector.finding_summary import build_finding_summary
from slop_detector.models import FileAnalysis, ProjectAnalysis, SlopStatus
from slop_detector.path_boundary import entry_is_link, is_inside, walk_boundary
from slop_detector.path_facts import (
    DEFAULT_EXCLUDE_PARTS,
    default_exclusion_reason,
    path_facts,
    relative_to_root,
)
from slop_detector.rust_scan import discover_project_files

logger = logging.getLogger(__name__)

_COVERAGE_FILE_DETAIL_LIMIT = 200


def _supported_language(suffix: str) -> Optional[str]:
    """The analyzed language of a file extension (Python or a registered
    adapter), None when no analyzer reads it."""
    if suffix == ".py":
        return "python"
    adapter = registry.spec_for_suffix(suffix)
    return adapter.name if adapter else None


# Code-bearing files no analyzer reads (other languages, notebooks, proof
# sources, JS module variants the JS analyzer does not collect).
_UNSUPPORTED_SOURCE_EXTENSIONS = {
    ".c",
    ".cc",
    ".cjs",
    ".cpp",
    ".cs",
    ".dart",
    ".ex",
    ".exs",
    ".h",
    ".hs",
    ".ipynb",
    ".java",
    ".jl",
    ".kt",
    ".kts",
    ".lean",
    ".lua",
    ".mjs",
    ".php",
    ".pl",
    ".r",
    ".rb",
    ".scala",
    ".sh",
    ".sol",
    ".svelte",
    ".swift",
    ".vue",
    ".zig",
}


def _reported(language: Optional[str], suffix: str) -> bool:
    """Whether scan coverage reports a file: analyzed source, or unsupported source."""
    return language is not None or suffix in _UNSUPPORTED_SOURCE_EXTENSIONS


def ignore_reason(
    file_path: Path, patterns: List[str], root: Optional[Path] = None
) -> Optional[str]:
    """Return the exclusion source for a path, if any.

    With a root only the part of the path below it is matched: a directory
    above the root (the checkout living under `build/`) excludes nothing.
    """
    relative = relative_to_root(file_path, root) if root is not None else None
    below_root = relative if relative is not None else file_path
    default_reason = default_exclusion_reason(below_root.parts)
    if default_reason:
        return default_reason
    return _pattern_reason(str(below_root).replace("\\", "/"), patterns)


def _pattern_reason(normalized: str, patterns: List[str]) -> Optional[str]:
    """The first ignore pattern matching a root-relative POSIX path."""
    return _cached_pattern_reason(normalized, tuple(patterns))


@lru_cache(maxsize=65536)
def _cached_pattern_reason(normalized: str, patterns: Tuple[str, ...]) -> Optional[str]:
    # A pure function of its arguments; coverage and discovery ask about the
    # same file, so the answer is computed once.
    as_path = Path(normalized)
    for pattern in patterns:
        normalized_pattern = str(pattern).replace("\\", "/")
        if as_path.match(normalized_pattern):
            return f"pattern:{normalized_pattern}"
        if fnmatch.fnmatch(normalized, normalized_pattern):
            return f"pattern:{normalized_pattern}"
        if normalized_pattern.startswith("**/") and fnmatch.fnmatch(
            normalized, normalized_pattern[3:]
        ):
            return f"pattern:{normalized_pattern}"
    return None


@dataclass(frozen=True)
class WalkedFile:
    """A file below the scan root, with what the walk already knows about it."""

    path: Path
    relative: str  # root-relative POSIX path
    default_reason: Optional[str]  # default-excluded directory, if any

    def ignore_reason(self, patterns: List[str]) -> Optional[str]:
        """Same answer as ignore_reason(path, patterns, root) without re-deriving the path."""
        return self.default_reason or _pattern_reason(self.relative, patterns)


def walk_project(project_path: Path) -> List[WalkedFile]:
    """Every file below the root in one walk.

    The default exclusion of a directory is computed once per directory; a
    file's own name joins it only when the name is itself an excluded name.
    Directories are walked even when excluded, so exclusion counts stay whole.
    """
    walked: List[WalkedFile] = []
    # Depth-first, entries in name order (files of a directory before its
    # subdirectories); symlinked directories are not followed, and the
    # directory entry's own type answers is_dir/is_file without another stat.
    # A link (symlink or junction) whose real path leaves the scan root is
    # neither walked nor collected (path_boundary); links inside keep the rule above.
    boundary = walk_boundary(project_path)
    stack: List[Tuple[Tuple[str, ...], Path]] = [((), project_path)]
    while stack:
        dir_parts, directory = stack.pop()
        try:
            with os.scandir(directory) as listing:
                entries = sorted(listing, key=lambda entry: entry.name)
        except OSError:
            continue
        dir_reason = default_exclusion_reason(dir_parts)
        subdirectories = []
        for entry in entries:
            if entry_is_link(entry) and not is_inside(Path(entry.path), boundary):
                continue
            if entry.is_dir(follow_symlinks=False):
                subdirectories.append((dir_parts + (entry.name,), directory / entry.name))
            elif entry.is_file():
                reason = (
                    default_exclusion_reason(dir_parts + (entry.name,))
                    if entry.name.lower() in DEFAULT_EXCLUDE_PARTS
                    else dir_reason
                )
                relative = "/".join(dir_parts + (entry.name,))
                walked.append(WalkedFile(directory / entry.name, relative, reason))
        stack.extend(reversed(subdirectories))
    return walked


_WALK_SCOPE: ContextVar[Optional[Dict[str, List[WalkedFile]]]] = ContextVar(
    "slop_walk_scope", default=None
)


@contextmanager
def project_walk_scope() -> Iterator[None]:
    """Inside, a root is walked once and its listing reused until the scope exits."""
    if _WALK_SCOPE.get() is not None:
        yield
        return
    token = _WALK_SCOPE.set({})
    try:
        yield
    finally:
        _WALK_SCOPE.reset(token)


def project_files(project_path: Path) -> List[WalkedFile]:
    """The root's file listing: the scope's, or a fresh walk outside a scope."""
    scope = _WALK_SCOPE.get()
    key = str(project_path)
    if scope is not None and key in scope:
        return scope[key]
    walked = walk_project(project_path)
    if scope is not None:
        scope[key] = walked
    return walked


def should_ignore(file_path: Path, patterns: List[str], root: Optional[Path] = None) -> bool:
    """Return whether a source path is excluded from project analysis."""
    return ignore_reason(file_path, patterns, root=root) is not None


def discover_supported_files(
    project_path: Path,
    include_patterns: Sequence[str],
    extensions: set[str] | frozenset[str],
    ignore_patterns: List[str],
    rust_discoverer: Callable[
        [Path, Sequence[str], List[str]], Optional[List[Path]]
    ] = discover_project_files,
) -> List[Path]:
    """Use accelerated discovery only after matching root-relative fallback results.

    Either way the files come back in one canonical order (root-relative POSIX
    path), so position-dependent results (approximate topology sampling, the
    first of tied files) do not depend on whether the Rust helper is present.
    """
    fallback = _canonical_order(
        project_path,
        _fallback_discovery(project_path, include_patterns, extensions, ignore_patterns),
    )
    discovered = rust_discoverer(project_path, include_patterns, ignore_patterns)
    if discovered is None:
        return fallback

    accelerated = [
        path
        for path in discovered
        if path.suffix.lower() in extensions
        and not should_ignore(path, ignore_patterns, root=project_path)
    ]
    if {path.resolve() for path in accelerated} != {path.resolve() for path in fallback}:
        logger.warning(
            "Rust file discovery disagreed with root-relative discovery for %s; using the verified fallback",
            project_path,
        )
        return fallback
    return _canonical_order(project_path, accelerated)


def _fallback_discovery(
    project_path: Path,
    include_patterns: Sequence[str],
    extensions: set[str] | frozenset[str],
    ignore_patterns: List[str],
) -> List[Path]:
    """Root-relative discovery. `**/<name pattern>` includes read the shared walk
    (fnmatch keeps glob's per-platform case rule); any other include is globbed.
    """
    found: List[Path] = []
    for include_pattern in include_patterns:
        name_pattern = include_pattern[3:] if include_pattern.startswith("**/") else ""
        if name_pattern and "/" not in name_pattern:
            found.extend(
                item.path
                for item in project_files(project_path)
                if fnmatch.fnmatch(item.path.name, name_pattern)
                and item.path.suffix.lower() in extensions
                and item.ignore_reason(ignore_patterns) is None
            )
            continue
        found.extend(
            path
            for path in project_path.glob(include_pattern)
            if path.suffix.lower() in extensions
            and not should_ignore(path, ignore_patterns, root=project_path)
        )
    return found


def _canonical_order(project_path: Path, paths: List[Path]) -> List[Path]:
    def key(path: Path) -> str:
        try:
            return path.relative_to(project_path).as_posix()
        except ValueError:
            return path.as_posix()

    return sorted(paths, key=key)


def _is_default_exclusion(reason: str) -> bool:
    """A built-in exclusion: a default ignore pattern, a default-excluded
    directory or a language adapter's own exclusion (Cargo's target/)."""
    if reason.startswith("directory:"):
        return True
    pattern = reason[len("pattern:") :]
    return pattern in Config.DEFAULT_CONFIG["ignore"] or any(
        pattern in adapter.extra_ignore for adapter in registry.languages()
    )


def collect_project_scan_coverage(project_path: Path, ignore_patterns: List[str]) -> Dict[str, Any]:
    """Report excluded supported files and unexcluded unsupported source files."""
    excluded: List[Dict[str, Any]] = []
    unsupported: List[Dict[str, str]] = []
    try:
        for item in project_files(project_path):
            path, relative = item.path, item.relative
            suffix = path.suffix.lower()
            language = _supported_language(suffix)
            if not _reported(language, suffix):
                continue  # data, docs, assets: no ignore matching for a file never reported
            reason = item.ignore_reason(ignore_patterns)
            adapter = registry.spec_for_suffix(suffix)
            if adapter is not None and adapter.extra_ignore and reason is None:
                reason = item.ignore_reason(list(ignore_patterns) + list(adapter.extra_ignore))
            if language is not None and reason is not None:
                excluded.append(
                    {
                        "path": relative,
                        "language": language,
                        "reason": reason,
                        # Project tests only: a dependency's tests in an excluded
                        # environment or build directory are not this project's.
                        "project_test": not reason.startswith("directory:")
                        and bool(path_facts(path, project_path).is_test),
                    }
                )
            elif language is None and reason is None:  # an unsupported source file
                unsupported.append({"path": relative, "extension": suffix})
    except OSError as exc:
        logger.debug("Could not collect full scan coverage for %s: %s", project_path, exc)

    return scan_coverage(excluded, unsupported)


def scan_coverage(
    excluded: List[Dict[str, Any]], unsupported: List[Dict[str, str]]
) -> Dict[str, Any]:
    """Scan coverage before analysis counts are set (no entries for a single file)."""
    return {
        "analyzed": {
            "total": 0,
            "python": 0,
            **{adapter.name: 0 for adapter in registry.languages()},
        },
        "excluded": _excluded_coverage(excluded),
        "unsupported": _unsupported_coverage(unsupported),
    }


def _excluded_coverage(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_reason = Counter(entry["reason"] for entry in entries)
    custom_rules = {
        reason: count
        for reason, count in sorted(by_reason.items())
        if not _is_default_exclusion(reason)
    }
    custom_count = sum(custom_rules.values())
    details = [
        {key: entry[key] for key in ("path", "language", "reason")}
        for entry in entries[:_COVERAGE_FILE_DETAIL_LIMIT]
    ]
    return {
        "total": len(entries),
        "files": details,
        "omitted_file_details": max(0, len(entries) - len(details)),
        "by_reason": dict(sorted(by_reason.items())),
        "by_source": {"default": len(entries) - custom_count, "custom": custom_count},
        "custom_rules": custom_rules,
        "tests": sum(1 for entry in entries if entry["project_test"]),
    }


def _unsupported_coverage(entries: List[Dict[str, str]]) -> Dict[str, Any]:
    details = entries[:_COVERAGE_FILE_DETAIL_LIMIT]
    return {
        "total": len(entries),
        "files": details,
        "omitted_file_details": max(0, len(entries) - len(details)),
        "by_extension": dict(sorted(Counter(entry["extension"] for entry in entries).items())),
    }


def set_analyzed_scan_counts(
    scan_coverage: Dict[str, Any],
    python_results: List[Any],
    adapter_results: Dict[str, List[Any]],
) -> None:
    """Populate language totals after all project analyzers complete
    (`adapter_results`: registered language name -> its file results)."""
    analyzed = scan_coverage["analyzed"]
    analyzed["python"] = len(python_results)
    for adapter in registry.languages():
        analyzed[adapter.name] = len(adapter_results.get(adapter.name, []))
    analyzed["total"] = len(python_results) + sum(
        len(adapter_results.get(adapter.name, [])) for adapter in registry.languages()
    )


def result_status_value(result: Any) -> str:
    """Normalize Python and language-adapter status values to a string."""
    status = getattr(result, "status", SlopStatus.CLEAN)
    return status.value if isinstance(status, SlopStatus) else str(status)


def is_result_non_clean(result: Any) -> bool:
    """Return whether a result's normalized status is non-clean."""
    return result_status_value(result) != SlopStatus.CLEAN.value


def result_slop_score(result: Any) -> float:
    """Read the score name exposed by Python or language-specific results."""
    if hasattr(result, "deficit_score"):
        return float(result.deficit_score)
    return float(getattr(result, "slop_score", 0.0))


def result_total_lines(result: Any) -> int:
    """Read total source lines from Python or language-specific results."""
    if hasattr(result, "ldr"):
        return int(getattr(result.ldr, "total_lines", 0))
    return int(getattr(result, "total_lines", 0))


def result_ldr_score(result: Any) -> float:
    """Read LDR or its language-adapter equivalent from an analysis result."""
    if hasattr(result, "ldr"):
        return float(getattr(result.ldr, "ldr_score", 0.0))
    return float(getattr(result, "ldr_equivalent", 0.0))


def create_error_analysis(file_path: str, error: str, content: str = "") -> FileAnalysis:
    """Create JSON-safe critical analysis for source that cannot parse.

    The file keeps its weight in the project score: total_lines counts its
    non-blank, non-comment lines (the rule LDR uses), so an unparseable file
    cannot vanish from the weighted score. It is flagged `parse_error` and left
    out of the project's metric averages.
    """
    from slop_detector.models import DDCResult, InflationResult, LDRResult

    lines = sum(1 for ln in source_lines(content) if ln.strip() and not ln.strip().startswith("#"))
    return FileAnalysis(
        file_path=file_path,
        ldr=LDRResult(lines, 0, lines, 0.0, "N/A"),
        inflation=InflationResult(0, 0.0, 999.0, "error", []),
        ddc=DDCResult([], [], [], [], [], 0.0, "N/A"),
        deficit_score=100.0,
        status=classify_deficit(100.0),
        warnings=[f"Parse error: {error}"],
        flags=["parse_error"],
    )


def is_parse_error(result: Any) -> bool:
    """Whether a result stands for a Python file that could not be parsed."""
    return "parse_error" in getattr(result, "flags", ())


def python_metric_files(python_results: List[Any]) -> tuple[List[Any], List[Any]]:
    """The Python results the project's inflation and its DDC are averaged
    over: parsed files with a finite inflation score, and parsed files with
    executable code whose role keeps DDC (a file that only re-exports uses none
    of its imports by design; its own score leaves DDC out). Only Python files
    have these metrics, so either list can be empty; the metric then has no
    value (its stored average is 0.0)."""
    parsed = [result for result in python_results if not is_parse_error(result)]
    # A result that carries no inflation (a caller's partial stand-in) has none.
    inflation = [
        r
        for r in parsed
        if math.isfinite(getattr(getattr(r, "inflation", None), "inflation_score", math.nan))
    ]
    ddc = [
        r
        for r in parsed
        if "no_executable_code" not in getattr(r, "flags", ())
        and "ddc" not in role_skips(getattr(r, "file_role", ""))
    ]
    return inflation, ddc


def create_empty_project_analysis(project_path: str) -> ProjectAnalysis:
    """Create the canonical empty project result."""
    return ProjectAnalysis(
        project_path=project_path,
        total_files=0,
        deficit_files=0,
        clean_files=0,
        avg_deficit_score=0.0,
        weighted_deficit_score=0.0,
        avg_ldr=0.0,
        avg_inflation=0.0,
        avg_ddc=0.0,
        overall_status=SlopStatus.CLEAN,
        file_results=[],
        suppressed_issue_count=0,
        suppression_ledger=[],
        priority_hotspots=[],
        churn_analysis_available=False,
        coverage_analysis_available=False,
    )


def record_analysis_failure(
    failures: List[Dict[str, str]], file_path: Any, root: Any, language: str, exc: BaseException
) -> None:
    """Keep a file whose analysis raised in the coverage instead of dropping it."""
    path = Path(file_path)
    try:
        relative = path.relative_to(Path(root)).as_posix()
    except ValueError:
        relative = path.as_posix()
    failures.append({"path": relative, "language": language, "error_type": type(exc).__name__})


def set_failed_scan_coverage(
    scan_coverage: Dict[str, Any], failures: Optional[List[Dict[str, str]]]
) -> None:
    """Report files whose analysis failed; any failure makes the scan incomplete.

    A failed file is not scored: an analyzer or environment failure says nothing
    about the analyzed code (a syntax error is a parse_error result instead).
    """
    files = sorted(failures or [], key=lambda f: (f["path"], f["language"]))
    scan_coverage["failed"] = {
        "total": len(files),
        "files": files[:_COVERAGE_FILE_DETAIL_LIMIT],
        "omitted_file_details": max(0, len(files) - _COVERAGE_FILE_DETAIL_LIMIT),
        "by_language": dict(sorted(Counter(f["language"] for f in files).items())),
        "by_error_type": dict(sorted(Counter(f["error_type"] for f in files).items())),
    }
    scan_coverage["complete"] = not files


def set_unmeasured_scan_coverage(
    scan_coverage: Dict[str, Any], project_path: Path, results: List[Any]
) -> None:
    """Report files where a pattern could not measure (state "unmeasured").

    Such a file is scored on what was measured, but "no finding" from the
    failed pattern is not a measurement, so the scan is not complete.
    """
    files: List[Dict[str, Any]] = []
    for result in results:
        patterns = sorted({e["pattern_id"] for e in getattr(result, "pattern_errors", []) or []})
        if patterns:
            path = relative_to_root(Path(result.file_path), project_path)
            rel = path.as_posix() if path is not None else str(result.file_path)
            files.append({"path": rel, "patterns": patterns})
    files.sort(key=lambda item: item["path"])
    scan_coverage["unmeasured"] = {
        "total": len(files),
        "files": files[:_COVERAGE_FILE_DETAIL_LIMIT],
        "by_pattern": dict(sorted(Counter(p for item in files for p in item["patterns"]).items())),
    }
    scan_coverage["complete"] = scan_coverage.get("complete", True) and not files


def set_measurement_state(scan_coverage: Dict[str, Any], analyzed: int) -> None:
    """Say whether the project score measures anything.

    overall_status is a score band; this is separate. COMPLETE: every file and
    check measured. PARTIAL: scored on what was measured. NO_MEASUREMENT: no
    file result, so the score (0.0, "clean") is not a measurement.
    """
    failed = scan_coverage.get("failed", {}).get("total", 0)
    unmeasured = scan_coverage.get("unmeasured", {}).get("total", 0)
    excluded = scan_coverage.get("excluded", {}).get("total", 0)
    if not analyzed:
        state, reason = "NO_MEASUREMENT", (
            "all_analysis_failed" if failed else "all_excluded" if excluded else "no_eligible_files"
        )
    elif failed or unmeasured:
        state, reason = "PARTIAL", "analysis_failed" if failed else "checks_unmeasured"
    else:
        state, reason = "COMPLETE", None
    scan_coverage["measurement_state"] = state
    scan_coverage["score_valid"] = state != "NO_MEASUREMENT"
    scan_coverage["reason"] = reason


def score_is_valid(result: Any) -> bool:
    """False only for a project result whose score measures nothing."""
    return bool((getattr(result, "scan_coverage", None) or {}).get("score_valid", True))


def set_analysis_modes(
    scan_coverage: Dict[str, Any], adapter_results: Dict[str, List[Any]]
) -> None:
    """Say how each registered language was analyzed and which checks the mode
    could not run.

    The per-file `ast_mode`, summarized. The JS regex fallback finds no god
    functions, dead code or complexity, so two scores of one project are
    comparable only in the same mode; `not_measured` names what is missing.
    Since 3.23.2 `files` counts the files per reader and `fallback_reasons` why
    each file was read without the syntax tree (the result's `fallback_reason`,
    else `parser_unavailable` when the parser is missing, else `not_recorded`).
    """
    modes: Dict[str, Any] = {}
    for adapter in registry.languages():
        results = adapter_results.get(adapter.name, [])
        if not results:
            continue
        seen = {bool(getattr(result, "ast_mode", False)) for result in results}
        fallback = adapter.fallback_mode
        mode = "tree_sitter_ast" if seen == {True} else fallback if seen == {False} else "mixed"
        available = bool(adapter.ast_available())
        reasons: Dict[str, int] = {}
        for result in results:
            if not getattr(result, "ast_mode", False):
                reason = getattr(result, "fallback_reason", None) or (
                    "not_recorded" if available else "parser_unavailable"
                )
                reasons[reason] = reasons.get(reason, 0) + 1
        fell_back = sum(reasons.values())
        modes[adapter.name] = {
            "mode": mode,
            "ast_available": available,
            "not_measured": (
                [] if mode == "tree_sitter_ast" else list(adapter.fallback_not_measured())
            ),
            "files": {"syntax_tree": len(results) - fell_back, "fallback": fell_back},
            "fallback_reasons": dict(sorted(reasons.items())),
        }
    scan_coverage["analysis_modes"] = modes


def aggregation_weighted_results(
    all_results: List[Any], use_weighted_analysis: bool, scan_coverage: Dict[str, Any]
) -> List[Any]:
    """Results that carry line weight in the project score, with disclosure.

    A literal_data_module (static data, no finding) has no code to judge, so
    its 0 would count as that many lines of defect-free code. It stays
    analyzed and listed; only its line weight leaves the project score. When
    every result is such a module there is nothing else to score, and the
    original aggregation is kept (no score is invented).
    """
    candidates = [r for r in all_results if "literal_data_module" in getattr(r, "flags", ())]
    if not candidates:
        return all_results
    rest = [r for r in all_results if "literal_data_module" not in getattr(r, "flags", ())]
    not_applied = (
        "unweighted_aggregation"
        if not use_weighted_analysis
        else "no_scorable_code" if sum(result_total_lines(r) for r in rest) == 0 else None
    )
    candidate_lines = sum(result_total_lines(r) for r in candidates)
    disclosure: Dict[str, Any] = {
        "reason": "literal_data_module",
        "candidates": len(candidates),
        "candidate_lines": candidate_lines,
        "applied": not_applied is None,
        "files": 0 if not_applied else len(candidates),
        "lines": 0 if not_applied else candidate_lines,
    }
    if not_applied:
        disclosure["not_applied_reason"] = not_applied
    scan_coverage["aggregation_exclusions"] = disclosure
    return all_results if not_applied else rest


def project_ldr(
    with_code: List[Any], acceptable: float
) -> Tuple[float, float, List[Dict[str, Any]]]:
    """(avg_ldr, low density share, low density files) of the files with code.

    avg_ldr is the line-weighted mean, sum(ldr * lines) / sum(lines): copying
    every file leaves it unchanged, and a file moves it by its share of lines.
    The share is the part of those lines in files below `acceptable`; each
    listed file carries its own share, and the shares add up to it. Without
    lines to weigh, avg_ldr is the plain mean (0.0 for no file).
    """
    rows = [(r.file_path, result_total_lines(r), result_ldr_score(r)) for r in with_code]
    total = sum(lines for _, lines, _ in rows)
    if total <= 0:
        mean = sum(score for _, _, score in rows) / len(rows) if rows else 0.0
        return mean, 0.0, []
    average = sum(score * lines for _, lines, score in rows) / total
    low = [
        {"file": path, "lines": lines, "ldr": score, "share": lines / total}
        for path, lines, score in rows
        if score < acceptable
    ]
    return average, sum(entry["share"] for entry in low), low


def project_inflation(results: List[Any]) -> float:
    """The line-weighted mean inflation; the plain mean without lines to weigh."""
    rows = [(result_total_lines(r), r.inflation.inflation_score) for r in results]
    total = sum(lines for lines, _ in rows)
    if total <= 0:
        return sum(score for _, score in rows) / max(1, len(rows))
    return sum(score * lines for lines, score in rows) / total


def project_ddc(results: List[Any]) -> float:
    """The used share of the files' runtime imports, each file's imports counted
    once; 1.0 when no file has any. A file without imports carries no weight."""
    total = sum(r.ddc.runtime_import_count for r in results)
    unused = sum(len(r.ddc.unused) for r in results)
    return (total - unused) / total if total else 1.0


def build_project_analysis(
    project_path: str,
    prioritization_path: str,
    python_results: List[FileAnalysis],
    adapter_results: Dict[str, List[Any]],
    scan_coverage: Dict[str, Any],
    use_weighted_analysis: bool,
    coherence_calculator: Callable[[List[Dict[str, float]]], tuple[float, str]],
    prioritize_project: Callable[[str, List[FileAnalysis]], tuple[List[Any], bool, bool]],
    ml_scoring: Dict[str, Any],
    analysis_failures: Optional[List[Dict[str, str]]] = None,
    ldr_acceptable: float = 0.60,
) -> ProjectAnalysis:
    """Aggregate analyzed language results into the stable project contract.

    `adapter_results`: registered language name -> its file results
    (language_registry); a language without an entry has none."""
    adapters = [
        (adapter, list(adapter_results.get(adapter.name, []))) for adapter in registry.languages()
    ]
    all_results = python_results + [entry for _, results in adapters for entry in results]
    set_analyzed_scan_counts(scan_coverage, python_results, adapter_results)
    set_failed_scan_coverage(scan_coverage, analysis_failures)
    set_unmeasured_scan_coverage(scan_coverage, Path(project_path), python_results)
    set_analysis_modes(scan_coverage, adapter_results)
    set_measurement_state(scan_coverage, len(all_results))
    if not all_results:
        result = create_empty_project_analysis(project_path)
        for adapter, results in adapters:
            setattr(result, adapter.result_key, results)
        result.scan_coverage = scan_coverage
        result.ml_scoring = ml_scoring
        return result

    total_files = len(all_results)
    deficit_files = sum(1 for result in all_results if is_result_non_clean(result))
    average_deficit = sum(result_slop_score(result) for result in all_results) / total_files
    # Metric averages describe parsed code; a parse failure has no metrics.
    measured = [result for result in all_results if not is_parse_error(result)]
    # A module without executable code has no LDR or DDC to average.
    with_code = [r for r in measured if "no_executable_code" not in getattr(r, "flags", [])]
    average_ldr, low_density_share, low_density_files = project_ldr(with_code, ldr_acceptable)
    with_inflation, with_ddc = python_metric_files(python_results)
    average_inflation = project_inflation(with_inflation)
    average_ddc = project_ddc(with_ddc) if with_ddc else 0.0

    weighted_results = aggregation_weighted_results(
        all_results, use_weighted_analysis, scan_coverage
    )
    if use_weighted_analysis:
        total_lines = sum(result_total_lines(result) for result in weighted_results)
        weighted_deficit = (
            sum(
                result_slop_score(result) * (result_total_lines(result) / total_lines)
                for result in weighted_results
            )
            if total_lines > 0
            else average_deficit
        )
    else:
        weighted_deficit = average_deficit

    overall_status = classify_deficit(weighted_deficit)

    structural_coherence, coherence_level = coherence_calculator(
        [result.dcf for result in python_results if result.dcf]
    )
    suppression_ledger = [
        entry for result in python_results for entry in getattr(result, "suppression_ledger", [])
    ]
    priority_hotspots, churn_available, coverage_available = prioritize_project(
        prioritization_path, python_results
    )
    project = ProjectAnalysis(
        project_path=project_path,
        total_files=total_files,
        deficit_files=deficit_files,
        clean_files=total_files - deficit_files,
        avg_deficit_score=average_deficit,
        weighted_deficit_score=weighted_deficit,
        avg_ldr=average_ldr,
        ldr_low_density_share=low_density_share,
        ldr_low_density_files=low_density_files,
        avg_inflation=average_inflation,
        avg_ddc=average_ddc,
        overall_status=overall_status,
        file_results=python_results,
        structural_coherence=structural_coherence,
        coherence_level=coherence_level,
        suppressed_issue_count=len(suppression_ledger),
        suppression_ledger=suppression_ledger,
        priority_hotspots=priority_hotspots,
        churn_analysis_available=churn_available,
        coverage_analysis_available=coverage_available,
        finding_summary=build_finding_summary(all_results),
        scan_coverage=scan_coverage,
        ml_scoring=ml_scoring,
        parse_error_files=sum(1 for result in python_results if is_parse_error(result)),
    )
    for adapter, results in adapters:
        setattr(project, adapter.result_key, results)
    return project
