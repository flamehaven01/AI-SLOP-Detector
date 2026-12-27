"""3.25: the script that compares DDC with ruff is itself under test.

An earlier one skipped what it could not match and so reported fewer differences than there were.
Here every file and every row of ruff has to be accounted for, and a DDC that is wrong in either
direction has to show up as `unexplained`.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("ruff")
if sys.version_info < (3, 10):
    pytest.skip("the place of an imported name is known since 3.10", allow_module_level=True)

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dev" / "compare_unused_imports.py"

FILES = {
    "plain.py": "import os\nimport sys\n\nprint(sys)\n",
    "renamed.py": "import os.path as p, sys as s\nfrom json import (\n    dumps as d,\n    loads,\n)\n",
    "wide.py": "x = '\\u00e9'; import os as o\n",
    "inner.py": "def f():\n    import os\n\n    return 1\n",
    "either.py": "try:\n    import tomllib\nexcept ImportError:\n    import tomli as tomllib\n",
    "relative.py": "from . import a\nfrom .b import c\n",
    "typed.py": "from typing import List\n",
    "used.py": "import os\n\nprint(os.name)\n",
}


@pytest.fixture
def script(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("compare_unused_imports", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def run(script, tmp_path):
    def go(files):
        paths = []
        for name, content in files.items():
            path = tmp_path / name
            if content is not None:
                path.write_bytes(content if isinstance(content, bytes) else content.encode())
            paths.append(str(path))
        listed = tmp_path / "files.txt"
        listed.write_text("\n".join(paths), encoding="utf-8")
        code = script.main([str(listed), str(tmp_path / "out.json")])
        out = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
        why = {
            k: sorted((Path(f).name, lib) for f, lib in v) for k, v in out["differences"].items()
        }
        return code, out, why

    return go


def test_every_row_of_ruff_belongs_to_an_import(run):
    code, out, why = run(FILES)
    assert (code, out["unmatched"], out["skipped"], out["strangers"]) == (0, {}, {}, [])
    assert out["counts"]["compared"] == out["files"] == len(FILES)
    assert why == {
        "annotation_module": [("typed.py", "typing")],
        "name_imported_twice": [("either.py", "tomli" if _ruff_says_tomllib(out) else "tomllib")],
    }


def _ruff_says_tomllib(out):
    return any(lib == "tomli" for rows in out["differences"].values() for _, lib in rows)


def test_a_file_that_cannot_be_read_is_listed_not_dropped(run):
    files = {
        "ok.py": "import os\n",
        "broken.py": "def (:\n",
        "bytes.py": b"x = '\xff'\n",
        "gone.py": None,
    }
    code, out, _ = run(files)
    reasons = {Path(f).name: why for f, why in out["skipped"].items()}
    assert set(reasons) == {"broken.py", "bytes.py", "gone.py"}
    assert out["counts"]["compared"] + len(reasons) == out["files"] == 4
    assert code == 0


def test_a_ddc_that_misses_or_invents_an_unused_library_is_unexplained(run, script, monkeypatch):
    real = script.DDCCalculator.calculate

    def wrong(self, path, text, tree):
        result = real(self, path, text, tree)
        result.unused = ["os"] if "print(os" in text else [u for u in result.unused if u != "os"]
        return result

    monkeypatch.setattr(script.DDCCalculator, "calculate", wrong)
    _, _, why = run({"plain.py": FILES["plain.py"], "used.py": FILES["used.py"]})
    assert why == {"unexplained": [("plain.py", "os"), ("used.py", "os")]}


def test_a_row_no_import_explains_fails_the_run(run, script, monkeypatch):
    monkeypatch.setattr(script, "imports", lambda tree, lines: [])
    code, out, _ = run({"plain.py": FILES["plain.py"]})
    assert (code, len(out["unmatched"])) == (1, 1)


def test_a_failure_of_ruff_is_not_an_empty_result(script, tmp_path):
    with pytest.raises(SystemExit, match="ruff failed"):
        script.ruff_rows([], str(tmp_path / "missing.txt"))
