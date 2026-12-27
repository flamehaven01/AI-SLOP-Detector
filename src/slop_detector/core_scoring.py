"""Pure scoring helpers used by the public :class:`SlopDetector` facade."""

from __future__ import annotations

import re
from math import exp, log
from typing import Any, Dict, List, Mapping, Optional, Tuple

from slop_detector.config import Config
from slop_detector.diagnostic_bands import classify_deficit
from slop_detector.metrics.hallucination_deps import namespace_import_names
from slop_detector.models import SlopStatus
from slop_detector.patterns.base import Issue


class SkipProxy:
    """Override a metric attribute without mutating the original result."""

    def __init__(self, wrapped: Any, **overrides: Any) -> None:
        self._wrapped = wrapped
        self._overrides = overrides

    def __getattr__(self, name: str) -> Any:
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._wrapped, name)


def scored_usage_ratio(ddc: Any) -> float:
    """The DDC ratio the score and the gates read (DDCResult); a stand-in that
    carries only the measured ratio is read as that ratio."""
    scored = getattr(ddc, "scored_usage_ratio", None)
    return float(ddc.usage_ratio if scored is None else scored)


def _weighted_losses(
    weights: Mapping[str, float], ldr: Any, inflation_normalized: float, ddc: Any, purity: float
) -> Tuple[float, float, float, float]:
    """What LDR, inflation, DDC and purity each take from the score, as a weighted log loss.
    A dimension at 0 counts as 1e-4: the logarithm of 0 does not exist."""
    return (
        -weights["ldr"] * log(max(1e-4, ldr.ldr_score)),
        -weights["inflation"] * log(max(1e-4, 1.0 - inflation_normalized)),
        -weights["ddc"] * log(max(1e-4, scored_usage_ratio(ddc))),
        -weights["purity"] * log(max(1e-4, purity)),
    )


def _total_weight(weights: Mapping[str, float]) -> float:
    return weights["ldr"] + weights["inflation"] + weights["ddc"] + weights["purity"]


def compute_gqg(
    weights: Mapping[str, float], ldr: Any, inflation_normalized: float, ddc: Any, purity: float
) -> float:
    """Return the weighted geometric quality gate for the four score dimensions."""
    ldr_loss, inf_loss, ddc_loss, pur_loss = _weighted_losses(
        weights, ldr, inflation_normalized, ddc, purity
    )
    return exp(-(ldr_loss + inf_loss + ddc_loss + pur_loss) / _total_weight(weights))


def build_metric_warnings(
    ldr: Any,
    inflation: Any,
    ddc: Any,
    skip: frozenset = frozenset(),
    ldr_thresholds: Mapping[str, float] = Config.DEFAULT_CONFIG["thresholds"]["ldr"],
) -> List[str]:
    """Generate threshold warnings for metrics that apply to a file role."""
    warnings: List[str] = []
    if "ldr" not in skip:
        if ldr.ldr_score < ldr_thresholds["critical"]:
            warnings.append(f"CRITICAL: Logic density only {ldr.ldr_score:.2%}")
        elif ldr.ldr_score < ldr_thresholds["acceptable"]:
            warnings.append(f"WARNING: Low logic density {ldr.ldr_score:.2%}")
    if "inflation" not in skip:
        if inflation.inflation_score > 1.0:
            warnings.append(f"CRITICAL: Inflation ratio {inflation.inflation_score:.2f}")
        elif inflation.inflation_score > 0.5:
            warnings.append(f"WARNING: High inflation ratio {inflation.inflation_score:.2f}")
    if "ddc" not in skip:
        if scored_usage_ratio(ddc) < 0.50:
            warnings.append(f"CRITICAL: Only {ddc.usage_ratio:.2%} of imports used")
        elif scored_usage_ratio(ddc) < 0.70:
            warnings.append(f"WARNING: Low import usage {ddc.usage_ratio:.2%}")
        if ddc.fake_imports:
            warnings.append(f"FAKE IMPORTS: {', '.join(ddc.fake_imports)}")
    return warnings


# Version of the rules below that decide which findings add to the pattern penalty.
# 3.18: provider_conflict and undeclared_dependency (docs/IMPORT_PROVIDER_RESOLUTION.md);
# 3.24: the same two rules for every import-evidence finding they fit (scored_issues). Every
# finding outside those rules weighs as before.
SCORE_CONTRACT_VERSION = "3.24"

# What these report is the environment a declared dependency is missing from or differs in.
_ENVIRONMENT_RULES = frozenset({"provider_conflict", "runtime_unavailable_dependency"})
# Reported on every line that imports the package; the cause is the package.
_PACKAGE_RULES = frozenset(
    {
        "phantom_import",
        "undeclared_dependency",
        "undeclared_optional_dependency",
        "runtime_unavailable_dependency",
        "declared_outside_primary_metadata",
    }
)


def _package(issue: Issue) -> str:
    """The package an import finding is about: the identified distribution, else the
    top-level import name (the full name below a namespace, where each submodule can
    come from another distribution)."""
    evidence = issue.evidence or {}
    if evidence.get("provider"):
        return re.sub(r"[-_.]+", "-", str(evidence["provider"])).lower()
    name = str(evidence.get("import_name") or issue.subject)
    top = name.split(".")[0]
    return name if top in namespace_import_names() else top


_SEVERITY_WEIGHTS = {"critical": 10.0, "high": 5.0, "medium": 2.0, "low": 1.0}


def _weight(issue: Issue) -> float:
    return _SEVERITY_WEIGHTS.get(issue.severity.value, 1.0)


def scored_issues(issues: List[Issue]) -> List[Issue]:
    """The findings that add to the penalty; every finding is still reported.

    - deep_nesting at the location of a nested_complexity finding (the same function) adds
      nothing: nested_complexity is that deep nesting plus a complexity condition;
    - a finding about the environment (_ENVIRONMENT_RULES) seen only on the analyzer's
      machine is diagnostic: a machine that differs from the project's is not a defect of
      the code, and the score of one tree would depend on where it is analyzed;
    - an import finding (_PACKAGE_RULES) counts once per rule, file and package, with its
      highest severity: one missing declaration is one cause, however many lines import it.
    """
    composite = {
        (issue.file, issue.line, issue.column)
        for issue in issues
        if issue.pattern_id == "nested_complexity"
    }
    charged: Dict[Any, int] = {}  # cause -> its place in `scored`
    scored: List[Issue] = []
    for issue in issues:
        if (
            issue.pattern_id == "deep_nesting"
            and (issue.file, issue.line, issue.column) in composite
        ):
            continue
        if (
            issue.pattern_id in _ENVIRONMENT_RULES
            and (issue.evidence or {}).get("environment") == "analyzer"
        ):
            continue
        if issue.pattern_id in _PACKAGE_RULES:
            cause = (issue.pattern_id, str(issue.file), _package(issue))
            if cause in charged:
                place = charged[cause]
                if _weight(issue) > _weight(scored[place]):
                    scored[place] = issue
                continue
            charged[cause] = len(scored)
        scored.append(issue)
    return scored


def counted_for(issue: Issue, scored: List[Issue]) -> Tuple[Optional[Issue], List[str]]:
    """For a finding scored_issues leaves out: the scored one that stands for it, and for an
    import finding the import name of each and the package they share."""
    for other in scored:
        if issue.pattern_id == "deep_nesting":
            if other.pattern_id == "nested_complexity" and other.line == issue.line:
                return other, []
        elif (other.pattern_id, _package(other)) == (issue.pattern_id, _package(issue)):
            return other, [str(issue.subject), str(other.subject), _package(issue)]
    return None, []


def calculate_pattern_penalty(issues: List[Issue]) -> float:
    """Return the capped additive penalty for pattern severities (see scored_issues for the
    findings that do not add). The findings, their severities and the purity dimension
    are unchanged.
    """
    return min(sum(_weight(issue) for issue in scored_issues(issues)), 50.0)


def compute_deficit_breakdown(
    weights: Mapping[str, float],
    ldr: Any,
    inflation_normalized: float,
    ddc: Any,
    purity: float,
    base_deficit_score: float,
    deficit_score: float,
) -> Dict[str, float]:
    """Attribute a geometric deficit to score dimensions by log-loss share."""
    total_w = _total_weight(weights)
    ldr_loss, inf_loss, ddc_loss, pur_loss = _weighted_losses(
        weights, ldr, inflation_normalized, ddc, purity
    )
    total_loss = (ldr_loss + inf_loss + ddc_loss + pur_loss) / total_w

    if total_loss > 1e-9:
        ldr_share = (ldr_loss / total_w) / total_loss
        inf_share = (inf_loss / total_w) / total_loss
        ddc_share = (ddc_loss / total_w) / total_loss
        pur_share = (pur_loss / total_w) / total_loss
    else:
        ldr_share = inf_share = ddc_share = pur_share = 0.0

    effective_pattern = max(0.0, deficit_score - base_deficit_score)
    return {
        "ldr_penalty": round(ldr_share * base_deficit_score, 4),
        "inflation_penalty": round(inf_share * base_deficit_score, 4),
        "ddc_penalty": round(ddc_share * base_deficit_score, 4),
        "purity_penalty": round(pur_share * base_deficit_score, 4),
        "pattern_hits": round(effective_pattern, 4),
        "total": round(deficit_score, 4),
    }


def calculate_slop_status(
    weights: Mapping[str, float],
    ldr: Any,
    inflation: Any,
    ddc: Any,
    pattern_issues: Optional[List[Issue]] = None,
    skip: frozenset = frozenset(),
    ldr_thresholds: Mapping[str, float] = Config.DEFAULT_CONFIG["thresholds"]["ldr"],
) -> tuple[float, SlopStatus, List[str], Dict[str, float]]:
    """Calculate the deterministic score, status, warnings, and attribution."""
    pattern_issues = pattern_issues or []
    inflation_normalized = (
        min(inflation.inflation_score, 2.0) / 2.0
        if inflation.inflation_score != float("inf")
        else 1.0
    )
    if "inflation" in skip:
        inflation_normalized = 0.0

    critical_patterns = [issue for issue in pattern_issues if issue.severity.value == "critical"]
    high_patterns = [issue for issue in pattern_issues if issue.severity.value == "high"]
    purity = exp(-0.5 * len(critical_patterns))
    effective_ldr = SkipProxy(ldr, ldr_score=1.0) if "ldr" in skip else ldr
    effective_ddc = (
        SkipProxy(ddc, usage_ratio=1.0, scored_usage_ratio=1.0) if "ddc" in skip else ddc
    )

    gqg = compute_gqg(weights, effective_ldr, inflation_normalized, effective_ddc, purity)
    base_deficit_score = 100 * (1 - gqg)
    deficit_score = min(base_deficit_score + calculate_pattern_penalty(pattern_issues), 100.0)
    deficit_breakdown = compute_deficit_breakdown(
        weights,
        effective_ldr,
        inflation_normalized,
        effective_ddc,
        purity,
        base_deficit_score,
        deficit_score,
    )
    warnings = build_metric_warnings(ldr, inflation, ddc, skip, ldr_thresholds)
    if critical_patterns:
        warnings.append(f"PATTERNS: {len(critical_patterns)} critical issues found")
    if high_patterns:
        warnings.append(f"PATTERNS: {len(high_patterns)} high-severity issues found")

    # The status is the canonical band of the score, nothing else; conditions
    # such as dependency noise are flags beside it (diagnostic_flags).
    status = classify_deficit(deficit_score)
    return deficit_score, status, warnings, deficit_breakdown


def diagnostic_flags(
    inflation: Any,
    ddc: Any,
    pattern_issues: Optional[List[Issue]] = None,
    skip: frozenset = frozenset(),
) -> List[str]:
    """Orthogonal conditions reported beside the band; they never change it.

    dependency_noise: almost no imports are used (DDC < 0.20) while there are no
    critical findings and no inflation failure, so the score is mostly
    dependency bookkeeping.
    """
    flags: List[str] = []
    critical = any(issue.severity.value == "critical" for issue in pattern_issues or [])
    if (
        "ddc" not in skip
        and ddc.usage_ratio < 0.20
        and not critical
        and inflation.inflation_score <= 1.0
    ):
        flags.append("dependency_noise")
    return flags
