"""What an answer was computed from: the analyzed files, the versions, the measurement.

`generation` is a digest of the path and SHA-256 of every analyzed file (sorted by path,
one `path NUL sha256 LF` row each), so it can be computed again from the files alone.
`context` is a digest of what the import findings were judged against besides those
files: the dependency declarations, the module structure and the names installed in the
environment. Two answers with one generation, one `measurement_fingerprint` and one
context are of the same files, declarations and settings; what they do not cover is a
change inside an installed package that keeps its name and version.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping

from slop_detector import __version__


def generation(files: Mapping[str, str]) -> str:
    """The digest of `files` (path -> SHA-256 of the bytes the scan read)."""
    rows = "".join(f"{path}\0{files[path]}\n" for path in sorted(files))
    return hashlib.sha256(rows.encode("utf-8")).hexdigest()


def import_context(results: Iterable[Any]) -> str:
    """The digest of the import contexts of the analyzed Python files (core sets them)."""
    contexts = {getattr(result, "import_context", "") for result in results} - {""}
    return hashlib.sha256("\n".join(sorted(contexts)).encode("utf-8")).hexdigest()


def evidence(
    files: Mapping[str, str], measurement_fingerprint: str, context: str
) -> Dict[str, Any]:
    from slop_detector.analysis_cache import CACHE_ENGINE_VERSION

    return {
        "generation": generation(files),
        "files": len(files),
        "version": __version__,
        "engine": CACHE_ENGINE_VERSION,
        "measurement_fingerprint": measurement_fingerprint,
        "context": context,
    }


def scan_evidence(outcome: Any) -> Dict[str, Any]:
    """`evidence` of a scan (service.scan.ScanOutcome), of a project or of one file."""
    from slop_detector.history import measurement_provenance
    from slop_detector.language_registry import all_file_results
    from slop_detector.report_view import short_path

    result = outcome.result
    project = getattr(result, "project_path", None)
    root = str(project) if project is not None else str(Path(result.file_path).parent)
    results = all_file_results(result) if project is not None else [result]
    files = {short_path(f.file_path, root): getattr(f, "source_sha256", "") or "" for f in results}
    fingerprint = measurement_provenance(outcome.config, Path(root)).measurement_fingerprint
    return evidence(files, fingerprint, import_context(results))
