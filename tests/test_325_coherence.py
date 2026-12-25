"""3.25: the coherence value is left out of the reports people read.

One file with a single import moves it as far as a different project would, and
it does not tell code from empty functions. JSON keeps the keys."""

import math

import pytest

from slop_detector.cli_parsers import _build_arg_parser
from slop_detector.core import SlopDetector
from slop_detector.core_topology import compute_coherence_vr_exact
from slop_detector.renderer_html import generate_html_report
from slop_detector.renderer_markdown import generate_markdown_report
from slop_detector.renderer_rich import print_rich_report
from slop_detector.renderer_text import generate_text_report

MODULES = {
    "a.py": "def add(a, b):\n    total = a + b\n    return total\n",
    "b.py": "def sub(a, b):\n    total = a - b\n    return total\n",
    "c.py": "def mul(a, b):\n    total = a * b\n    return total\n",
}


def _scan(root, **extra):
    for name, text in {**MODULES, **extra}.items():
        (root / name.replace("_py", ".py")).write_text(text, encoding="utf-8")
    return SlopDetector().analyze_project(str(root))


def _rich(result, capsys):
    print_rich_report(result)
    return capsys.readouterr().out


@pytest.mark.parametrize("report", ["text", "markdown", "html", "rich"])
def test_reports_for_people_do_not_show_it(report, tmp_path, capsys):
    result = _scan(tmp_path)
    assert result.coherence_level == "vr_structural"
    shown = {
        "text": generate_text_report,
        "markdown": generate_markdown_report,
        "html": generate_html_report,
        "rich": lambda r: _rich(r, capsys),
    }[report](result)
    assert "a.py" in shown or "Project" in shown
    assert "coheren" not in shown.lower()
    assert "cohesive" not in shown.lower()


def test_json_keeps_the_value(tmp_path):
    result = _scan(tmp_path)
    data = result.to_dict()
    exact = compute_coherence_vr_exact([entry.dcf for entry in result.file_results])
    assert data["coherence_level"] == "vr_structural"
    assert data["structural_coherence"] == round(exact, 4) < 1.0


def test_one_small_file_moves_the_value_but_not_the_score(tmp_path):
    """Why it is not shown: the limit the guide states."""
    (tmp_path / "x").mkdir()
    (tmp_path / "y").mkdir()
    before = _scan(tmp_path / "x")
    after = _scan(tmp_path / "y", small_py="from a import add\n")
    assert before.structural_coherence - after.structural_coherence > 0.4
    assert after.overall_status == before.overall_status


def test_the_lowest_value_is_not_zero():
    nothing_shared = [{"Import": 1.0}, {"Return": 1.0}]
    assert compute_coherence_vr_exact(nothing_shared) == pytest.approx(1 - math.sqrt(math.log(2)))


def test_the_options_say_where_the_value_is():
    options = {o: a.help for a in _build_arg_parser()._actions for o in a.option_strings}
    for option in ("--topology-ceiling", "--topology-mode"):
        assert "structural_coherence" in options[option] and "JSON" in options[option]
