"""Data models for SLOP detection."""

import copy
import logging as _logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# The status vocabulary lives with the bands that define it (diagnostic_bands);
# re-exported here so `from slop_detector.models import SlopStatus` keeps working.
from slop_detector.diagnostic_bands import SlopStatus  # noqa: F401
from slop_detector.language_registry import language_results

_logger = _logging.getLogger(__name__)


@dataclass
class LDRResult:
    """Logic Density Ratio result."""

    total_lines: int
    logic_lines: int
    empty_lines: int
    ldr_score: float
    grade: str
    is_abc_interface: bool = False
    is_type_stub: bool = False
    is_packaging_init: bool = False  # empty __init__.py — Python packaging convention
    # Those of empty_lines that declare rather than leave out: an empty abstract
    # method, a .pyi stub (3.24).
    declaration_lines: int = 0

    def __post_init__(self) -> None:
        if not (0.0 <= self.ldr_score <= 1.0):
            _logger.warning("LDRResult.ldr_score %.4f out of [0,1] — clamped", self.ldr_score)
            self.ldr_score = max(0.0, min(1.0, self.ldr_score))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_lines": self.total_lines,
            "logic_lines": self.logic_lines,
            "empty_lines": self.empty_lines,
            "ldr_score": self.ldr_score,
            "grade": self.grade,
            "is_abc_interface": self.is_abc_interface,
            "is_type_stub": self.is_type_stub,
            "is_packaging_init": self.is_packaging_init,
            "declaration_lines": self.declaration_lines,
        }


@dataclass
class InflationResult:
    """Inflation-to-Code Ratio result (formerly BCR)."""

    jargon_count: int
    avg_complexity: float
    inflation_score: float
    status: str
    jargon_found: List[str]
    jargon_details: List[Dict[str, Any]] = field(default_factory=list)
    justified_jargon: List[str] = field(default_factory=list)
    is_config_file: bool = False

    def __post_init__(self) -> None:
        if self.inflation_score < 0.0:
            _logger.warning(
                "InflationResult.inflation_score %.4f below 0 — clamped", self.inflation_score
            )
            self.inflation_score = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "jargon_count": self.jargon_count,
            "avg_complexity": self.avg_complexity,
            "inflation_score": self.inflation_score,
            "status": self.status,
            "jargon_found": self.jargon_found[:10],
            "jargon_details": self.jargon_details,
            "justified_jargon": self.justified_jargon[:10],
            "is_config_file": self.is_config_file,
        }


@dataclass
class DDCResult:
    """Deep Dependency Check result."""

    imported: List[str]
    actually_used: List[str]
    unused: List[str]
    fake_imports: List[str]
    type_checking_imports: List[str]
    usage_ratio: float
    grade: str
    runtime_import_count: Optional[int] = None  # the ratio's denominator
    scored_usage_ratio: Optional[float] = None  # always derived, see below

    def __post_init__(self) -> None:
        if not (0.0 <= self.usage_ratio <= 1.0):
            _logger.warning("DDCResult.usage_ratio %.4f out of [0,1] — clamped", self.usage_ratio)
            self.usage_ratio = max(0.0, min(1.0, self.usage_ratio))
        if self.runtime_import_count is None:
            used = set(self.actually_used) - set(self.type_checking_imports)
            self.runtime_import_count = len(used) + len(self.unused)
        # What the score and the gates read (3.24). A ratio of 0 says the same for
        # one unused import and for twenty, and its logarithm made either one a
        # critical file. With none used it is 1 / (n + 1), the ratio with one used
        # import more; any other ratio is scored as measured.
        count = self.runtime_import_count
        none_used = self.usage_ratio == 0.0 and count > 0
        self.scored_usage_ratio = 1.0 / (count + 1) if none_used else self.usage_ratio

    def to_dict(self) -> Dict[str, Any]:
        return {
            "imported": self.imported,
            "actually_used": self.actually_used,
            "unused": self.unused,
            "fake_imports": self.fake_imports,
            "type_checking_imports": self.type_checking_imports,
            "usage_ratio": self.usage_ratio,
            "grade": self.grade,
            "runtime_import_count": self.runtime_import_count,
            "scored_usage_ratio": self.scored_usage_ratio,
        }


@dataclass
class IgnoredFunction:
    """Function marked with @slop.ignore decorator (v2.6.3)."""

    name: str
    reason: str
    rules: List[str] = field(default_factory=list)
    lineno: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "reason": self.reason,
            "rules": self.rules,
            "lineno": self.lineno,
        }


@dataclass
class SuppressionDirective:
    """Inline comment suppression directive."""

    scope: str
    action: str
    lineno: int
    rules: List[str] = field(default_factory=list)
    source: str = "comment"
    # `fp: <reason>` after exactly one rule of a next-line directive: the user
    # declares the finding a false positive. Only the reason's hash is kept.
    declared_false_positive: bool = False
    reason_sha256: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "scope": self.scope,
            "action": self.action,
            "lineno": self.lineno,
            "rules": self.rules,
            "source": self.source,
        }
        if self.declared_false_positive:
            result["declaration"] = DECLARED_FALSE_POSITIVE
            result["reason_sha256"] = self.reason_sha256
        return result


# A suppression whose directive says the user judged the finding a false positive
# (USER_DECLARED_FALSE_POSITIVE): a user's judgment, not a verified one.
DECLARED_FALSE_POSITIVE = "user_declared_false_positive"


@dataclass
class SuppressionLedgerEntry:
    """A suppressed issue recorded for auditability."""

    file_path: str
    directive_line: int
    suppressed_line: int
    pattern_id: str
    scope: str
    matched_rule: str
    source: str = "comment"
    declared_false_positive: bool = False
    reason_sha256: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "file_path": self.file_path,
            "directive_line": self.directive_line,
            "suppressed_line": self.suppressed_line,
            "pattern_id": self.pattern_id,
            "scope": self.scope,
            "matched_rule": self.matched_rule,
            "source": self.source,
        }
        if self.declared_false_positive:
            result["declaration"] = DECLARED_FALSE_POSITIVE
            result["reason_sha256"] = self.reason_sha256
        return result


@dataclass
class MaskedIssue:
    """A framework-aware masked issue recorded for auditability."""

    file_path: str
    masked_line: int
    pattern_id: str
    framework: str
    rule_id: str
    reason: str
    source: str = "framework_masking"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_path": self.file_path,
            "masked_line": self.masked_line,
            "pattern_id": self.pattern_id,
            "framework": self.framework,
            "rule_id": self.rule_id,
            "reason": self.reason,
            "source": self.source,
        }


@dataclass
class FileAnalysis:
    """Complete file analysis result."""

    file_path: str
    ldr: LDRResult
    inflation: InflationResult
    ddc: DDCResult
    deficit_score: float
    status: SlopStatus
    warnings: List[str] = field(default_factory=list)
    pattern_issues: List[Any] = field(default_factory=list)  # v2.1: Pattern issues
    docstring_inflation: Any = None  # v2.2: Docstring inflation analysis
    hallucination_deps: Any = None  # v2.2: Hallucinated dependencies
    context_jargon: Any = None  # v2.2: Context-based jargon validation
    ignored_functions: List[IgnoredFunction] = field(default_factory=list)  # v2.6.3
    suppression_directives: List[SuppressionDirective] = field(default_factory=list)
    suppression_ledger: List[SuppressionLedgerEntry] = field(default_factory=list)
    masked_issues: List[MaskedIssue] = field(default_factory=list)
    ml_score: Any = None  # v2.8.0: Optional ML secondary signal (MLScore | None)
    ml_scoring: Dict[str, Any] = field(default_factory=dict)
    # v3.0: Distributional Code Fingerprint — P(node_type | file) over AST node types.
    # Genuine probability distribution. Used for information-theoretic slop distance.
    dcf: Dict[str, float] = field(default_factory=dict)
    # v3.7.6 (SLOP-003): per-dimension attribution of deficit_score so users
    # can answer "why is my clean-status file not 0?" without reading findings.
    # Fields: ldr_penalty, inflation_penalty, ddc_penalty, purity_penalty,
    # pattern_hits, total. Sum of penalty fields equals total within 0.01.
    deficit_breakdown: Dict[str, float] = field(default_factory=dict)
    # Imports of installed packages whose existence could not be shown statically
    # (phantom_member's unknowns). Evidence only: never scored.
    unverified_imports: List[Dict[str, Any]] = field(default_factory=list)
    # Applicability: the file's role and the metrics its role (or --patterns-only)
    # leaves out of deficit_score. Consumers must not re-judge a skipped metric.
    file_role: str = "source"
    skipped_metrics: List[str] = field(default_factory=list)
    # Conditions reported beside the status band; they never replace it
    # (dependency_noise, parse_error).
    flags: List[str] = field(default_factory=list)
    # What the import findings were judged against besides the file: the dependency
    # declarations, the module structure and the environment (evidence_binding). Of this
    # scan, not of the file: not serialized.
    import_context: str = ""
    # Patterns that raised on this file: not findings, but the file was not
    # fully measured ({pattern_id, error_type, state: "unmeasured"}).
    pattern_errors: List[Dict[str, str]] = field(default_factory=list)
    # Facts from the module's closed call graph (slop_detector.semantic).
    # Evidence only: never scored.
    semantic_findings: List[Any] = field(default_factory=list)
    # What that channel decided: {state: MEASURED | SKIPPED | UNMEASURED, ...};
    # empty when it did not run (a non-Python file, a legacy cache entry).
    semantic_coverage: Dict[str, Any] = field(default_factory=dict)
    # Docstring promises against the body (slop_detector.claim_findings):
    # review candidates, never scored; coverage counts every claim by state.
    claim_findings: List[Any] = field(default_factory=list)
    claim_coverage: Dict[str, Any] = field(default_factory=dict)
    # SHA-256 of the bytes this result was computed from; "" when unknown
    # (a result made before the field existed). Reports bind items to it.
    source_sha256: str = ""
    # What source_sha256 hashes: "file_bytes" (the file as read), "string_utf8"
    # (a string given to analyze_code_string, UTF-8 encoded); "" when unknown.
    content_origin: str = ""

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "file_path": self.file_path,
            "ldr": self.ldr.to_dict(),
            "inflation": self.inflation.to_dict(),
            "ddc": self.ddc.to_dict(),
            "deficit_score": self.deficit_score,
            "status": self.status.value,
            "warnings": self.warnings,
            "pattern_issues": [
                issue.to_dict() if hasattr(issue, "to_dict") else str(issue)
                for issue in self.pattern_issues
            ],
        }
        if self.docstring_inflation:
            result["docstring_inflation"] = (
                self.docstring_inflation.to_dict()
                if hasattr(self.docstring_inflation, "to_dict")
                else self.docstring_inflation
            )
        if self.hallucination_deps:
            result["hallucination_deps"] = (
                self.hallucination_deps.to_dict()
                if hasattr(self.hallucination_deps, "to_dict")
                else self.hallucination_deps
            )
        if self.context_jargon:
            result["context_jargon"] = (
                self.context_jargon.to_dict()
                if hasattr(self.context_jargon, "to_dict")
                else self.context_jargon
            )
        if self.ignored_functions:
            result["ignored_functions"] = [f.to_dict() for f in self.ignored_functions]
        if self.suppression_directives:
            result["suppression_directives"] = [d.to_dict() for d in self.suppression_directives]
        if self.suppression_ledger:
            result["suppression_ledger"] = [e.to_dict() for e in self.suppression_ledger]
        if self.masked_issues:
            result["masked_issues"] = [item.to_dict() for item in self.masked_issues]
        if self.ml_score is not None:
            result["ml_score"] = (
                self.ml_score.to_dict() if hasattr(self.ml_score, "to_dict") else self.ml_score
            )
        if self.ml_scoring:
            result["ml_scoring"] = self.ml_scoring
        if self.dcf:
            result["dcf"] = self.dcf
        if self.deficit_breakdown:
            result["deficit_breakdown"] = self.deficit_breakdown
        result["unverified_imports"] = list(self.unverified_imports)
        result["file_role"] = self.file_role
        result["skipped_metrics"] = list(self.skipped_metrics)
        result["flags"] = list(self.flags)
        result["pattern_errors"] = [dict(item) for item in self.pattern_errors]
        result["semantic_findings"] = [item.to_dict() for item in self.semantic_findings]
        result["semantic_coverage"] = {
            key: dict(value) if isinstance(value, dict) else value
            for key, value in self.semantic_coverage.items()
        }
        result["claim_findings"] = [item.to_dict() for item in self.claim_findings]
        result["claim_coverage"] = copy.deepcopy(self.claim_coverage)
        result["source_sha256"] = self.source_sha256
        result["content_origin"] = self.content_origin
        return result


@dataclass
class PriorityHotspot:
    """Prioritized project-level file hotspot."""

    file_path: str
    deficit_score: float
    churn_count: int = 0
    churn_score: float = 0.0
    coverage_ratio: Optional[float] = None
    priority_score: float = 0.0
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_path": self.file_path,
            "deficit_score": self.deficit_score,
            "churn_count": self.churn_count,
            "churn_score": self.churn_score,
            "coverage_ratio": self.coverage_ratio,
            "priority_score": self.priority_score,
            "reasons": self.reasons,
        }


@dataclass
class ProjectAnalysis:
    """Project-level analysis result."""

    project_path: str
    total_files: int
    deficit_files: int
    clean_files: int
    avg_deficit_score: float
    weighted_deficit_score: float
    avg_ldr: float
    avg_inflation: float
    avg_ddc: float
    overall_status: SlopStatus
    file_results: List[FileAnalysis] = field(default_factory=list)
    # Phase 3b: JS/TS analysis results (JSFileAnalysis objects)
    js_file_results: List[Any] = field(default_factory=list)
    # Phase 3c: Go analysis results (GoFileAnalysis objects)
    go_file_results: List[Any] = field(default_factory=list)
    # Rust analysis results (RustFileAnalysis objects)
    rust_file_results: List[Any] = field(default_factory=list)
    # v3.0: structural coherence — max H0 persistence (MST-based) over file DCFs.
    # 1.0 = all files structurally uniform. Low = distinct structural clusters (AI/human mix signal).
    structural_coherence: float = 1.0
    coherence_level: str = "none"  # "vr_structural" | "vr_structural_approx" | "none"
    suppressed_issue_count: int = 0
    suppression_ledger: List[SuppressionLedgerEntry] = field(default_factory=list)
    priority_hotspots: List[PriorityHotspot] = field(default_factory=list)
    churn_analysis_available: bool = False
    coverage_analysis_available: bool = False
    # Pattern findings are evidence independent of the weighted deficit status.
    # This prevents a clean aggregate score from being read as a zero-finding scan.
    finding_summary: Dict[str, Any] = field(default_factory=dict)
    # Discovery scope is separate from analysis quality: users need to know
    # which candidate files were analyzed or excluded before reading a score.
    scan_coverage: Dict[str, Any] = field(default_factory=dict)
    ml_scoring: Dict[str, Any] = field(default_factory=dict)
    # Python files that could not be parsed: scored 100, weighted by their line
    # count, and left out of the metric averages.
    parse_error_files: int = 0
    # Since 3.24.0: the share of code lines in files whose LDR is below
    # thresholds.ldr.acceptable, and those files ({file, lines, ldr, share}).
    ldr_low_density_share: float = 0.0
    ldr_low_density_files: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        # Local import keeps the data model free of presentation deps at module
        # load. next_steps / project_metric_rows are pure semantic helpers (no
        # rich/markdown) so machine consumers (JSON, agent route, MCP) receive
        # the same actionable plan and metric semantics a human reader gets.
        from slop_detector.finding_summary import get_finding_summary
        from slop_detector.renderer_glossary import next_steps, project_metric_rows

        return {
            "project_path": self.project_path,
            "total_files": self.total_files,
            "deficit_files": self.deficit_files,
            "clean_files": self.clean_files,
            "avg_deficit_score": self.avg_deficit_score,
            "weighted_deficit_score": self.weighted_deficit_score,
            "avg_ldr": self.avg_ldr,
            "ldr_low_density_share": self.ldr_low_density_share,
            "ldr_low_density_files": self.ldr_low_density_files,
            "avg_inflation": self.avg_inflation,
            "avg_ddc": self.avg_ddc,
            "overall_status": self.overall_status.value,
            "structural_coherence": round(self.structural_coherence, 4),
            "coherence_level": self.coherence_level,
            "suppressed_issue_count": self.suppressed_issue_count,
            "suppression_ledger": [e.to_dict() for e in self.suppression_ledger],
            "priority_hotspots": [h.to_dict() for h in self.priority_hotspots],
            "churn_analysis_available": self.churn_analysis_available,
            "coverage_analysis_available": self.coverage_analysis_available,
            "finding_summary": get_finding_summary(self),
            "scan_coverage": self.scan_coverage,
            "ml_scoring": self.ml_scoring,
            "parse_error_files": self.parse_error_files,
            # Machine-readable guidance (same source as the human report; OSOT):
            # next_steps = deterministic prioritized action plan,
            # metric_guide = per-metric value/healthy-direction/plain meaning.
            "next_steps": next_steps(self),
            "metric_guide": project_metric_rows(self),
            "file_results": [r.to_dict() for r in self.file_results],
            # One key per registered language (language_registry), in its order.
            **{
                adapter.result_key: [r.to_dict() if hasattr(r, "to_dict") else r for r in results]
                for adapter, results in language_results(self)
            },
        }
