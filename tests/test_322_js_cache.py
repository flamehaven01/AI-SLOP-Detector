"""3.22 JS/TS analysis cache: a cached result is the fresh result, and is reused only for
the same bytes, path, scan root, config and engine. Read-only scans neither read nor
write it; a damaged entry is recomputed."""

import hashlib
import json
import os
import sqlite3

import pytest

from slop_detector import analysis_cache
from slop_detector.core import SlopDetector
from slop_detector.languages import js_analyzer
from slop_detector.semantic import SemanticFinding

pytestmark = pytest.mark.skipif(
    not js_analyzer._TS_AVAILABLE, reason="tree-sitter ([js] extra) is not installed"
)

SRC = (
    "export {};\n"
    "function writeRecord(record) {\n  return null;\n}\n"
    "function save(record) {\n  writeRecord(record);\n  return { ok: true };\n}\n"
    'function log() {\n  console.log("x");\n  var y = 1 == 2;\n  return y;\n}\n'
)
TEST_SRC = 'it("x", () => {\n  console.log("noise");\n});\n'


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _config(tmp_path, hollow=True, extra=""):
    db = tmp_path / "cache" / "analysis_cache.db"
    value = "true" if hollow else "false"
    text = f"advanced:\n  js_hollow_enabled: {value}\n  analysis_cache_db: '{db.as_posix()}'\n"
    return str(_write(tmp_path / f"cfg_{value}{len(extra)}.yaml", text + extra)), db


def _project(tmp_path):
    root = tmp_path / "proj"
    _write(root / "src" / "save.js", SRC)
    _write(root / "src" / "save.test.js", TEST_SRC)
    return root


def _js(result):
    return [r.to_dict() for r in result.js_file_results]


def _rows(db):
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT file_path FROM language_analysis_cache").fetchall()


def _explode(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("a cache hit must not analyze again")

    monkeypatch.setattr(js_analyzer.JSAnalyzer, "_analyze_ast", boom)


def test_a_hit_is_the_fresh_result_and_skips_analysis(tmp_path, monkeypatch):
    cfg, db = _config(tmp_path)
    root = _project(tmp_path)
    fresh = _js(SlopDetector(config_path=cfg, read_only=True).analyze_project(str(root)))
    filled = _js(SlopDetector(config_path=cfg).analyze_project(str(root)))
    assert len(_rows(db)) == len(filled) == 2
    _explode(monkeypatch)
    hit = _js(SlopDetector(config_path=cfg).analyze_project(str(root)))
    assert fresh == filled == hit
    assert any(r["semantic_findings"] for r in hit)  # the channel's candidates survive
    assert any(r["masked_issues"] for r in hit)  # and the test-file masking


def test_a_hit_restores_the_result_objects(tmp_path, monkeypatch):
    cfg, _ = _config(tmp_path)
    root = _project(tmp_path)
    SlopDetector(config_path=cfg).analyze_project(str(root))
    _explode(monkeypatch)
    result = SlopDetector(config_path=cfg).analyze_project(str(root))
    save = next(r for r in result.js_file_results if r.file_path.endswith("save.js"))
    assert isinstance(save.issues[0], js_analyzer.JSIssue)
    assert isinstance(save.function_metrics[0], js_analyzer.FunctionMetrics)
    assert all(isinstance(f, SemanticFinding) for f in save.semantic_findings)
    assert "success_without_effect" in {f.kind for f in save.semantic_findings}


def test_read_only_scans_neither_read_nor_write_the_cache(tmp_path, monkeypatch):
    cfg, db = _config(tmp_path)
    root = _project(tmp_path)
    SlopDetector(config_path=cfg, read_only=True).analyze_project(str(root))
    assert not db.exists()
    SlopDetector(config_path=cfg).analyze_project(str(root))
    calls = []
    real = js_analyzer.JSAnalyzer._analyze_ast
    monkeypatch.setattr(
        js_analyzer.JSAnalyzer, "_analyze_ast", lambda *a, **k: calls.append(1) or real(*a, **k)
    )
    SlopDetector(config_path=cfg, read_only=True).analyze_project(str(root))
    assert len(calls) == 2


@pytest.mark.parametrize(
    "change", ["content", "same_size_mtime", "hollow", "config", "root", "engine", "grammar"]
)
def test_a_changed_input_is_analyzed_again(tmp_path, monkeypatch, change):
    cfg, db = _config(tmp_path)
    root = _project(tmp_path)
    SlopDetector(config_path=cfg).analyze_project(str(root))
    scan = root
    if change == "content":
        _write(root / "src" / "save.js", SRC + "function more() {\n  return 1;\n}\n")
    elif change == "same_size_mtime":  # only the bytes tell the change
        path = root / "src" / "save.js"
        before = path.stat()
        path.write_bytes(path.read_bytes().replace(b'"x"', b'"z"'))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = path.stat()
        assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    elif change == "grammar":
        from slop_detector.languages import js_cache

        monkeypatch.setattr(js_cache, "_versions", lambda: "tree-sitter=0.0.0")
    elif change == "hollow":
        cfg, _ = _config(tmp_path, hollow=False)
    elif change == "config":
        cfg, _ = _config(tmp_path, extra="  patterns_only: true\n")
    elif change == "root":
        scan = root / "src"  # the same file below another scan root
    else:
        monkeypatch.setattr(analysis_cache, "CACHE_ENGINE_VERSION", "analysis-cache-test")
    fresh = _js(SlopDetector(config_path=cfg, read_only=True).analyze_project(str(scan)))
    calls = []
    real = js_analyzer.JSAnalyzer._analyze_ast
    monkeypatch.setattr(
        js_analyzer.JSAnalyzer, "_analyze_ast", lambda *a, **k: calls.append(1) or real(*a, **k)
    )
    again = _js(SlopDetector(config_path=cfg).analyze_project(str(scan)))
    assert calls, change
    assert again == fresh


def _store(conn, path, payload, digest=True):
    """Replace an entry's payload; with digest=False its stored digest goes stale."""
    sql = "UPDATE language_analysis_cache SET result_json = ?"
    args = [payload]
    if digest:
        sql += ", payload_sha256 = ?"
        args.append(hashlib.sha256(payload.encode("utf-8")).hexdigest())
    conn.execute(sql + " WHERE file_path = ?", (*args, path))


def _damage(data, damage):
    if damage == "wrong_shape":
        return {"x": 1}
    if damage == "other_bytes":  # a payload bound to other bytes than the key says
        data["source_sha256"] = "0" * 64
    elif damage == "unmeasured":  # a state the cache never stores
        data["semantic_coverage"] = {**data["semantic_coverage"], "state": "UNMEASURED"}
    else:  # changed_value: still valid JSON, the stored digest no longer matches
        data["slop_score"] = data["slop_score"] + 50.0
    return data


@pytest.mark.parametrize(
    "damage", ["not_json", "wrong_shape", "other_bytes", "unmeasured", "changed_value"]
)
def test_a_damaged_entry_is_recomputed(tmp_path, damage):
    cfg, db = _config(tmp_path)
    root = _project(tmp_path)
    fresh = _js(SlopDetector(config_path=cfg).analyze_project(str(root)))
    with sqlite3.connect(db) as conn:
        for path, payload in conn.execute(
            "SELECT file_path, result_json FROM language_analysis_cache"
        ).fetchall():
            if damage == "not_json":
                _store(conn, path, "{not json")
                continue
            new = json.dumps(_damage(json.loads(payload), damage))
            # every other damage keeps the digest consistent: one check at a time
            _store(conn, path, new, digest=damage != "changed_value")
    assert _js(SlopDetector(config_path=cfg).analyze_project(str(root))) == fresh


def test_a_table_from_a_development_build_is_replaced(tmp_path):
    cfg, db = _config(tmp_path)
    root = _project(tmp_path)
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as conn:  # the JS table without payload_sha256
        conn.execute(
            "CREATE TABLE language_analysis_cache (file_path TEXT NOT NULL, language TEXT"
            " NOT NULL, file_size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, sha256 TEXT"
            " NOT NULL, engine_version TEXT NOT NULL, config_fingerprint TEXT NOT NULL,"
            " result_json TEXT NOT NULL, PRIMARY KEY (file_path, language))"
        )
        conn.execute(
            "CREATE TABLE file_analysis_cache (file_path TEXT PRIMARY KEY, file_size INTEGER"
            " NOT NULL, mtime_ns INTEGER NOT NULL, sha256 TEXT NOT NULL, engine_version TEXT"
            " NOT NULL, config_fingerprint TEXT NOT NULL, result_json TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO file_analysis_cache VALUES ('a.py', 1, 1, 'h', 'e', 'c', '{}')")
    SlopDetector(config_path=cfg).analyze_project(str(root))
    assert len(_rows(db)) == 2  # JS results are stored again
    with sqlite3.connect(db) as conn:  # and the Python cache is untouched
        assert conn.execute("SELECT file_path FROM file_analysis_cache").fetchall() == [("a.py",)]


def test_the_key_names_the_options_the_analyzer_runs_with(tmp_path):
    cfg_off, _ = _config(tmp_path, hollow=False)
    cfg_on, _ = _config(tmp_path, hollow=True)
    root = _project(tmp_path)
    detector = SlopDetector(config_path=cfg_off)
    detector._get_js_analyzer()  # created with the channel off
    detector.config.config["advanced"]["js_hollow_enabled"] = True  # config changed later
    detector.analyze_project(str(root))
    fresh_on = _js(SlopDetector(config_path=cfg_on, read_only=True).analyze_project(str(root)))
    assert _js(SlopDetector(config_path=cfg_on).analyze_project(str(root))) == fresh_on


def test_a_failing_cache_database_falls_back_to_analysis(tmp_path, monkeypatch):
    cfg, _ = _config(tmp_path)
    root = _project(tmp_path)
    fresh = _js(SlopDetector(config_path=cfg, read_only=True).analyze_project(str(root)))

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(analysis_cache.FileAnalysisCache, "get_language", broken)
    monkeypatch.setattr(analysis_cache.FileAnalysisCache, "put_languages", broken)
    assert _js(SlopDetector(config_path=cfg).analyze_project(str(root))) == fresh


def test_results_are_written_in_batches(tmp_path, monkeypatch):
    from slop_detector.languages import js_cache

    monkeypatch.setattr(js_cache.PendingWrites, "FLUSH_ROWS", 2)
    batches = []
    real = analysis_cache.FileAnalysisCache.put_languages
    monkeypatch.setattr(
        analysis_cache.FileAnalysisCache,
        "put_languages",
        lambda self, rows: batches.append(len(rows)) or real(self, rows),
    )
    cfg, db = _config(tmp_path)
    root = _project(tmp_path)
    _write(root / "src" / "third.js", "function third() {\n  return 3;\n}\n")
    SlopDetector(config_path=cfg).analyze_project(str(root))
    assert batches == [2, 1]  # a full batch, then the rest at the end of the list
    assert len(_rows(db)) == 3


def test_an_unmeasured_result_is_not_stored(tmp_path):
    cfg, db = _config(tmp_path)
    root = tmp_path / "proj"
    _write(root / "src" / "broken.js", "function (\n")  # a parse error: UNMEASURED
    result = SlopDetector(config_path=cfg).analyze_project(str(root))
    (only,) = result.js_file_results
    assert only.semantic_coverage.get("state") == "UNMEASURED"
    assert _rows(db) == []


def test_a_single_file_scan_reuses_its_entry(tmp_path, monkeypatch):
    cfg, _ = _config(tmp_path)
    path = _write(tmp_path / "one" / "save.js", SRC)
    detector = SlopDetector(config_path=cfg)
    first = detector.analyze_js_file(str(path)).to_dict()
    _explode(monkeypatch)
    assert SlopDetector(config_path=cfg).analyze_js_file(str(path)).to_dict() == first
