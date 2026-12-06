"""3.22 JS/TS analysis cache without the tree-sitter parser (the regex fallback, e.g. on
Python 3.8): the cached result is the fresh one, and a result computed with the parser
is not reused without it (or the other way round)."""

import pytest

from slop_detector.core import SlopDetector
from slop_detector.languages import js_analyzer

SRC = 'function log() {\n  console.log("x");\n  var y = 1 == 2;\n  return y;\n}\n'


def _setup(tmp_path):
    db = tmp_path / "cache" / "analysis_cache.db"
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(f"advanced:\n  analysis_cache_db: '{db.as_posix()}'\n", encoding="utf-8")
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "log.js").write_text(SRC, encoding="utf-8")
    return str(cfg), root


def _js(cfg, root, read_only=False):
    result = SlopDetector(config_path=cfg, read_only=read_only).analyze_project(str(root))
    return [r.to_dict() for r in result.js_file_results]


def _counting(monkeypatch, name):
    calls = []
    real = getattr(js_analyzer.JSAnalyzer, name)
    monkeypatch.setattr(
        js_analyzer.JSAnalyzer, name, lambda *a, **k: calls.append(1) or real(*a, **k)
    )
    return calls


def test_a_regex_fallback_result_is_reused_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    cfg, root = _setup(tmp_path)
    fresh = _js(cfg, root, read_only=True)
    assert fresh[0]["ast_mode"] is False
    filled = _js(cfg, root)
    calls = _counting(monkeypatch, "_analyze_regex")
    assert _js(cfg, root) == filled == fresh
    assert calls == []


@pytest.mark.skipif(not js_analyzer._TS_AVAILABLE, reason="needs the tree-sitter parser")
def test_an_entry_is_bound_to_whether_the_parser_ran(tmp_path, monkeypatch):
    cfg, root = _setup(tmp_path)
    with_parser = _js(cfg, root)
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", False)
    calls = _counting(monkeypatch, "_analyze_regex")
    without = _js(cfg, root)
    assert calls and without[0]["ast_mode"] is False
    monkeypatch.setattr(js_analyzer, "_TS_AVAILABLE", True)
    assert _js(cfg, root) == with_parser
