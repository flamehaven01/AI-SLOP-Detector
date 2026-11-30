"""3.19: the legacy `--fix` writes only edits that keep the file as it was
around them, and never calls an edit a fix.

Observed with 3.19.0 (2026-11-28): `except: pass` became `except Exception as e:`
with the body dropped (a SyntaxError, reported as "Fixed 1 issues"); on Windows an
LF file was rewritten with CRLF; undecodable bytes were dropped on read.
"""

from __future__ import annotations

from types import SimpleNamespace

from slop_detector.autofix import engine as autofix
from slop_detector.autofix.engine import FixEngine
from slop_detector.cli_commands import _run_autofix


def _issue(pattern_id: str, line: int):
    return SimpleNamespace(pattern_id=pattern_id, line=line, column=0)


def test_a_bare_except_is_never_rewritten(tmp_path):
    src = tmp_path / "m.py"
    before = b"def a():\n    try: run()\n    except: pass\n    return 1\n"
    src.write_bytes(before)
    result = FixEngine().fix_file(str(src), [_issue("bare_except", 3)], dry_run=False)
    assert "bare_except" not in autofix._PATCHERS
    assert result.change_count == 0
    assert src.read_bytes() == before


def test_an_edit_keeps_the_line_endings_of_the_file(tmp_path):
    # 3.20: the pass/ellipsis patches are gone; the mutable-default patch carries the check.
    src = tmp_path / "m.py"
    src.write_bytes(b"def load(cache=[]):\n    return cache\n\n\nx = 1\n")
    result = FixEngine().fix_file(str(src), [_issue("mutable_default_arg", 1)], dry_run=False)
    assert result.change_count == 1
    assert src.read_bytes() == b"def load(cache=None):\n    return cache\n\n\nx = 1\n"

    crlf = tmp_path / "w.py"
    crlf.write_bytes(b"def load(cache=[]):\r\n    return cache\r\n")
    FixEngine().fix_file(str(crlf), [_issue("mutable_default_arg", 1)], dry_run=False)
    assert crlf.read_bytes() == b"def load(cache=None):\r\n    return cache\r\n"


def test_a_file_that_does_not_decode_is_left_alone(tmp_path):
    src = tmp_path / "m.py"
    before = b"def todo():\n    pass\n# \xff\xfe\n"
    src.write_bytes(before)
    result = FixEngine().fix_file(str(src), [_issue("pass_placeholder", 2)], dry_run=False)
    assert result.change_count == 0
    assert result.refused
    assert src.read_bytes() == before


def test_an_edit_that_breaks_the_syntax_is_refused_and_not_counted(tmp_path, monkeypatch):
    def broken(lines, idx, issue):
        return autofix.FixChange("pass_placeholder", idx + 1, lines[idx], "    pass(\n", 0.8)

    monkeypatch.setitem(autofix._PATCHERS, "pass_placeholder", broken)
    src = tmp_path / "m.py"
    before = b"def todo():\n    pass\n"
    src.write_bytes(before)
    for dry_run in (True, False):
        result = FixEngine().fix_file(str(src), [_issue("pass_placeholder", 2)], dry_run=dry_run)
        assert result.change_count == 0
        assert not result.changed
        assert "syntax" in result.refused
    assert src.read_bytes() == before


def test_the_cli_calls_edits_unverified_and_points_to_prove(tmp_path, capsys):
    src = tmp_path / "m.py"
    src.write_bytes(b"def load(cache=[]):\n    return cache\n")
    scan = SimpleNamespace(file_path=str(src), pattern_issues=[_issue("mutable_default_arg", 1)])

    _run_autofix(scan, dry_run=True)
    dry = capsys.readouterr()
    assert "Proposed 1 unverified edits" in dry.out
    assert "deprecated" in dry.err and "prove" in dry.err
    assert src.read_bytes() == b"def load(cache=[]):\n    return cache\n"

    _run_autofix(scan, dry_run=False)
    applied = capsys.readouterr()
    assert "Applied 1 unverified edits" in applied.out
    assert "Fixed" not in applied.out
    assert "deprecated" in applied.err
