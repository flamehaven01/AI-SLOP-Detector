"""One read-only view of an analysis result for every human report.

Renderers format this view; they do not compute counts, states or rankings
of their own, so two surfaces cannot disagree. It never changes the score,
the status or the JSON contract (docs/REPORTS.md).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from slop_detector.core_project import is_parse_error, score_is_valid
from slop_detector.finding_summary import _SEVERITIES, _issue_severity

FINDING = "FINDING"
REVIEW_CANDIDATE = "REVIEW_CANDIDATE"
NOT_APPLICABLE = "NOT_APPLICABLE"
# How many items the terminal lists before "+N more" (output contract:
# 5 pattern findings, 3 hollow candidates).
TERMINAL_LIMITS = {"findings": 5, "candidates": 3}
# PDF page 1: the top 5 items by priority, at most 3 of them hollow candidates.
BRIEF_LIMITS = {"items": 5, "candidates": 3}
# Priority on page 1: critical and high findings, then hollow candidates,
# then the rest.
_PRIORITY = {"critical": 0, "high": 1, "": 2, "medium": 3, "low": 4}


@dataclass(frozen=True)
class Item:
    """One finding or review candidate, located in the source."""

    kind: str
    rule: str
    severity: str
    file: str
    line: int
    message: str
    suggestion: str = ""
    # The docstring promise this item breaks (claim_findings.ClaimFinding.to_dict),
    # on a claim candidate or on the pattern finding it was merged into.
    promise: Optional[Dict[str, Any]] = None
    # Identity and binding, from the scan (finding_identity, FileAnalysis.source_sha256).
    symbol: Optional[str] = None
    subject: Optional[str] = None
    fingerprint: Optional[str] = None
    locator: Optional[str] = None
    source_sha256: str = ""
    content_origin: str = ""
    # " (<locator>)" when another item of the same rule is on the same line
    # (set by build_report_view), so human tables tell the two apart.
    same_line_tag: str = ""


@dataclass(frozen=True)
class SemanticState:
    """What the hollow channel measured: files per state and, over the
    measured files, functions decided and not decidable."""

    state: str
    files: Dict[str, int] = field(default_factory=dict)
    functions: int = 0
    unknown: int = 0
    unknown_reasons: Dict[str, int] = field(default_factory=dict)
    # 3.21: the same per language ("python", "javascript" for JS/TS): its state, its
    # files per state and why files were not measured. `state` above stays the total.
    languages: Dict[str, Dict[str, Any]] = field(default_factory=dict)


# Claim counts kept in the view (claim_judge.ClaimJudgment.coverage keys).
CLAIM_COUNTS = (
    "extracted_claims",
    "supported",
    "delegated_in_module",
    "provided_elsewhere",
    "undecided",
    "contradicted",
    "unmeasured",
    "not_evaluated",
    "candidates",
    "merged",
)


@dataclass(frozen=True)
class ClaimState:
    """What the claim channel measured: files per state and, over the measured
    files, claims per state (claim_judge) and UNDECIDED claims by reason."""

    state: str
    files: Dict[str, int] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=lambda: dict.fromkeys(CLAIM_COUNTS, 0))
    undecided_by_reason: Dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ReportView:
    target: str
    is_project: bool
    files: int
    score: Optional[float]
    status: str
    measurement: str
    findings: List[Item]
    severity: Dict[str, int]
    candidates: List[Item]
    semantic: SemanticState
    next_steps: List[str]
    claims: ClaimState = ClaimState("NOT_APPLICABLE")
    coverage: Dict[str, int] = field(default_factory=dict)
    coverage_notes: List[str] = field(default_factory=list)
    metrics: List[Dict[str, str]] = field(default_factory=list)
    file_rows: List[Tuple[str, Optional[float], str, int]] = field(default_factory=list)
    # Analyzed files per language, in registry order, languages with none left out.
    languages: List[Tuple[str, int]] = field(default_factory=list)
    # 3.23.2: scan_coverage.analysis_modes (which reader read each language), {} for a file
    analysis_modes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # Python files that did not parse: no rule looked at them (3.24.1).
    not_parsed: List[str] = field(default_factory=list)


def build_report_view(result: Any) -> ReportView:
    """The view of a project or single-file result."""
    is_project = hasattr(result, "project_path")
    files = _file_results(result) if is_project else [result]
    findings = sorted(
        (item for f in files for item in _pattern_items(f)),
        key=lambda i: (_SEVERITIES.index(i.severity), i.file, i.line, i.rule),
    )
    candidates = sorted(
        (item for f in files for item in _candidate_items(f)),
        key=lambda i: (i.file, i.line, i.rule),
    )
    findings, candidates = _tell_apart(findings), _tell_apart(candidates)
    severity = {name: sum(1 for i in findings if i.severity == name) for name in _SEVERITIES}
    from slop_detector.renderer_glossary import file_metric_rows, next_steps, project_metric_rows

    return ReportView(
        target=str(getattr(result, "project_path", None) or getattr(result, "file_path", "")),
        is_project=is_project,
        files=len(files),
        score=_score(result, is_project),
        status=_status(result, is_project),
        measurement=_measurement(result, is_project),
        findings=findings,
        severity=severity,
        candidates=candidates,
        semantic=_semantic_state(files),
        claims=_claim_state(files),
        next_steps=next_steps(result) if is_project else [],
        coverage=_coverage(result, is_project),
        coverage_notes=_coverage_notes(result) if is_project else [],
        languages=_languages(result) if is_project else [],
        analysis_modes=(
            dict((getattr(result, "scan_coverage", None) or {}).get("analysis_modes") or {})
            if is_project
            else {}
        ),
        metrics=(
            (project_metric_rows(result) if is_project else file_metric_rows(result))
            if score_is_valid(result)
            else []
        ),
        file_rows=[_file_row(f) for f in files],
        not_parsed=_not_parsed(result, files),
    )


def brief_items(view: ReportView) -> Tuple[List[Item], int]:
    """Page 1 of the PDF: the top items by priority (critical and high
    findings, then hollow candidates, then the rest), at most
    BRIEF_LIMITS["candidates"] candidates; and how many items are left out."""
    ranked = sorted(view.findings + view.candidates, key=lambda i: _PRIORITY.get(i.severity, 5))
    chosen: List[Item] = []
    candidates = 0
    for item in ranked:
        if len(chosen) == BRIEF_LIMITS["items"]:
            break
        if item.kind == REVIEW_CANDIDATE:
            if candidates == BRIEF_LIMITS["candidates"]:
                continue
            candidates += 1
        chosen.append(item)
    return chosen, len(ranked) - len(chosen)


def top(items: List[Item], limit: int) -> Tuple[List[Item], int]:
    """The first `limit` items and how many were left out."""
    return items[:limit], max(0, len(items) - limit)


def _coverage(result: Any, is_project: bool) -> Dict[str, int]:
    """Files analyzed, excluded, unsupported, failed and not fully measured."""
    if not is_project:
        return {"analyzed": 1}
    coverage = getattr(result, "scan_coverage", None) or {}
    return {
        key: int((coverage.get(key) or {}).get("total", 0) or 0)
        for key in ("analyzed", "excluded", "unsupported", "failed", "unmeasured")
    }


def _languages(result: Any) -> List[Tuple[str, int]]:
    """(label, analyzed files) per language that has any (scan_coverage.analyzed)."""
    from slop_detector import language_registry

    analyzed = (getattr(result, "scan_coverage", None) or {}).get("analyzed") or {}
    labels = [("python", "Python")] + [(a.name, a.label) for a in language_registry.languages()]
    return [(label, int(analyzed[name])) for name, label in labels if analyzed.get(name)]


def _coverage_notes(result: Any) -> List[str]:
    from slop_detector.renderer_glossary import capability_notes, incomplete_notes

    coverage = getattr(result, "scan_coverage", None) or {}
    if not coverage:
        return []
    return capability_notes(coverage) + incomplete_notes(coverage)


def _file_row(f: Any) -> Tuple[str, Optional[float], str, int]:
    """(path, score, status, item count) of one file. The score is the one the
    project score counts (core_project.result_slop_score): a Python file's
    deficit_score, an adapter's slop_score; N/A only when it has neither."""
    score = getattr(f, "deficit_score", None)
    if score is None:
        score = getattr(f, "slop_score", None)
    return (
        str(getattr(f, "file_path", "")),
        None if score is None else float(score),
        _value(getattr(f, "status", "")).upper(),
        len(_issues(f)),
    )


def _file_results(result: Any) -> List[Any]:
    from slop_detector.language_registry import all_file_results

    return all_file_results(result)


def _value(raw: Any) -> str:
    return str(getattr(raw, "value", raw) or "")


def _score(result: Any, is_project: bool) -> Optional[float]:
    if not score_is_valid(result):
        return None
    return float(result.weighted_deficit_score if is_project else result.deficit_score)


def _status(result: Any, is_project: bool) -> str:
    if not score_is_valid(result):
        return "NOT EVALUATED"
    return _value(result.overall_status if is_project else result.status).upper()


def _measurement(result: Any, is_project: bool) -> str:
    """The pattern channel: COMPLETE / PARTIAL / NO_MEASUREMENT for a project
    (`scan_coverage.measurement_state`), COMPLETE or PARTIAL for a file."""
    if is_project:
        return str(
            (getattr(result, "scan_coverage", None) or {}).get("measurement_state", "COMPLETE")
        )
    return "PARTIAL" if getattr(result, "pattern_errors", None) else "COMPLETE"


def _not_parsed(result: Any, files: List[Any]) -> List[str]:
    root = str(getattr(result, "project_path", None) or Path(result.file_path).parent)
    return sorted(short_path(f.file_path, root) for f in files if is_parse_error(f))


def _binding(f: Any) -> Dict[str, str]:
    """The scan-time hash and its origin, shared by every item of the file."""
    return {
        "source_sha256": str(getattr(f, "source_sha256", "") or ""),
        "content_origin": str(getattr(f, "content_origin", "") or ""),
    }


def _merged_claims(f: Any) -> Dict[Tuple[str, int], Any]:
    return {
        (rule, int(_field(c, "line", 0) or 0)): c
        for c in (getattr(f, "claim_findings", None) or [])
        for rule in (_field(c, "same_cause_as", None) or [])
    }


def _pattern_item(path: str, issue: Any, claim: Any, binding: Dict[str, str]) -> Item:
    message = str(getattr(issue, "message", ""))
    if claim is not None:
        message += f"; also breaks its docstring: {_field(claim, 'evidence')}"
    return Item(
        kind=FINDING,
        rule=str(getattr(issue, "pattern_id", "")),
        severity=_issue_severity(issue),
        file=path,
        line=int(getattr(issue, "line", 0) or 0),
        message=message,
        suggestion=str(getattr(issue, "suggestion", "") or ""),
        promise=_promise(claim),
        symbol=getattr(issue, "symbol", None),
        subject=getattr(issue, "subject", None),
        fingerprint=getattr(issue, "fingerprint", None),
        locator=getattr(issue, "locator", None),
        **binding,
    )


def _issues(f: Any) -> List[Any]:
    """A Python result's pattern issues, or a JS/TS or Go result's issues."""
    if hasattr(f, "pattern_issues"):
        return list(getattr(f, "pattern_issues", None) or [])
    return list(getattr(f, "issues", None) or [])


def _pattern_items(f: Any) -> List[Item]:
    path, binding, merged = str(getattr(f, "file_path", "")), _binding(f), _merged_claims(f)
    return [
        _pattern_item(
            path,
            issue,
            merged.get(
                (str(getattr(issue, "pattern_id", "")), int(getattr(issue, "line", 0) or 0))
            ),
            binding,
        )
        for issue in _issues(f)
    ]


def file_items(f: Any) -> List[Item]:
    """Every item of one file result: its findings, then its candidates."""
    return _pattern_items(f) + _candidate_items(f)


def uncounted_items(f: Any) -> List[Tuple[Item, Optional[Item], List[str]]]:
    """The findings of a Python result that add nothing to its score penalty
    (core_scoring.scored_issues), each with the one that counts for it (None: a finding
    about the environment) and the import names and package of the two."""
    from slop_detector.core_scoring import counted_for, scored_issues

    issues = _issues(f)
    items = _pattern_items(f)
    item_of = {id(issue): item for item, issue in zip(items, issues)}
    scored = scored_issues(issues)
    counts = {id(issue) for issue in scored}
    found: List[Tuple[Item, Optional[Item], List[str]]] = []
    for issue in issues:
        if id(issue) not in counts:
            other, about = counted_for(issue, scored)
            found.append((item_of[id(issue)], item_of[id(other)] if other else None, about))
    return found


def _promise(claim: Any) -> Optional[Dict[str, Any]]:
    if claim is None:
        return None
    return claim.to_dict() if hasattr(claim, "to_dict") else dict(claim)


def _field(obj: Any, name: str, default: Any = "") -> Any:
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _semantic_item(path: str, c: Any, binding: Mapping[str, Any]) -> Item:
    inputs = [str(n) for n in (_field(c, "inputs", None) or [])]
    return Item(
        kind=REVIEW_CANDIDATE,
        rule=str(_field(c, "kind")),
        severity="",
        file=path,
        line=int(_field(c, "line", 0) or 0),
        message=f"{_field(c, 'function')}{_inputs(c)}: {_field(c, 'evidence')}".rstrip(": "),
        symbol=str(_field(c, "function")) or None,
        subject=",".join(inputs) or None,
        fingerprint=_field(c, "fingerprint", None),
        locator=_field(c, "locator", None),
        **binding,
    )


def _claim_item(path: str, c: Any, binding: Dict[str, str]) -> Item:
    return Item(
        kind=REVIEW_CANDIDATE,
        rule=str(_field(c, "kind")),
        severity="",
        file=path,
        line=int(_field(c, "line", 0) or 0),
        message=f"{_field(c, 'function')}: {_field(c, 'evidence')}",
        suggestion=str(_field(c, "resolves")),
        promise=_promise(c),
        symbol=str(_field(c, "function")) or None,
        subject=str(_field(c, "claim_kind")) or None,
        **binding,
    )


def _candidate_items(f: Any) -> List[Item]:
    path, binding = str(getattr(f, "file_path", "")), _binding(f)
    semantic = [
        _semantic_item(path, c, binding) for c in (getattr(f, "semantic_findings", None) or [])
    ]
    claims = [
        _claim_item(path, c, binding)
        for c in (getattr(f, "claim_findings", None) or [])
        if not _field(c, "same_cause_as", None)
    ]
    return semantic + claims


def _inputs(c: Any) -> str:
    """The values a semantic result is about (`input_never_used`: the unused
    parameters; `effect_never_runs`: the callee), named so the item can be acted on."""
    names = _field(c, "inputs", None) or []
    return f" [{', '.join(str(n) for n in names)}]" if names else ""


def _semantic_state(files: List[Any]) -> SemanticState:
    """Files per state (a file without the channel, JS / Go, is not counted);
    MEASURED only when every counted file was measured. A file not measured
    carries no function counts."""
    states: Dict[str, int] = {}
    functions = unknown = 0
    reasons: Dict[str, int] = {}
    by_language: Dict[str, Dict[str, Any]] = {}
    for f in files:
        coverage = getattr(f, "semantic_coverage", None) or {}
        state = coverage.get("state")
        if not state:
            continue
        lang = by_language.setdefault(_semantic_language(f), {"files": {}, "reasons": {}})
        if state != NOT_APPLICABLE:  # out of the channel's scope (a JS/TS test file)
            states[state] = states.get(state, 0) + 1
        lang["files"][state] = lang["files"].get(state, 0) + 1
        if coverage.get("reason"):
            lang["reasons"][coverage["reason"]] = lang["reasons"].get(coverage["reason"], 0) + 1
        functions += int(coverage.get("functions", 0) or 0)
        unknown += int((coverage.get("effect_states") or {}).get("EFFECT_UNKNOWN", 0) or 0)
        # JS/TS: functions its rules could not decide, each counted once (js_semantic)
        unknown += int(coverage.get("undecided_functions", 0) or 0)
        for reason, n in (coverage.get("unknown_reasons") or {}).items():
            reasons[reason] = reasons.get(reason, 0) + int(n)
    for lang in by_language.values():
        lang["state"] = _overall({k: n for k, n in lang["files"].items() if k != NOT_APPLICABLE})
    return SemanticState(
        state=_overall(states),
        files=states,
        functions=functions,
        unknown=unknown,
        unknown_reasons=reasons,
        languages=dict(sorted(by_language.items())),
    )


def language_states(view: Any) -> Optional[str]:
    """`python MEASURED; javascript UNMEASURED (no_rules 3)`: the hollow channel per
    language, or None when Python is the only language it reads (the total says it)."""
    languages = view.semantic.languages
    if set(languages) <= {"python"}:
        return None
    parts = []
    for name, lang in languages.items():
        why = ", ".join(f"{k} {v}" for k, v in sorted(lang["reasons"].items()))
        parts.append(f"{name} {lang['state']}" + (f" ({why})" if why else ""))
    return "; ".join(parts)


def _semantic_language(f: Any) -> str:
    """The hollow channel a file result belongs to: JS and TS share one."""
    language = str(getattr(f, "language", "") or "python")
    return "javascript" if language in ("javascript", "typescript") else language


def _claim_state(files: List[Any]) -> ClaimState:
    """Files per state (a file without the channel is not counted); claims
    counted over the measured files only."""
    states: Dict[str, int] = {}
    counts = {key: 0 for key in CLAIM_COUNTS}
    reasons: Dict[str, int] = {}
    for f in files:
        coverage = getattr(f, "claim_coverage", None) or {}
        state = coverage.get("state")
        if not state:
            continue
        states[state] = states.get(state, 0) + 1
        for key in CLAIM_COUNTS:
            value = coverage.get(key, 0)
            counts[key] += sum(value.values()) if isinstance(value, dict) else int(value or 0)
        for reason, n in (coverage.get("undecided_by_reason") or {}).items():
            reasons[reason] = reasons.get(reason, 0) + int(n)
    return ClaimState(
        state=_overall(states), files=states, counts=counts, undecided_by_reason=reasons
    )


def _overall(states: Dict[str, int]) -> str:
    if not states:
        return NOT_APPLICABLE
    if len(states) == 1:
        return next(iter(states))
    return "PARTIAL"


def _tell_apart(items: List[Item]) -> List[Item]:
    """Tag the items that share a file, a line and a rule with their locator
    (the scan's own address: a column for JS/TS and Rust, an order on the
    line where a column is not measured)."""
    shared = Counter((i.file, i.line, i.rule) for i in items)
    return [
        (
            replace(i, same_line_tag=f" ({i.locator})")
            if i.locator and shared[(i.file, i.line, i.rule)] > 1
            else i
        )
        for i in items
    ]


def where(item: Item, root: str) -> str:
    """An item's location in a human report: path:line, and its locator when
    another item of its rule is on the same line."""
    return f"{short_path(item.file, root)}:{item.line}{item.same_line_tag}"


def short_path(path: str, root: str) -> str:
    """`path` relative to the scanned root when it is inside it; a file scanned
    on its own (the root is the file) by its name, never "."."""
    try:
        relative = Path(path).resolve().relative_to(Path(root).resolve())
    except (ValueError, OSError):
        return Path(path).as_posix()
    return relative.as_posix() if relative.parts else Path(path).name
