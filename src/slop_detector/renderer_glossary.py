"""Shared, human-friendly descriptions of the project-level metrics.

One source of truth for the metric label, healthy direction, plain-language
meaning, and a health band (good/warn/bad). The rich / text / markdown renderers
all consume this so the explanation stays identical across every surface.

ASCII-only (cp949 safety): no emoji or non-ASCII characters in this module.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from slop_detector.clone_signals import (
    is_clone_pattern,
    is_exact_duplicate_pair,
)
from slop_detector.core_project import python_metric_files, score_is_valid
from slop_detector.core_scoring import scored_usage_ratio
from slop_detector.diagnostic_bands import bands_text

# Deficit bands: the canonical bands (diagnostic_bands), rendered once.
DEFICIT_BANDS = bands_text()

# Plain-language meanings shared by project- and file-level metric rows.
_MEANS_LDR = "Share of code lines that contain real implementation."
_MEANS_LOW_DENSITY = (
    "Code lines that sit in files below the acceptable LDR: where to look first, "
    "not the share of empty code."
)
_MEANS_ICR = "Unjustified jargon compared with average cyclomatic complexity."
_MEANS_DDC = "Imported libraries that are referenced by runtime code."
# The value of a Python-only metric in a project where no Python file has it.
_NOT_MEASURED_PYTHON = "N/A (Python only)"

_MEANS_EXACT_DUPLICATE = (
    "Two or more functions in this file are exact duplicates after normalizing "
    "local names and parameters."
)
_MEANS_CLONE_CLUSTER = (
    "Several functions in this file share almost the same AST structure and "
    "should be reviewed for copy-paste fragmentation."
)


_MEASURE_WITH = {
    "javascript": "ai-slop-detector[js]",
    "go": "ai-slop-detector[go]",
    "rust": "ai-slop-detector[rust]",
}


def _parsers_supported(version: Optional[Tuple[int, ...]] = None) -> bool:
    """The language extras install a parser from Python 3.10 on ([js] and [go]
    fail to resolve before it, [rust] installs nothing), so an install hint is
    only useful there."""
    return tuple(version or sys.version_info) >= (3, 10)


def _parser_hint(install: str, analysis: str) -> str:
    """How to get the syntax tree here: the extra on 3.10+, else the version."""
    if _parsers_supported():
        return f"install {install} for {analysis}"
    return f"{analysis} needs Python 3.10+"


def capability_notes(scan_coverage: Dict[str, Any]) -> List[str]:
    """One line per language whose analysis mode left checks unmeasured, and
    (3.23.2) per language with files read without the syntax tree although
    every check ran, so a fallback with no findings is not read as a clean
    syntax-tree result."""
    notes = []
    for language, info in sorted((scan_coverage.get("analysis_modes") or {}).items()):
        missing = info.get("not_measured") or []
        install = _MEASURE_WITH.get(language, "the language extra")
        if missing:
            notes.append(
                f"{language}: {info.get('mode')} (not measured: {', '.join(missing)}; "
                f"{_parser_hint(install, 'AST analysis')})"
            )
            continue
        files = info.get("files") or {}
        fell_back = int(files.get("fallback", 0) or 0)
        if not fell_back:
            continue
        total = fell_back + int(files.get("syntax_tree", 0) or 0)
        reasons = ", ".join(f"{k} {v}" for k, v in (info.get("fallback_reasons") or {}).items())
        hint = (
            ""
            if info.get("ast_available")
            else f"; {_parser_hint(install, 'syntax-tree analysis')}"
        )
        notes.append(
            f"{language}: {info.get('mode')}; {fell_back} of {total} files read without the "
            f"syntax tree ({reasons}); every check still runs{hint}"
        )
    return notes


def incomplete_notes(scan_coverage: Dict[str, Any]) -> List[str]:
    """Lines saying which files the scores leave out (empty for a complete scan)."""
    notes = []
    failed = scan_coverage.get("failed") or {}
    if failed.get("total"):
        n = failed["total"]
        errors = ", ".join(f"{k}: {v}" for k, v in sorted(failed.get("by_error_type", {}).items()))
        them = "it" if n == 1 else "them"
        notes.append(
            f"{n} file{'' if n == 1 else 's'} could not be analyzed ({errors}); "
            f"the scores leave {them} out. Paths are in JSON scan_coverage.failed."
        )
    unmeasured = scan_coverage.get("unmeasured") or {}
    if unmeasured.get("total"):
        n = unmeasured["total"]
        notes.append(
            f"{n} file{'' if n == 1 else 's'} had checks that could not run. "
            "Paths are in JSON scan_coverage.unmeasured."
        )
    return notes


def _deficit_health(value: float) -> str:
    # Lower is better. Bands follow the status thresholds.
    return "good" if value < 30 else "warn" if value < 50 else "bad"


def _ldr_health(value: float) -> str:
    # Logic density ratio (0-1); higher is better.
    return "good" if value >= 0.80 else "warn" if value >= 0.50 else "bad"


def _icr_health(value: float) -> str:
    # Inflation; lower is better. CI hard mode fails at >= 1.5.
    return "good" if value < 0.50 else "warn" if value < 1.50 else "bad"


def _ddc_health(value: float) -> str:
    # Dependency usage ratio (0-1); higher is better. CI hard mode fails < 0.5.
    return "good" if value >= 0.80 else "warn" if value >= 0.50 else "bad"


def status_label(result: Any) -> str:
    """The status shown to people: the score band, or NOT EVALUATED when the
    project score measures nothing (scan_coverage.score_valid is false)."""
    if not score_is_valid(result):
        return "NOT EVALUATED"
    status = getattr(result, "overall_status", None) or result.status
    return str(getattr(status, "value", status)).upper()


def project_metric_rows(result: Any) -> List[Dict[str, str]]:
    """Return ordered metric descriptors for a ProjectAnalysis result.

    Each row: label, value (display), direction ("Lower"/"Higher"), health
    ("good"/"warn"/"bad", "info" for a row that is not judged, or "n/a" when
    nothing was measured), means.
    """
    rows = _project_metric_rows(result)
    if not score_is_valid(result):
        for row in rows:
            row["value"], row["health"] = "N/A", "n/a"
        return rows
    # Inflation and DDC are averages over Python files. With no such file the
    # stored average is 0.0, which is no measurement: a 0% DDC nobody measured
    # must not read as the project's top concern.
    python_files = getattr(result, "file_results", None)
    if python_files is not None:
        with_inflation, with_ddc = python_metric_files(python_files)
        for label, measured in (
            ("Inflation-to-Code Ratio (ICR)", with_inflation),
            ("Dependency Usage Ratio (DDC)", with_ddc),
        ):
            if not measured:
                row = next(r for r in rows if r["label"] == label)
                row["value"], row["health"] = _NOT_MEASURED_PYTHON, "n/a"
    return rows


def _low_density_value(result: Any) -> str:
    """The share, and the files that make up most of it."""
    files = list(getattr(result, "ldr_low_density_files", None) or [])
    text = f"{getattr(result, 'ldr_low_density_share', 0.0):.1%}"
    if not files:
        return text
    root = Path(str(getattr(result, "project_path", "")))
    named = []
    for entry in sorted(files, key=lambda e: (-e["share"], e["file"]))[:3]:
        shown = Path(entry["file"])
        if root in shown.parents:
            shown = shown.relative_to(root)
        named.append(f"{shown.as_posix()} {entry['share']:.1%}")
    more = f", +{len(files) - 3} more" if len(files) > 3 else ""
    return f"{text} in {len(files)} file{'s' if len(files) > 1 else ''}: {', '.join(named)}{more}"


def _project_metric_rows(result: Any) -> List[Dict[str, str]]:
    return [
        {
            "label": "Average Deficit Score",
            "value": f"{result.avg_deficit_score:.1f}/100",
            "direction": "Lower",
            "health": _deficit_health(result.avg_deficit_score),
            "means": "Mean file risk; 0 is clean, 100 is severe.",
        },
        {
            "label": "Weighted Deficit Score",
            "value": f"{result.weighted_deficit_score:.1f}/100",
            "direction": "Lower",
            "health": _deficit_health(result.weighted_deficit_score),
            "means": "Same risk score, weighted by each file's lines of code.",
        },
        {
            "label": "Logic Density Ratio (LDR)",
            "value": f"{result.avg_ldr:.2%}",
            "direction": "Higher",
            "health": _ldr_health(result.avg_ldr),
            "means": _MEANS_LDR,
        },
        {
            "label": "Low-Density Share",
            "value": _low_density_value(result),
            "direction": "Lower",
            "health": "info",  # locates files; the LDR row above is the judged value
            "means": _MEANS_LOW_DENSITY,
        },
        {
            "label": "Inflation-to-Code Ratio (ICR)",
            "value": f"{result.avg_inflation:.2f}x",
            "direction": "Lower",
            "health": _icr_health(result.avg_inflation),
            "means": _MEANS_ICR,
        },
        {
            "label": "Dependency Usage Ratio (DDC)",
            "value": f"{result.avg_ddc:.2%}",
            "direction": "Higher",
            "health": _ddc_health(result.avg_ddc),
            "means": _MEANS_DDC,
        },
    ]


def file_metric_rows(fr: Any) -> List[Dict[str, str]]:
    """Per-file metric descriptors (reuses the project-level health bands and
    meanings). A single file has no weighted aggregate, so only the four core
    dimensions are reported."""
    rows = [
        {
            "label": "Deficit Score",
            "value": f"{fr.deficit_score:.1f}/100",
            "direction": "Lower",
            "health": _deficit_health(fr.deficit_score),
            "means": "This file's risk; 0 is clean, 100 is severe.",
        },
        {
            "label": "Logic Density Ratio (LDR)",
            "value": f"{fr.ldr.ldr_score:.2%}",
            "direction": "Higher",
            "health": _ldr_health(fr.ldr.ldr_score),
            "means": _MEANS_LDR,
        },
        {
            "label": "Inflation-to-Code Ratio (ICR)",
            "value": f"{fr.inflation.inflation_score:.2f}x",
            "direction": "Lower",
            "health": _icr_health(fr.inflation.inflation_score),
            "means": _MEANS_ICR,
        },
        {
            "label": "Dependency Usage Ratio (DDC)",
            "value": ddc_value(fr),
            "direction": "Higher",
            "health": _ddc_health(fr.ddc.usage_ratio),
            "means": _MEANS_DDC,
        },
    ]
    clone_row = clone_metric_row(fr)
    if clone_row:
        rows.append(clone_row)
    return rows


def ddc_value(fr: Any) -> str:
    """The measured usage, and what the score used in its place when they differ."""
    scored = scored_usage_ratio(fr.ddc)
    text = f"{fr.ddc.usage_ratio:.2%}"
    if scored == fr.ddc.usage_ratio or "ddc" in getattr(fr, "skipped_metrics", ()):
        return text
    return f"{text} (scored as {scored:.2%})"


def clone_metric_row(fr: Any) -> Dict[str, str] | None:
    clone_issues = [
        issue for issue in getattr(fr, "pattern_issues", []) or [] if is_clone_pattern(issue)
    ]
    if not clone_issues:
        return None

    top = max(clone_issues, key=_clone_issue_rank)
    severity = str(getattr(getattr(top, "severity", None), "value", "warning")).lower()
    health = "bad" if severity == "critical" else "warn"
    if is_exact_duplicate_pair(top):
        value = f"{severity.upper()} - exact duplicate functions"
        means = _MEANS_EXACT_DUPLICATE
    else:
        value = f"{severity.upper()} - near-identical function cluster"
        means = _MEANS_CLONE_CLUSTER
    return {
        "label": "Clone Detection",
        "value": value,
        "direction": "Lower",
        "health": health,
        "means": means,
    }


def _clone_issue_rank(issue: Any) -> tuple[int, int]:
    severity = str(getattr(getattr(issue, "severity", None), "value", "")).lower()
    severity_rank = {"critical": 2, "high": 1}.get(severity, 0)
    pattern_rank = 1 if is_exact_duplicate_pair(issue) else 0
    return severity_rank, pattern_rank


def _open_findings(result: Any) -> str:
    """The step for a score below every threshold that still has pattern
    findings: the band stays (it measures the score), the advice does not
    say there is nothing to do."""
    from slop_detector.finding_summary import get_finding_summary

    summary = get_finding_summary(result) if hasattr(result, "file_results") else {}
    total = int(summary.get("total", 0) or 0)
    if not total:
        return ""
    severity = summary.get("severity", {}) or {}
    urgent = int(severity.get("critical", 0) or 0) + int(severity.get("high", 0) or 0)
    if urgent:
        return (
            f"The score is below every threshold, but {total} pattern finding(s) are open, "
            f"{urgent} of them critical or high: review those before accepting this scan."
        )
    return (
        f"The score is below every threshold; {total} lower-severity pattern finding(s) "
        "are open for review."
    )


def _start_with(result: Any) -> str:
    """The file with the most severe findings, in any language: ranked by
    finding counts (finding_summary.review_order), never by comparing the
    scores of different languages."""
    from slop_detector.finding_summary import review_order
    from slop_detector.language_registry import all_file_results
    from slop_detector.report_view import short_path

    order = review_order(all_file_results(result))
    if not order:
        return ""
    top, counts = order[0]
    shown = ", ".join(f"{n} {name}" for name, n in counts.items() if n)
    where = short_path(top.file_path, str(getattr(result, "project_path", "") or ""))
    return (
        f"Start with `{where}` ({shown} finding(s)); use `slop-detector review .` "
        "to scope this to changed code only."
    )


CI_BLOCKERS = "CI blockers"


def ci_blockers(result: Any) -> str:
    """The files `--ci-mode hard` fails and the limit each is over; "" when it passes. The
    file to read first (_start_with) is ranked by findings and need not be one of them."""
    from slop_detector.ci_gate import CIGate
    from slop_detector.gate.models import GateMode
    from slop_detector.report_view import short_path

    if not hasattr(result, "file_results"):
        return ""
    gate = CIGate(mode=GateMode.HARD).evaluate(result)
    if not gate.should_fail_build:
        return ""
    root = str(getattr(result, "project_path", "") or "")
    causes = [f"`{short_path(p, root)}` ({why})" for p, why in gate.fail_reasons.items()]
    shown = causes[:3] + ([f"and {len(causes) - 3} more"] if len(causes) > 3 else [])
    coverage = getattr(result, "scan_coverage", None) or {}
    if not coverage.get("complete", True):
        count = coverage.get("failed", {}).get("total", 0)
        partial = coverage.get("unmeasured", {}).get("total", 0)
        shown.append(f"{count} files could not be analyzed, {partial} partially measured")
    return f"{CI_BLOCKERS} (`--ci-mode hard`): " + ", ".join(shown) + "."


def next_steps(result: Any) -> List[str]:
    """Deterministic, 1-3 actionable next steps based on the metrics, and what fails CI.

    Turns analysis into action: name the top concern, recommend the matching
    cleanup command, then point at where to start. Rule-based, not heuristic
    guessing, so the same result always yields the same advice.
    """
    if not score_is_valid(result):
        # Nothing was measured: every metric is N/A, which is not "healthy".
        reason = (getattr(result, "scan_coverage", None) or {}).get("reason")
        why = f" ({reason})" if reason else ""
        return [
            f"Not evaluated: no file was measured{why}, so the score says nothing about "
            "this code. Check the path and the ignore rules; `scan_coverage` in the JSON "
            "output lists what was excluded or could not be analyzed."
        ]
    rows = project_metric_rows(result)
    bad = [r for r in rows if r["health"] == "bad"]
    warn = [r for r in rows if r["health"] == "warn"]
    deficit_files = getattr(result, "deficit_files", 0) or 0
    hotspots = getattr(result, "priority_hotspots", []) or []

    if not bad and not warn and deficit_files == 0:
        open_findings = _open_findings(result)
        if open_findings:
            return [open_findings]
        # A metric that reads N/A was not measured: it is not among the healthy ones.
        which = "measured metrics" if any(r["health"] == "n/a" for r in rows) else "metrics"
        return [
            f"All {which} are healthy - no action needed. "
            "Add `slop-detector --project . --ci-mode hard` to CI to keep it that way."
        ]

    steps: List[str] = []
    concern = (bad or warn)[0] if (bad or warn) else None
    # The sweep commands and the hotspots read Python files: they are advice
    # only where one was analyzed. A result without a file list (a caller's
    # stand-in) keeps the advice.
    python_files = getattr(result, "file_results", None)
    has_python = python_files is None or bool(python_files)
    sweep_dead_code = (
        "Run `slop-detector sweep dead-code .` for placeholder/dead files, "
        "then `slop-detector sweep dupes .` for duplicated logic."
    )

    if concern is None:
        # Project averages are all healthy, but some individual files are flagged
        # (deficit_files > 0). Point at those files rather than a project metric.
        label = ""
        flagged = f"Project averages are healthy, but {deficit_files} file(s) are flagged."
        if has_python:
            steps.append(flagged + " The hotspots below are pulling specific files down.")
            steps.append(sweep_dead_code)
        else:
            steps.append(flagged)
    else:
        label = concern["label"]
        steps.append(
            f"Top concern: {label} = {concern['value']} "
            f"({concern['direction']} is healthier). {concern['means']}"
        )
        if "Dependency Usage" in label:
            steps.append(
                "Run `slop-detector sweep unused-deps .` to list imports and "
                "dependencies that are declared but never used."
            )
        elif "Inflation" in label:
            steps.append(
                "High jargon density has no auto-fix: open the top file below and "
                "replace marketing terms with concrete behavior."
            )
        elif has_python:  # deficit or logic-density concern
            steps.append(sweep_dead_code)

    start = _start_with(result)
    if start:
        steps.append(start)
    elif hotspots:
        top = hotspots[0]
        steps.append(
            f"Start with `{Path(top.file_path).name}` (deficit "
            f"{getattr(top, 'deficit_score', 0.0):.1f}); use `slop-detector review .` "
            "to scope this to changed code only."
        )
    elif deficit_files > 0:
        steps.append(
            "Run `slop-detector review .` to focus on slop introduced in your "
            "changed files only."
        )

    blockers = ci_blockers(result)
    return steps[:3] + ([blockers] if blockers else [])
