"""The detector's own Python analysis, behind the `analyze(path)` of the other analyzers."""

from __future__ import annotations

from slop_detector.models import FileAnalysis


class PythonAnalyzer:
    """What `SlopDetector.analyze_file` gives; it keeps no cache on disk."""

    def __init__(self) -> None:
        from slop_detector.core import SlopDetector  # core imports this package

        self._detector = SlopDetector(read_only=True)

    def analyze(self, file_path: str) -> FileAnalysis:
        return self._detector.analyze_file(file_path)
