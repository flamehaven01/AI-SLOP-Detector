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


# B2. Most of the AST work walked a root again: on the 40 largest files of a large
# repository, 67% of the walked nodes came from roots already walked, 39% from
# the module itself (9 to 13 full walks per module, by eight callers). A module is
# walked once (ast_index.walk_nodes) and its node list is shared.

MODULE = '''
import os

TOTAL = 0


def load(path, cache={}):
    """Load the file."""
    global TOTAL
    try:
        with open(path) as handle:
            return handle.read()
    except:
        pass
    TOTAL += 1


class Store:
    def get(self, key):
        if key:
            return os.environ.get(key)
        return None
'''


def test_b2_a_module_is_walked_once_per_analysis(tmp_path, monkeypatch):
    import ast

    from slop_detector.core import SlopDetector

    source = tmp_path / "mod.py"
    source.write_text(MODULE, encoding="utf-8")
    walks = {}
    keep = []
    real = ast.walk

    def counted(node):
        if isinstance(node, ast.Module):
            walks[id(node)] = walks.get(id(node), 0) + 1
            keep.append(node)  # ids stay unique while counting
        return real(node)

    monkeypatch.setattr(ast, "walk", counted)
    SlopDetector(read_only=True).analyze_file(str(source))
    assert walks and max(walks.values()) == 1, sorted(walks.values())


def test_b2_a_function_or_class_is_walked_once_per_analysis(tmp_path, monkeypatch):
    # Complexity, naming, semantics and the stub histogram each walked the same
    # function again; within one file's analysis its node list is now shared.
    import ast

    from slop_detector.core import SlopDetector

    source = tmp_path / "mod.py"
    source.write_text(MODULE, encoding="utf-8")
    walks = {}
    keep = []
    real = ast.walk

    def counted(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            walks[id(node)] = walks.get(id(node), 0) + 1
            keep.append(node)
        return real(node)

    monkeypatch.setattr(ast, "walk", counted)
    SlopDetector(read_only=True).analyze_file(str(source))
    assert walks and max(walks.values()) == 1, sorted(walks.values())


def test_b2_walk_nodes_shares_a_function_only_inside_an_analysis():
    import ast

    from slop_detector.ast_index import shared_walks, walk_nodes

    func = ast.parse("def f(x):\n    return x + 1\n").body[0]
    assert walk_nodes(func) == list(ast.walk(func))
    assert walk_nodes(func) is not walk_nodes(func)  # no analysis: nothing kept
    with shared_walks():
        first = walk_nodes(func)
        assert walk_nodes(func) is first
        assert first == list(ast.walk(func))  # ast.walk order
    assert walk_nodes(func) is not first  # the analysis ended: released
    assert not any(k.startswith("_slop") for k in vars(func))  # nothing on the node


# B3. The analyzed source was parsed three times per file: by the core, again by
# radon (cc_visit) for the average complexity, and again by the stub histogram.
# Both now read the core's tree. Dependency sources that external_members reads
# are other files and stay parsed on their own.


def test_b3_the_analyzed_source_is_parsed_once(tmp_path, monkeypatch):
    import ast

    from slop_detector.core import SlopDetector

    source = tmp_path / "mod.py"
    source.write_text(MODULE, encoding="utf-8")
    parsed = []
    real = ast.parse

    def counted(text, *args, **kwargs):
        parsed.append(text)
        return real(text, *args, **kwargs)

    content = source.read_bytes().decode("utf-8")  # the text the core decodes
    monkeypatch.setattr(ast, "parse", counted)
    SlopDetector(read_only=True).analyze_file(str(source))
    assert sum(1 for text in parsed if text == content) == 1, len(parsed)


def test_b3_stub_density_keeps_its_source_api():
    import ast

    from slop_detector.metrics.stub_density import calculate_stub_density

    assert calculate_stub_density("def broken(:\n") is None
    by_source = calculate_stub_density(MODULE)
    assert by_source is not None
    assert calculate_stub_density(MODULE, tree=ast.parse(MODULE)) == by_source
