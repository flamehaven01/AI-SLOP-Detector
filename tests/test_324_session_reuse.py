"""An MCP session analyzes again only the files that changed, and answers as a fresh scan.

Until 3.23.2 every MCP call analyzed the whole project again: its scans are
read-only and the analysis cache is a file. The server now keeps the same cache in
memory for its lifetime (analysis_cache.SessionAnalysisCache): the same keys, so a
result is reused only for the same bytes, configuration, environment and project
context, and nothing is written to disk.

A result that names another project file's bytes (the sha256 of a same-named sibling
in import evidence) is not stored: its key says nothing about that file. The disk
cache of the CLI had this defect too.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from slop_detector import analysis_cache
from slop_detector.core import SlopDetector
from slop_detector.languages.js_analyzer import JSAnalyzer

FILES = {
    "pyproject.toml": "[project]\nname = 'demo'\nversion = '0'\n",
    "pkg/__init__.py": "",
    "pkg/helper.py": "def a():\n    return 1\n",
    # `import helper` is not what a package file loads: the finding names the sibling
    # pkg/helper.py with its sha256.
    "pkg/main.py": "import helper\n\n\ndef run():\n    return helper.a()\n",
    "pkg/todo.py": "def later():\n    pass\n",
    # Nothing provides `added_later` yet; its finding names no other file, so it is stored.
    "pkg/uses.py": "import added_later\n\n\ndef use():\n    return added_later.go()\n",
    "web/app.js": "function go(a) {\n  console.log(a);\n  return a;\n}\n",
}


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "proj"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def analyzed(monkeypatch):
    """The names of the files really analyzed (not reused), in order."""
    names = []
    python, js = SlopDetector._build_file_analysis, JSAnalyzer.analyze

    def spy_python(self, file_path, *args, **kwargs):
        names.append(Path(file_path).name)
        return python(self, file_path, *args, **kwargs)

    def spy_js(self, file_path, *args, **kwargs):
        names.append(Path(file_path).name)
        return js(self, file_path, *args, **kwargs)

    monkeypatch.setattr(SlopDetector, "_build_file_analysis", spy_python)
    monkeypatch.setattr(JSAnalyzer, "analyze", spy_js)
    return names


def _scan(root: Path, config=None) -> str:
    detector = SlopDetector(config_path=str(config) if config else None, read_only=True)
    return json.dumps(detector.analyze_project(str(root)).to_dict())


def _edit(root: Path) -> None:
    (root / "pkg/todo.py").write_text("def later():\n    return 5\n", encoding="utf-8")


def _edit_js(root: Path) -> None:
    (root / "web/app.js").write_text("function go(a) {\n  return a;\n}\n", encoding="utf-8")


def _edit_sibling(root: Path) -> None:
    (root / "pkg/helper.py").write_text("def a():\n    return 2222\n", encoding="utf-8")


def _add(root: Path) -> None:
    (root / "added_later.py").write_text("def go():\n    return 1\n", encoding="utf-8")


def _edit_unseen_by_stat(root: Path) -> None:
    path = root / "pkg/todo.py"
    stat, text = path.stat(), path.read_text(encoding="utf-8")
    path.write_text(text.replace("pass", "x=1 "), encoding="utf-8")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert (path.stat().st_size, path.stat().st_mtime_ns) == (stat.st_size, stat.st_mtime_ns)


def _delete_sibling(root: Path) -> None:
    (root / "pkg/helper.py").unlink()


def _declare(root: Path) -> None:
    text = FILES["pyproject.toml"] + "dependencies = ['added_later']\n"
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


CHANGES = {
    "nothing": lambda root: None,
    "one file": _edit,
    "one file, same size and mtime": _edit_unseen_by_stat,
    "a js file": _edit_js,
    "the sibling a finding names": _edit_sibling,
    "the missing module added": _add,
    "the sibling deleted": _delete_sibling,
    "a dependency declared": _declare,
}


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_a_reused_scan_is_byte_identical_to_a_fresh_one(proj, change):
    cache = analysis_cache.SessionAnalysisCache()
    with analysis_cache.session_cache_scope(cache):
        before = _scan(proj)
        CHANGES[change](proj)
        reused = _scan(proj)
    fresh = _scan(proj)
    assert reused == fresh
    assert (reused == before) is (change == "nothing")  # the change shows in the result


def test_another_configuration_is_another_result(proj, tmp_path, analyzed):
    config = tmp_path / "other.yaml"
    config.write_text("patterns:\n  disabled: [empty_except, pass_placeholder]\n", encoding="utf-8")
    with analysis_cache.session_cache_scope(analysis_cache.SessionAnalysisCache()):
        _scan(proj)
        analyzed.clear()
        reused = _scan(proj, config)
        assert "todo.py" in analyzed
    assert reused == _scan(proj, config)


def test_only_changed_files_are_analyzed_again(proj, analyzed):
    with analysis_cache.session_cache_scope(analysis_cache.SessionAnalysisCache()):
        _scan(proj)
        assert sorted(analyzed) == ["app.js", "helper.py", "main.py", "todo.py", "uses.py"]
        analyzed.clear()
        _edit(proj)
        _scan(proj)
    # main.py's finding names helper.py's bytes, so main.py is never reused
    assert sorted(analyzed) == ["main.py", "todo.py"]


def test_a_read_only_scan_outside_a_session_reuses_nothing(proj, analyzed):
    with analysis_cache.session_cache_scope(analysis_cache.SessionAnalysisCache()):
        _scan(proj)
    analyzed.clear()
    _scan(proj)
    assert "todo.py" in analyzed


def test_a_disabled_cache_is_off_in_a_session_too(proj, tmp_path, analyzed):
    config = tmp_path / "off.yaml"
    config.write_text("advanced:\n  analysis_cache_enabled: false\n", encoding="utf-8")
    with analysis_cache.session_cache_scope(analysis_cache.SessionAnalysisCache()):
        _scan(proj, config)
        analyzed.clear()
        _scan(proj, config)
    assert "todo.py" in analyzed


def test_the_disk_cache_does_not_serve_the_old_hash_of_a_sibling(proj, tmp_path):
    config = tmp_path / "disk.yaml"
    db = (tmp_path / "cache.db").as_posix()
    config.write_text(f"advanced:\n  analysis_cache_db: '{db}'\n", encoding="utf-8")

    def cached() -> str:
        return json.dumps(SlopDetector(str(config)).analyze_project(str(proj)).to_dict())

    cached()
    assert (tmp_path / "cache.db").is_file()  # the case intended
    _edit_sibling(proj)
    assert cached() == _scan(proj, config)


def test_the_mcp_server_reuses_within_its_session_and_writes_nothing(proj, analyzed, monkeypatch):
    if sys.version_info < (3, 10):
        pytest.skip("the MCP SDK needs Python 3.10+")
    pytest.importorskip("mcp.server.mcpserver")
    from slop_detector.mcp.server import _build_server, _call_tool

    monkeypatch.chdir(proj.parent)  # a file written to the working directory shows too

    def files():
        return {p: p.read_bytes() for p in proj.parent.rglob("*") if p.is_file()}

    on_disk = files()
    server = _build_server(proj)

    def order() -> str:
        answer = asyncio.run(server.call_tool("slop_work_order", {"target": str(proj)}))
        return answer.content[0].text

    order()
    analyzed.clear()
    again = order()
    assert analyzed == ["main.py"]
    assert files() == on_disk
    assert again == _call_tool("slop_work_order", {"target": str(proj)}, proj)["content"][0]["text"]
    analyzed.clear()
    _edit(proj)
    order()
    assert sorted(analyzed) == ["main.py", "todo.py"]
