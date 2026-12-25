"""Core SLOP detector with improved architecture."""

from __future__ import annotations

import ast
import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from slop_detector import language_registry as registry
from slop_detector import semantic
from slop_detector.analysis_cache import (
    CACHE_ENGINE_VERSION,
    FileAnalysisCache,
    fingerprint_config,
    names_another_file,
    session_cache,
)
from slop_detector.ast_index import shared_walks
from slop_detector.claim_findings import claim_analysis, fully_measured
from slop_detector.config import Config
from slop_detector.core_project import (
    build_project_analysis,
    collect_project_scan_coverage,
    create_empty_project_analysis,
    create_error_analysis,
    discover_supported_files,
    ignore_reason,
    is_result_non_clean,
    project_walk_scope,
    record_analysis_failure,
    result_ldr_score,
    result_slop_score,
    result_status_value,
    result_total_lines,
    set_analyzed_scan_counts,
    should_ignore,
)
from slop_detector.core_scoring import (
    build_metric_warnings,
    calculate_pattern_penalty,
    calculate_slop_status,
    compute_deficit_breakdown,
    compute_gqg,
    diagnostic_flags,
)
from slop_detector.core_topology import (
    compute_coherence_vr,
    compute_coherence_vr_exact,
    compute_dcf,
    deterministic_sample_indices,
    js_divergence,
)
from slop_detector.environment_resolution import environment_fingerprint, installed_reads
from slop_detector.file_role import classify_file, is_static_literal_module
from slop_detector.finding_identity import locate
from slop_detector.ignore_handler import IgnoreHandler
from slop_detector.masking import FrameworkMasker
from slop_detector.metrics import DDCCalculator, InflationCalculator, LDRCalculator
from slop_detector.metrics.context_jargon import ContextJargonDetector
from slop_detector.metrics.docstring_inflation import DocstringInflationDetector
from slop_detector.metrics.hallucination_deps import HallucinationDepsDetector
from slop_detector.models import (
    FileAnalysis,
    IgnoredFunction,
    MaskedIssue,
    ProjectAnalysis,
    SlopStatus,
    SuppressionDirective,
    SuppressionLedgerEntry,
)
from slop_detector.path_facts import PathFacts, facts_for, path_facts
from slop_detector.patterns import get_all_patterns
from slop_detector.patterns.base import Issue
from slop_detector.patterns.ignored_parameter import comprehension_inlining
from slop_detector.patterns.registry import PatternRegistry
from slop_detector.prioritization import ProjectPrioritizer
from slop_detector.project_context import fingerprint_for_roots, project_context_scope
from slop_detector.project_resolution import no_location_scope, resolution_roots, scan_root_scope
from slop_detector.rust_scan import discover_project_files
from slop_detector.service.events import ScanObserver, ScanProgress
from slop_detector.suppression_handler import SuppressionHandler

logger = logging.getLogger(__name__)


def _semantic_channel(tree: ast.AST, skip, file_path: str) -> tuple:
    """(findings, coverage). A failure leaves the file analysed and says so:
    no findings, state UNMEASURED; it is never read as "nothing found"."""
    if "patterns" in skip:
        return [], {"state": "SKIPPED"}
    inlining: list = []

    def inline():
        # Read only when a comprehension snapshot needs the target's Python version.
        if not inlining:
            inlining.append(comprehension_inlining(file_path))
        return inlining[0]

    try:
        return semantic.semantic_analysis(tree, inline)
    except Exception as e:  # RecursionError on a deep tree, an analysis defect
        logger.warning(f"Semantic channel failed: {e}")
        return [], {"state": "UNMEASURED", "error_type": type(e).__name__}


def _claim_channel(tree: ast.AST, skip, facts: PathFacts, issues) -> tuple:
    """(candidates, coverage) of docstring promises against the body; a
    failure is UNMEASURED, never "no promise broken"."""
    if "patterns" in skip:
        return [], {"state": "SKIPPED"}
    try:
        return claim_analysis(tree, facts.is_test, issues)
    except Exception as e:  # RecursionError on a deep tree, an analysis defect
        logger.warning(f"Claim channel failed: {e}")
        return [], {"state": "UNMEASURED", "error_type": type(e).__name__}


def _bound(result: FileAnalysis, source_sha256: str, origin: str) -> FileAnalysis:
    """A result made without _build_file_analysis (a parse failure), bound to
    the bytes it was made from; its parse_error flag keeps it apart from a
    measured result."""
    result.source_sha256, result.content_origin = source_sha256, origin
    return result


# Prefix of the per-file error log line, by language (unchanged wording).
def _failure_label(language: str) -> str:
    """How a failed file is named in the log: "" for Python, else "<label> file "."""
    return "" if language == "python" else f"{registry.spec(language).label} file "


# Metrics left out of deficit_score under --patterns-only (advanced.patterns_only).
PATTERNS_ONLY_SKIP = frozenset({"ldr", "inflation", "ddc"})
NO_CODE_SKIP = frozenset({"ldr", "ddc"})


# What analyze_file reads as Python; a script often has no extension.
_PYTHON_SUFFIXES = frozenset({".py", ".pyi", ".pyw", ""})
# Any other extension is read when the first line runs the file with Python (deploy.cgi).
_PYTHON_SHEBANG = re.compile(rb"#!.*\bpython[0-9.]*(\s|$)")


def _is_python_script(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            return _PYTHON_SHEBANG.match(handle.readline(256)) is not None
    except OSError:
        return False


class UnsupportedLanguageError(ValueError):
    """A file that is not Python was given to the Python-file entry point."""


class SlopDetector:
    """Main SLOP detection engine with v2.1 pattern support."""

    def __init__(
        self,
        config_path: Optional[str] = None,
        model_path: Optional[str] = None,
        read_only: bool = False,
        read_environment: bool = True,
    ):
        """Initialize detector with config.

        Args:
            config_path: Path to .slopconfig.yaml (optional).
            model_path:  Path to a JSON threshold model (optional). No default:
                         without it no model is read and ML scoring is disabled.
            read_only:   Build no analysis cache (not even an empty database), so the
                         detector creates and changes none of its own state. Inside a
                         session_cache_scope it reuses that in-memory cache.
            read_environment: False when the caller already applied SLOP_CONFIG.
        """
        self.config = Config(config_path, read_environment)
        self.ldr_calc = LDRCalculator(self.config)
        self.inflation_calc = InflationCalculator(self.config)
        self.ddc_calc = DDCCalculator(self.config)
        self.docstring_inflation_detector = DocstringInflationDetector(self.config)  # v2.2
        self.hallucination_deps_detector = HallucinationDepsDetector(self.config)  # v2.2
        self.context_jargon_detector = ContextJargonDetector(self.config)  # v2.2

        # v2.1: Initialize pattern registry
        self.pattern_registry = PatternRegistry()
        self.pattern_registry.register_all(
            get_all_patterns(
                god_function_config=self.config.get_god_function_config(),
                nested_complexity_config=self.config.get_nested_complexity_config(),
                phantom_import_allowlist=self.config.get_phantom_import_allowlist(),
            )
        )
        # Disable patterns from config
        disabled = self.config.get("patterns.disabled", [])
        for pattern_id in disabled:
            self.pattern_registry.disable(pattern_id)

        # Optional ML scorer: unavailable capability is carried into reports.
        from pathlib import Path as _Path

        from slop_detector.ml.scorer import MLScorer as _MLScorer

        _mp = _Path(model_path) if model_path else None
        self._ml_scorer, availability = _MLScorer.from_model_with_status(_mp)
        self._ml_scoring = availability.to_dict()

        # Analyzers of the registered languages (language_registry), created
        # on first use only.
        self._language_analyzers: Dict[str, Any] = {}
        self._analysis_cache: Optional[FileAnalysisCache] = None
        if self.config.use_analysis_cache():
            self._analysis_cache = (
                session_cache()
                if read_only
                else FileAnalysisCache(self.config.get_analysis_cache_db())
            )
        self.project_prioritizer = ProjectPrioritizer(self.config)

    def _get_language_analyzer(self, adapter: registry.LanguageSpec):
        """The analyzer of a registered language, created on first use (avoids
        import cost when the project has none of its files)."""
        if adapter.name not in self._language_analyzers:
            options = adapter.analyzer_options(self.config)
            self._language_analyzers[adapter.name] = adapter.analyzer(**options)
        return self._language_analyzers[adapter.name]

    def _get_js_analyzer(self):
        """Backward-compatible facade: the JS/TS analyzer."""
        return self._get_language_analyzer(registry.spec("javascript"))

    def _get_go_analyzer(self):
        """Backward-compatible facade: the Go analyzer."""
        return self._get_language_analyzer(registry.spec("go"))

    @staticmethod
    def _compute_dcf(tree: ast.AST) -> Dict[str, float]:
        """Backward-compatible facade for structural fingerprint calculation."""
        return compute_dcf(tree)

    def analyze_file(self, file_path: str, root: Optional[str] = None) -> FileAnalysis:
        """
        Analyze a single Python file.

        Improvements in v2.1:
        - Pattern-based detection alongside metrics
        - Hybrid scoring (metrics + patterns)

        Called alone it reads the project's current context (dependency
        declarations, module topology); inside analyze_project it shares the
        scan's snapshot (slop_detector.project_context).

        Args:
            file_path: The file to analyze.
            root:      The scan root its path facts are relative to. Without it the
                       nearest project marker is the root (slop_detector.path_facts).

        Raises:
            UnsupportedLanguageError: the file is source of a registered language
                adapter (JS/TS, Go, Rust, ...); parsing it as Python would score a
                parse error (use analyze_language_file or analyze_project); or no
                reader reads it (text, data, another language).
        """
        adapter = registry.spec_for_suffix(Path(file_path).suffix)
        if adapter is not None:
            raise UnsupportedLanguageError(
                f"{file_path} is not Python source ({adapter.label}); use "
                f"analyze_language_file(language_registry.spec({adapter.name!r}), path) "
                "or analyze_project"
            )
        path = Path(file_path)
        if path.suffix.lower() not in _PYTHON_SUFFIXES and not _is_python_script(path):
            languages = ", ".join(spec.label for spec in registry.languages()[:-1])
            raise UnsupportedLanguageError(
                f"{file_path} is not source this detector reads: Python, {languages} and "
                f"{registry.languages()[-1].label}"
            )
        with project_context_scope(), scan_root_scope(Path(root) if root else None):
            return self._analyze_file(file_path, root)

    def _analyze_file(self, file_path: str, root: Optional[str] = None) -> FileAnalysis:
        """analyze_file inside a project-context scope."""
        path_obj = Path(file_path).resolve()
        file_path = str(path_obj)
        logger.debug(f"Analyzing: {file_path}")
        facts = facts_for(path_obj, root)
        # Path facts depend on the root, so they are part of the cache key: the
        # same file scanned under two roots must not reuse the other's result.
        # Import evidence (phantom_import, phantom_member) depends on the
        # installed environment, so a result from another environment is not reused.
        # So do the project's dependency declarations and module topology.
        project = fingerprint_for_roots(path_obj, resolution_roots(path_obj))
        context = f"env:{environment_fingerprint()}|project:{project}"
        cache_fingerprint = (
            f"{fingerprint_config(self.config.config)}|path:{facts.fingerprint()}|{context}"
        )

        stat = path_obj.stat()
        try:
            raw_bytes = path_obj.read_bytes()
        except Exception as e:
            logger.error(f"Failed to read {file_path}: {e}")
            raise
        content = raw_bytes.decode("utf-8-sig", errors="ignore")
        content_hash = hashlib.sha256(raw_bytes).hexdigest()

        cached = self._cache_hit(file_path, stat, content_hash, cache_fingerprint)
        if cached is not None:
            cached.import_context = context
            return cached

        # Parse AST once
        try:
            tree = ast.parse(content, filename=file_path)
        except SyntaxError as e:
            logger.warning(f"Syntax error in {file_path}: {e}")
            # Return minimal analysis
            failed = _bound(
                create_error_analysis(file_path, str(e), content), content_hash, "file_bytes"
            )
            failed.import_context = context
            return failed

        with installed_reads() as reads:
            result = self._build_file_analysis(
                file_path, content, tree, facts, content_hash, "file_bytes"
            )
        result.import_context = context
        # A partially measured result (a pattern raised) is not reused: the
        # failure may be transient, and a cache hit would hide the next answer.
        # Nor is one that names another file's bytes (names_another_file).
        not_reusable = (
            result.pattern_errors
            or result.semantic_coverage.get("state") == "UNMEASURED"
            or not fully_measured(result.claim_coverage)
            or names_another_file(result)
        )
        if self._analysis_cache is not None and not not_reusable:
            self._analysis_cache.put(
                file_path=file_path,
                file_size=stat.st_size,
                mtime_ns=stat.st_mtime_ns,
                content_hash=content_hash,
                config_fingerprint=cache_fingerprint,
                result=result,
                engine_version=CACHE_ENGINE_VERSION,
                reads=reads,
            )
        return result

    def _cache_hit(
        self, file_path: str, stat, content_hash: str, fingerprint: str
    ) -> Optional[FileAnalysis]:
        """The cached result for these bytes, or None. A hit stands only for the
        bytes read now: an entry bound to other bytes is recomputed."""
        if self._analysis_cache is None:
            return None
        cached = self._analysis_cache.get(
            file_path=file_path,
            file_size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            content_hash=content_hash,
            config_fingerprint=fingerprint,
            engine_version=CACHE_ENGINE_VERSION,
        )
        if cached is None or cached.source_sha256 != content_hash:
            return None
        logger.debug("File analysis cache hit: %s", file_path)
        # Capability belongs to this execution environment, not the
        # cached file content. Never surface a historical ML score when
        # the current run cannot load its model.
        cached.ml_scoring = self._ml_scoring
        if self._ml_scorer is None:
            cached.ml_score = None
        return cached

    def analyze_code_string(
        self, content: str, filename: str = "<string>", project_root: Optional[str] = None
    ) -> FileAnalysis:
        """Analyze Python source code provided as a string (the source is not read from disk).

        Useful for dataset pipelines, REPL usage, and API endpoints.

        Args:
            content:      Python source code as a string.
            filename:     Name shown in results (default: "<string>").
            project_root: The project the source belongs to. Without it the source
                          has no location: the filename is a label, nothing around
                          any path (sibling modules, project roots, declarations)
                          is evidence, and an import the environment cannot resolve
                          is listed in unverified_imports, not reported. With it the
                          source is analyzed as analyze_file(project_root/filename,
                          root=project_root) would analyze that file.

        Returns:
            FileAnalysis — same structure as analyze_file().
        """
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()  # the source analyzed
        if project_root is None:
            try:
                tree = ast.parse(content, filename=filename)
            except SyntaxError as e:
                return _bound(
                    create_error_analysis(filename, str(e), content), digest, "string_utf8"
                )
            with no_location_scope():
                return self._build_file_analysis(
                    filename, content, tree, path_facts(filename, None), digest, "string_utf8"
                )
        path_obj = (Path(project_root) / filename).resolve()
        try:
            tree = ast.parse(content, filename=str(path_obj))
        except SyntaxError as e:
            return _bound(
                create_error_analysis(str(path_obj), str(e), content), digest, "string_utf8"
            )
        with project_context_scope(), scan_root_scope(Path(project_root)):
            return self._build_file_analysis(
                str(path_obj),
                content,
                tree,
                facts_for(path_obj, project_root),
                digest,
                "string_utf8",
            )

    def analyze_project(
        self,
        project_path: str,
        pattern: str = "**/*.py",
        observer: Optional[ScanObserver] = None,
    ) -> ProjectAnalysis:
        """Analyze a project; each project root's context snapshot is built once per scan.

        observer receives the scan's progress events (slop_detector.service.events);
        an exception it raises ends the scan and propagates.
        """
        with project_context_scope(), project_walk_scope():
            return self._analyze_project(project_path, pattern, observer)

    def _analyze_each(
        self,
        files: List[Path],
        analyze: Callable[[Path], Any],
        language: str,
        root: Path,
        failures: Optional[List[Dict[str, str]]],
        progress: Optional[ScanProgress] = None,
    ) -> List[Any]:
        """Analyze files one by one; a file that raises is recorded as failed.

        The progress call sits outside the per-file try: an exception from the
        observer (a cancellation) ends the scan instead of failing a file.
        """
        results: List[Any] = []
        for fp in files:
            outcome = "analyzed"
            try:
                results.append(analyze(fp))
            except Exception as exc:
                logger.error(f"Error analyzing {_failure_label(language)}{fp}: {exc}")
                if failures is not None:
                    record_analysis_failure(failures, fp, root, language, exc)
                outcome = "failed"
            if progress is not None:
                progress.file_done(str(fp), language, outcome)
        return results

    def _analyze_project(
        self,
        project_path: str,
        pattern: str = "**/*.py",
        observer: Optional[ScanObserver] = None,
    ) -> ProjectAnalysis:
        """
        Analyze entire project with weighted scoring.

        v2.0 improvements:
        - Weighted by file size (LOC)
        - Respects ignore patterns
        - Files are analyzed one after another (no parallel execution)
        """
        project_path_obj = Path(project_path)
        ignore_patterns = self.config.get_ignore_patterns()
        scan_coverage = self._collect_project_scan_coverage(project_path_obj, ignore_patterns)

        # Rust discovery is optional acceleration, not the source of truth. Its
        # paths must agree with root-relative Python discovery before use.
        python_files = self._discover_supported_files(
            project_path_obj, [pattern], {".py"}, ignore_patterns
        )

        logger.debug(f"Found {len(python_files)} Python files in {project_path}")
        # Every language is discovered before any file is analyzed, so the
        # totals are known up front; analysis order is Python, then the
        # registered languages in registry order.
        adapter_files = {
            adapter.name: self._discover_language_files(adapter, project_path_obj, ignore_patterns)
            for adapter in registry.languages()
        }
        progress = ScanProgress(
            observer,
            {"python": len(python_files), **{n: len(f) for n, f in adapter_files.items()}},
        )
        progress.discovered()

        failures: List[Dict[str, str]] = []
        results: List[FileAnalysis] = self._analyze_each(
            python_files,
            lambda fp: self.analyze_file(str(fp), root=str(project_path_obj)),
            "python",
            project_path_obj,
            failures,
            progress,
        )
        adapter_results = {
            adapter.name: self._analyze_language_list(
                adapter, adapter_files[adapter.name], project_path_obj, failures, progress
            )
            for adapter in registry.languages()
        }
        if not results and not any(adapter_results.values()):
            logger.warning("No files analyzed")

        progress.aggregating()
        return build_project_analysis(
            str(project_path),
            str(project_path_obj),
            results,
            adapter_results,
            scan_coverage,
            self.config.use_weighted_analysis(),
            self._compute_coherence_vr,
            self.project_prioritizer.prioritize_project,
            self._ml_scoring,
            analysis_failures=failures,
            ldr_acceptable=float(self.config.get("thresholds.ldr.acceptable", 0.60)),
        )

    def _build_file_analysis(
        self,
        file_path: str,
        content: str,
        tree: ast.AST,
        facts: Optional[PathFacts] = None,
        source_sha256: str = "",
        content_origin: str = "",
    ) -> FileAnalysis:
        """Build a FileAnalysis from already-read source and parsed AST;
        `source_sha256` is the SHA-256 of the bytes `content` was decoded from.
        Function walks are shared while the file is analyzed (ast_index)."""
        with shared_walks():
            return self._build_in_scope(
                file_path, content, tree, facts, source_sha256, content_origin
            )

    def _build_in_scope(
        self,
        file_path: str,
        content: str,
        tree: ast.AST,
        facts: Optional[PathFacts],
        source_sha256: str,
        content_origin: str,
    ) -> FileAnalysis:
        from slop_detector.file_role import ROLE_SKIP

        facts = facts if facts is not None else facts_for(file_path)
        role = classify_file(file_path, content, tree, facts)  # type: ignore[arg-type]
        skip = ROLE_SKIP[role] | (
            PATTERNS_ONLY_SKIP if self.config.patterns_only() else frozenset()
        )

        ldr = self.ldr_calc.calculate(file_path, content, tree)
        # No executable code (empty, whitespace, comments, docstring only): LDR and
        # DDC do not apply, which is not the same as scoring 0. Patterns still run.
        no_executable_code = ldr.total_lines == 0 and not ldr.is_packaging_init
        if no_executable_code:
            skip = skip | NO_CODE_SKIP
        inflation = self.inflation_calc.calculate(file_path, content, tree)
        ddc = self.ddc_calc.calculate(file_path, content, tree)
        dcf = self._compute_dcf(tree)
        docstring_inflation = self.docstring_inflation_detector.analyze(file_path, content, tree)
        hallucination_deps = self.hallucination_deps_detector.analyze(file_path, content, tree, ddc)
        context_jargon = self.context_jargon_detector.analyze(
            file_path, content, tree, inflation, facts
        )
        ignored_functions = IgnoreHandler.collect_ignored_functions(tree)
        suppression_directives = SuppressionHandler.parse_comment_suppressions(content)
        pattern_issues, suppression_ledger, masked_issues, pattern_errors = (
            ([], [], [], [])
            if "patterns" in skip
            else self._run_patterns(
                tree,
                Path(file_path),
                content,
                ignored_functions,
                suppression_directives=suppression_directives,
                facts=facts,
            )
        )

        locate(pattern_issues, tree, content)
        semantic_findings, semantic_coverage = _semantic_channel(tree, skip, file_path)
        locate(semantic_findings, tree, content, name_symbol=False)
        claim_findings, claim_coverage = _claim_channel(tree, skip, facts, pattern_issues)
        slop_score, slop_status, warnings, deficit_breakdown = self._calculate_slop_status(
            ldr, inflation, ddc, pattern_issues, skip=skip
        )
        flags = diagnostic_flags(inflation, ddc, pattern_issues, skip=skip)
        if no_executable_code:
            flags.append("no_executable_code")
        # Data, not code: left out of the project line weight (core_project).
        # A finding or a pattern error keeps the file in, so nothing measured
        # (or failed to be measured) disappears from the project score.
        if not pattern_issues and not pattern_errors and is_static_literal_module(tree):  # type: ignore[arg-type]
            flags.append("literal_data_module")
        unverified_imports: List[Dict[str, Any]] = []
        for pattern_id in ("phantom_import", "phantom_member"):
            pattern = self.pattern_registry.get(pattern_id)
            if pattern is not None and "patterns" not in skip:
                unverified_imports += pattern.take_unknowns(Path(file_path))  # type: ignore[attr-defined]

        result = FileAnalysis(
            file_path=file_path,
            ldr=ldr,
            inflation=inflation,
            ddc=ddc,
            deficit_score=slop_score,
            status=slop_status,
            warnings=warnings,
            pattern_issues=pattern_issues,
            docstring_inflation=docstring_inflation,
            hallucination_deps=hallucination_deps,
            context_jargon=context_jargon,
            ignored_functions=ignored_functions,
            suppression_directives=suppression_directives,
            suppression_ledger=suppression_ledger,
            masked_issues=masked_issues,
            dcf=dcf,
            deficit_breakdown=deficit_breakdown,
            unverified_imports=unverified_imports,
            file_role=role.value,
            skipped_metrics=sorted(skip),
            flags=flags,
            pattern_errors=pattern_errors,
            semantic_findings=semantic_findings,
            semantic_coverage=semantic_coverage,
            claim_findings=claim_findings,
            claim_coverage=claim_coverage,
            source_sha256=source_sha256,
            content_origin=content_origin,
        )

        if len(suppression_ledger) >= 5 or len(suppression_directives) >= 3:
            result.warnings.append(
                "SUPPRESSIONS: high inline suppression usage — review whether rules should be fixed or narrowed"
            )

        if self._ml_scorer is not None:
            result.ml_score = self._ml_scorer.score(result)
        result.ml_scoring = self._ml_scoring

        return result

    # Backward-compatible names; the extensions live in language_registry.
    _JS_EXTENSIONS = registry.spec("javascript").extensions
    _GO_EXTENSIONS = registry.spec("go").extensions

    def _discover_supported_files(
        self,
        project_path: Path,
        include_patterns: List[str],
        extensions: set[str] | frozenset[str],
        ignore_patterns: List[str],
    ) -> List[Path]:
        """Backward-compatible facade for verified source discovery."""
        return discover_supported_files(
            project_path,
            include_patterns,
            extensions,
            ignore_patterns,
            rust_discoverer=discover_project_files,
        )

    def _discover_language_files(
        self, adapter: registry.LanguageSpec, project_path_obj: Path, ignore_patterns: List[str]
    ) -> List[Path]:
        """The files of one registered language below the project root."""
        return self._discover_supported_files(
            project_path_obj,
            [f"**/*{ext}" for ext in adapter.extensions],
            adapter.extensions,
            list(ignore_patterns) + list(adapter.extra_ignore),
        )

    def _analyze_language_list(
        self,
        adapter: registry.LanguageSpec,
        files: List[Path],
        project_path_obj: Path,
        failures: Optional[List[Dict[str, str]]],
        progress: Optional[ScanProgress] = None,
    ) -> List:
        """Analyze discovered files of one registered language."""
        if not files:
            return []
        analyzer = self._get_language_analyzer(adapter)
        writes = self._cache_writes(adapter)

        def analyze(fp: Path) -> Any:
            # the scan root, so a file's role (test, generated) is read below it
            with scan_root_scope(project_path_obj):
                return self._analyze_source(adapter, analyzer, str(fp), writes)

        try:
            results = self._analyze_each(
                files,
                analyze,
                adapter.name,
                project_path_obj,
                failures,
                progress,
            )
        finally:  # results already computed are stored, also when the scan ends early
            if writes is not None:
                writes.flush()
        # A detail for --verbose: the summary already says how many files it read.
        unit = "file" if len(results) == 1 else "files"
        logger.debug(f"Analyzed {len(results)} {adapter.label} {unit}")
        return results

    def _analyze_language_files(
        self,
        adapter: registry.LanguageSpec,
        project_path_obj: Path,
        ignore_patterns: List[str],
        failures: Optional[List[Dict[str, str]]] = None,
    ) -> List:
        """Discover and analyze the files of one registered language."""
        files = self._discover_language_files(adapter, project_path_obj, ignore_patterns)
        return self._analyze_language_list(adapter, files, project_path_obj, failures)

    def analyze_language_file(self, adapter: registry.LanguageSpec, file_path: str):
        """Analyze one file of a registered language."""
        writes = self._cache_writes(adapter)
        try:
            return self._analyze_source(
                adapter, self._get_language_analyzer(adapter), file_path, writes
            )
        finally:
            if writes is not None:
                writes.flush()

    def _cache_writes(self, adapter: registry.LanguageSpec) -> Any:
        """Pending cache writes of a cached language (JS/TS), or None (no cache: read-only,
        disabled, or a language whose results are not cached)."""
        if self._analysis_cache is None or adapter.name != "javascript":
            return None
        from slop_detector.languages import js_cache

        return js_cache.PendingWrites(self._analysis_cache)

    def _analyze_source(
        self, adapter: registry.LanguageSpec, analyzer: Any, file_path: str, writes: Any
    ):
        """One file through its analyzer; a JS/TS result comes from the analysis cache
        when it is the same result (languages.js_cache), a new one goes to `writes`."""
        if writes is None:
            return analyzer.analyze(file_path)
        from slop_detector.languages import js_cache

        return js_cache.analyze(self._analysis_cache, analyzer, file_path, self.config, writes)

    # Backward-compatible facades for JS/TS and Go.
    def _discover_js_files(self, project_path_obj: Path, ignore_patterns: List[str]) -> List[Path]:
        return self._discover_language_files(
            registry.spec("javascript"), project_path_obj, ignore_patterns
        )

    def _discover_go_files(self, project_path_obj: Path, ignore_patterns: List[str]) -> List[Path]:
        return self._discover_language_files(registry.spec("go"), project_path_obj, ignore_patterns)

    def _analyze_js_list(self, js_files, project_path_obj, failures, progress=None) -> List:
        return self._analyze_language_list(
            registry.spec("javascript"), js_files, project_path_obj, failures, progress
        )

    def _analyze_go_list(self, go_files, project_path_obj, failures, progress=None) -> List:
        return self._analyze_language_list(
            registry.spec("go"), go_files, project_path_obj, failures, progress
        )

    def _analyze_js_files(self, project_path_obj, ignore_patterns, failures=None) -> List:
        """Scan and analyze JS/TS files in project_path_obj."""
        return self._analyze_language_files(
            registry.spec("javascript"), project_path_obj, ignore_patterns, failures
        )

    def _analyze_go_files(self, project_path_obj, ignore_patterns, failures=None) -> List:
        """Scan and analyze Go files in project_path_obj."""
        return self._analyze_language_files(
            registry.spec("go"), project_path_obj, ignore_patterns, failures
        )

    def analyze_js_file(self, file_path: str):
        """Analyze a single JS/TS file and return JSFileAnalysis."""
        return self.analyze_language_file(registry.spec("javascript"), file_path)

    def analyze_go_file(self, file_path: str):
        """Analyze a single .go file and return GoFileAnalysis."""
        return self.analyze_language_file(registry.spec("go"), file_path)

    def _run_patterns(
        self,
        tree: ast.AST,
        file: Path,
        content: str,
        ignored_functions: Optional[List[IgnoredFunction]] = None,
        suppression_directives: Optional[List[SuppressionDirective]] = None,
        facts: Optional[PathFacts] = None,
    ) -> tuple[List[Issue], List[SuppressionLedgerEntry], List[MaskedIssue], List[Dict[str, str]]]:
        """
        Run all enabled patterns on the file.

        A pattern that raises is not a finding and does not stop the scan, but it
        leaves a trace (pattern_errors, state "unmeasured") so "no findings" is
        never read as a complete measurement.

        v2.1: New pattern-based detection.
        v2.6.3: Filters issues from @slop.ignore decorated functions.
        """
        issues = []
        suppression_ledger: List[SuppressionLedgerEntry] = []
        masked_issues: List[MaskedIssue] = []
        pattern_errors: List[Dict[str, str]] = []
        ignored_functions = ignored_functions or []
        suppression_directives = suppression_directives or []
        ignored_ranges = IgnoreHandler.get_ignored_line_ranges(tree, ignored_functions)

        for pattern in self.pattern_registry.get_all():
            try:
                pattern_issues = pattern.check(tree, file, content)
                pattern_issues, pattern_masked = FrameworkMasker.apply_python_masking(
                    file, content, tree, pattern_issues, facts
                )
                masked_issues.extend(pattern_masked)
                # v2.6.3: Filter issues in ignored functions
                for issue in pattern_issues:
                    if IgnoreHandler.is_line_in_ignored_range(issue.line, ignored_ranges):
                        continue
                    ledger_entry = SuppressionHandler.match_issue(
                        str(file), issue.line, pattern.id, suppression_directives
                    )
                    if ledger_entry is not None:
                        suppression_ledger.append(ledger_entry)
                        continue
                    issues.append(issue)
            except Exception as e:
                logger.warning(f"Pattern {pattern.id} failed: {e}")
                pattern_errors.append(
                    {
                        "pattern_id": pattern.id,
                        "error_type": type(e).__name__,
                        "state": "unmeasured",
                    }
                )

        return issues, suppression_ledger, masked_issues, pattern_errors

    # Backward-compat shims — delegate to IgnoreHandler
    def _collect_ignored_functions(self, tree: ast.AST) -> List[IgnoredFunction]:
        return IgnoreHandler.collect_ignored_functions(tree)

    def _get_ignored_line_ranges(
        self, tree: ast.AST, ignored_functions: List[IgnoredFunction]
    ) -> List[tuple]:
        return IgnoreHandler.get_ignored_line_ranges(tree, ignored_functions)

    def _is_line_in_ignored_range(self, line: int, ranges: List[tuple]) -> bool:
        return IgnoreHandler.is_line_in_ignored_range(line, ranges)

    def _compute_gqg(self, ldr, inflation_normalized: float, ddc, purity: float) -> float:
        """Backward-compatible facade for the geometric quality gate."""
        return compute_gqg(self.config.get_weights(), ldr, inflation_normalized, ddc, purity)

    @staticmethod
    def _build_metric_warnings(ldr, inflation, ddc, skip: frozenset = frozenset()) -> List[str]:
        """Backward-compatible facade for metric threshold warnings."""
        return build_metric_warnings(ldr, inflation, ddc, skip=skip)

    def _calculate_slop_status(
        self,
        ldr,
        inflation,
        ddc,
        pattern_issues: Optional[List[Issue]] = None,
        skip: frozenset = frozenset(),
    ) -> tuple[float, SlopStatus, List[str], Dict[str, float]]:
        """Backward-compatible facade for deterministic score calculation."""
        return calculate_slop_status(
            self.config.get_weights(),
            ldr,
            inflation,
            ddc,
            pattern_issues,
            skip=skip,
            ldr_thresholds=self.config.config["thresholds"]["ldr"],
        )

    def _compute_deficit_breakdown(
        self,
        ldr,
        inflation_normalized: float,
        ddc,
        purity: float,
        base_deficit_score: float,
        pattern_penalty: float,
        deficit_score: float,
    ) -> Dict[str, float]:
        """Backward-compatible facade for deficit attribution."""
        del pattern_penalty
        return compute_deficit_breakdown(
            self.config.get_weights(),
            ldr,
            inflation_normalized,
            ddc,
            purity,
            base_deficit_score,
            deficit_score,
        )

    def _js_divergence(self, p: List[float], q: List[float]) -> float:
        """Backward-compatible facade for Jensen-Shannon divergence."""
        return js_divergence(p, q)

    @staticmethod
    def _deterministic_sample_indices(total: int, sample_size: int) -> List[int]:
        """Backward-compatible facade for deterministic sampling."""
        return deterministic_sample_indices(total, sample_size)

    def _compute_coherence_vr_exact(self, file_dcfs) -> float:
        """Backward-compatible facade for exact coherence calculation."""
        return compute_coherence_vr_exact(file_dcfs)

    def _compute_coherence_vr(self, file_dcfs: List[Dict[str, float]]) -> tuple[float, str]:
        """Backward-compatible facade for configured coherence calculation."""
        return compute_coherence_vr(
            file_dcfs,
            self.config.get_exact_topology_ceiling(),
            self.config.get_topology_mode_above_ceiling(),
            exact_calculator=self._compute_coherence_vr_exact,
        )

    def _calculate_pattern_penalty(self, issues: List[Issue]) -> float:
        """Backward-compatible facade for pattern penalty calculation."""
        return calculate_pattern_penalty(issues)

    @staticmethod
    def _result_status_value(result: Any) -> str:
        return result_status_value(result)

    def _is_result_non_clean(self, result: Any) -> bool:
        return is_result_non_clean(result)

    @staticmethod
    def _result_slop_score(result: Any) -> float:
        return result_slop_score(result)

    @staticmethod
    def _result_total_lines(result: Any) -> int:
        return result_total_lines(result)

    @staticmethod
    def _result_ldr_score(result: Any) -> float:
        return result_ldr_score(result)

    def _should_ignore(
        self, file_path: Path, patterns: List[str], root: Optional[Path] = None
    ) -> bool:
        """Backward-compatible facade for project exclusion checks."""
        return should_ignore(file_path, patterns, root=root)

    def _ignore_reason(
        self, file_path: Path, patterns: List[str], root: Optional[Path] = None
    ) -> Optional[str]:
        """Backward-compatible facade for exclusion reporting."""
        return ignore_reason(file_path, patterns, root=root)

    def _collect_project_scan_coverage(
        self, project_path: Path, ignore_patterns: List[str]
    ) -> Dict[str, Any]:
        """Backward-compatible facade for project scope reporting."""
        return collect_project_scan_coverage(project_path, ignore_patterns)

    @staticmethod
    def _set_analyzed_scan_counts(
        scan_coverage: Dict[str, Any],
        python_results: List[Any],
        adapter_results: Dict[str, List[Any]],
    ) -> None:
        set_analyzed_scan_counts(scan_coverage, python_results, adapter_results)

    def _create_error_analysis(self, file_path: str, error: str) -> FileAnalysis:
        """Backward-compatible facade for parse-error results."""
        return create_error_analysis(file_path, error)

    def _create_empty_project_analysis(self, project_path: str) -> ProjectAnalysis:
        """Backward-compatible facade for an empty project result."""
        return create_empty_project_analysis(project_path)
