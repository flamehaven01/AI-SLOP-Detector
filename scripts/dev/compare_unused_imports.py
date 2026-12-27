"""Compare the unused libraries DDC lists with the unused import names ruff (F401) reports.

    python scripts/dev/compare_unused_imports.py FILES.txt [OUT.json]

FILES.txt holds one Python file per line. DDC counts libraries, ruff names: a library is unused
for ruff when it reports every name the file imports from it. Both directions are compared, and
nothing is dropped in silence: every file is either compared or listed with the reason, and every
row of ruff has to belong to an import the syntax tree has. The exit code is 1 when a file or a
row is unaccounted for. A difference is sorted by why DDC says otherwise; `unexplained` is what a
person has to read.
"""

from __future__ import annotations

import ast
import collections
import json
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from slop_detector.config import Config  # noqa: E402
from slop_detector.metrics.ddc import (  # noqa: E402
    _ANNOTATION_ONLY_MODULES,
    DDCCalculator,
)

Place = Tuple[int, int]  # line, column in characters, both from 1


class Import(NamedTuple):
    library: str  # "" for `from . import x`
    relative: bool
    name: str
    places: Set[Place]


def ruff_rows(files: List[str], list_file: str) -> Dict[str, List[Dict[str, Any]]]:
    """What ruff says about each file, by its resolved path."""
    command = [sys.executable, "-m", "ruff", "check", "--isolated", "--select", "F401"]
    options = ["--output-format", "json", "--exit-zero", "--no-cache", f"@{list_file}"]
    run = subprocess.run(command + options, capture_output=True, check=False)
    if run.returncode != 0:
        raise SystemExit(f"ruff failed: {run.stderr.decode(errors='replace')[:500]}")
    rows: Dict[str, List[Dict[str, Any]]] = {_key(f): [] for f in files}
    for row in json.loads(run.stdout):
        rows.setdefault(_key(row["filename"]), []).append(row)
    return rows


def _key(path: str) -> str:
    return str(Path(path).resolve()).lower()


def imports(tree: ast.AST, lines: List[str]) -> List[Import]:
    """Each imported name of the file. `from .a import b` belongs to `a`, as in DDC; what
    `from . import b` loads has no library name."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        relative = getattr(node, "level", 0) > 0
        for alias in node.names:
            module = alias.name if isinstance(node, ast.Import) else node.module or ""
            end = alias.end_col_offset - len((alias.asname or "").encode("utf-8"))
            # ruff points at the name, or at the new name of `x as y`
            places = {
                _place(lines, alias.lineno, alias.col_offset),
                _place(lines, alias.end_lineno, end) if alias.asname else (0, 0),
            }
            name = alias.asname or alias.name.split(".")[0]
            found.append(Import(module.split(".")[0], relative, name, places))
    return found


def _place(lines: List[str], row: int, column: int) -> Place:
    before = lines[row - 1].encode("utf-8", "surrogatepass")[:column]
    return row, len(before.decode("utf-8", "surrogatepass")) + 1


def compare(text: str, rows: List[Dict[str, Any]], calculator: DDCCalculator) -> Dict[str, Any]:
    """Both lists for one file, how they differ, and the rows of ruff no import explains."""
    tree = ast.parse(text)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    names = imports(tree, lines)
    reported = {(r["location"]["row"], r["location"]["column"]) for r in rows}
    of_library = collections.defaultdict(list)
    for item in names:
        if item.library:
            of_library[item.library].append(bool(item.places & reported))
    ruff = {library for library, unused in of_library.items() if all(unused)}
    result = calculator.calculate("a.py", text, tree)
    ddc = set(result.unused)
    why = {lib: _why_not_listed(lib, tree, names, result) for lib in ruff - ddc}
    why.update({lib: _why_only_listed(lib, names, reported) for lib in ddc - ruff})
    return {
        "ruff": sorted(ruff),
        "ddc": sorted(ddc),
        "why": why,
        "unmatched": sorted(reported - {place for item in names for place in item.places}),
    }


def _why_not_listed(library: str, tree: ast.AST, names: List[Import], result: Any) -> str:
    """Why DDC does not list a library ruff calls unused, when its documents say so."""
    if library in _ANNOTATION_ONLY_MODULES:
        return "annotation_module"
    if library in result.type_checking_imports:
        return "type_checking"
    mine = {item.name for item in names if item.library == library}
    stored = {
        n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    }
    defined = {getattr(n, "name", None) for n in ast.walk(tree) if not isinstance(n, ast.alias)}
    if mine & (stored | {d for d in defined if isinstance(d, str)}):
        return "assigned_or_defined_in_the_file"
    return "unexplained"


def _why_only_listed(library: str, names: List[Import], reported: Set[Place]) -> str:
    """Why ruff does not report a library DDC lists: of two imports that give one name, ruff
    (F401) reports one."""
    times = collections.Counter(item.name for item in names)
    open_names = [i.name for i in names if i.library == library and not i.places & reported]
    if open_names and all(times[name] > 1 for name in open_names):
        return "name_imported_twice"
    return "unexplained"


def main(argv: List[str]) -> int:
    warnings.simplefilter("ignore")
    files = [f for f in Path(argv[0]).read_text(encoding="utf-8").splitlines() if f.strip()]
    rows = ruff_rows(files, argv[0])
    calculator = DDCCalculator(Config())
    skipped: Dict[str, str] = {}
    unmatched: Dict[str, List[Place]] = {}
    differences: Dict[str, List[List[str]]] = collections.defaultdict(list)
    counts: collections.Counter = collections.Counter()
    known: Set[str] = {_key(f) for f in files}
    for path in files:
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
            seen = compare(text, rows[_key(path)], calculator)
        except (OSError, UnicodeError, SyntaxError, ValueError, RecursionError) as error:
            skipped[path] = type(error).__name__
            continue
        counts["compared"] += 1
        counts["ruff"] += len(seen["ruff"])
        counts["ddc"] += len(seen["ddc"])
        counts["both"] += len(set(seen["ruff"]) & set(seen["ddc"]))
        if seen["unmatched"]:
            unmatched[path] = seen["unmatched"]
        for library, why in sorted(seen["why"].items()):
            differences[why].append([path, library])
    strangers = sorted(set(rows) - known)
    out = {
        "files": len(files),
        "counts": dict(counts),
        "skipped": skipped,
        "unmatched": unmatched,
        "strangers": strangers,
        "differences": differences,
    }
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(out, indent=1), encoding="utf-8")
    reasons = collections.Counter(skipped.values())
    sys.stdout.write(
        f"files {len(files)} = compared {counts['compared']} + skipped {len(skipped)} "
        f"{dict(reasons)}\nunused libraries: ruff {counts['ruff']}, ddc {counts['ddc']}, "
        f"both {counts['both']}\ndifferences: { {k: len(v) for k, v in differences.items()} }\n"
        f"rows of ruff without an import: {sum(map(len, unmatched.values()))}, "
        f"files not asked for: {len(strangers)}\n"
    )
    complete = len(files) == len(known) == counts["compared"] + len(skipped)
    return 0 if complete and not unmatched and not strangers else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
