"""3.25.0: one Python score. `languages.get_analyzer_for_file("x.py")` gave a second
scorer of its own (from 2.5.0), whose score, unused imports and grade were not those of
the detector. It gives the detector now."""

from __future__ import annotations

from pathlib import Path

import pytest

from slop_detector.core import SlopDetector
from slop_detector.languages import LANGUAGE_ANALYZERS, get_analyzer_for_file

SRC = Path(__file__).resolve().parents[1] / "src" / "slop_detector"
CODE = {
    "stubs": "import os\n\n\ndef a():\n    pass\n\n\ndef b():\n    pass\n",
    "re_export": "from os import path\n\n__all__ = ['path']\n",
    "attribute": "import os\n\n\ndef sep():\n    return os.sep\n",
    "syntax_error": "def f(:\n",
}


def _same(path: Path) -> None:
    ours = SlopDetector(read_only=True).analyze_file(str(path)).to_dict()
    for analyzer in (get_analyzer_for_file(str(path)), LANGUAGE_ANALYZERS[".py"]()):
        assert analyzer.analyze(str(path)).to_dict() == ours


@pytest.mark.parametrize("name", sorted(CODE))
def test_the_lookup_gives_the_result_of_the_detector(name, tmp_path):
    path = tmp_path / f"{name}.py"
    path.write_text(CODE[name], encoding="utf-8")
    _same(path)


@pytest.mark.parametrize("rel", ["autofix/__init__.py", "ai_report_md.py"])
def test_a_real_module_has_one_score(rel):
    _same(SRC / rel)


def test_the_suffix_is_read_in_any_case(tmp_path):
    path = tmp_path / "A.PY"
    path.write_text(CODE["stubs"], encoding="utf-8")
    _same(path)


def test_the_lookup_writes_nothing(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    path = tmp_path / "m.py"
    path.write_text(CODE["stubs"], encoding="utf-8")
    get_analyzer_for_file(str(path)).analyze(str(path))
    assert list(home.iterdir()) == []


def test_an_unknown_suffix_is_still_refused():
    with pytest.raises(ValueError, match="Unsupported file extension"):
        get_analyzer_for_file("a.txt")
