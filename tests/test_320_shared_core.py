"""3.20 shared core: the same results with less work.

B1. Scan coverage matched every file of the project against the ignore patterns,
then used the answer only for supported source files and unsupported source
extensions. A data-heavy repository (210,029 files, 38 of them Python) spent
189 of 237 profiled seconds in that matching, warm cache included. Coverage
now matches only the files it reports, and reports exactly what it did.
"""

from __future__ import annotations

from pathlib import Path

from slop_detector import core_project
from slop_detector.core_project import collect_project_scan_coverage

FILES = {
    "app/main.py": "def main():\n    return 1\n",
    "app/web.ts": "export const x = 1;\n",
    "tools/run.rb": "puts 1\n",
    "tools/legacy.rb": "puts 2\n",
    "vendor/lib.py": "x = 1\n",
    "tests/test_main.py": "def test_main():\n    assert True\n",
    "crate/target/gen.rs": "fn main() {}\n",
    "crate/src/lib.rs": "pub fn f() {}\n",
    "build/out.py": "y = 2\n",
}
DATA = [f"data/run_{i}/state.json" for i in range(40)] + ["docs/logo.png", "README.md"]
PATTERNS = ["vendor/**", "tools/legacy.rb", "tests/**"]


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for rel in DATA:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("{}", encoding="utf-8")
    return root


def test_b1_coverage_does_not_match_files_it_does_not_report(tmp_path, monkeypatch):
    root = _project(tmp_path)
    asked = []
    real = core_project._pattern_reason

    def counted(normalized, patterns):
        asked.append(normalized)
        return real(normalized, patterns)

    monkeypatch.setattr(core_project, "_pattern_reason", counted)
    collect_project_scan_coverage(root, PATTERNS)
    data = [p for p in asked if p.startswith("data/") or p.endswith((".png", ".md"))]
    assert data == [], f"{len(data)} non-source files matched against the ignore patterns"


def test_b1_coverage_reports_what_it_reported_before(tmp_path):
    # The whole coverage of 3.19.0 for this project, captured before the change:
    # reasons, the adapter's own ignore (Rust target/), default and custom rules,
    # unsupported sources, the test count and the order.
    excluded = [
        {"path": "build/out.py", "language": "python", "reason": "directory:build"},
        {"path": "crate/target/gen.rs", "language": "rust", "reason": "pattern:target/**"},
        {"path": "tests/test_main.py", "language": "python", "reason": "pattern:tests/**"},
        {"path": "vendor/lib.py", "language": "python", "reason": "pattern:vendor/**"},
    ]
    assert collect_project_scan_coverage(_project(tmp_path), PATTERNS) == {
        "analyzed": {"total": 0, "python": 0, "javascript": 0, "go": 0, "rust": 0},
        "excluded": {
            "total": 4,
            "files": excluded,
            "omitted_file_details": 0,
            "by_reason": {
                "directory:build": 1,
                "pattern:target/**": 1,
                "pattern:tests/**": 1,
                "pattern:vendor/**": 1,
            },
            "by_source": {"default": 3, "custom": 1},
            "custom_rules": {"pattern:vendor/**": 1},
            "tests": 1,
        },
        "unsupported": {
            "total": 1,
            "files": [{"path": "tools/run.rb", "extension": ".rb"}],
            "omitted_file_details": 0,
            "by_extension": {".rb": 1},
        },
    }
