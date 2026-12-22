"""The project LDR is a line-weighted mean of its files, and the files that hold
low-density code are named with their share.

Until 3.23.2 the project LDR was 0.6 * min + 0.4 * mean over files: a 4-line
stub helper next to a 160-line file moved it from 1.0 to 0.2, while the share of
code it stood for was 4/164. Now `avg_ldr` is sum(ldr * lines) / sum(lines) over
the files with code, `ldr_low_density_share` is the share of those lines in
files below `thresholds.ldr.acceptable`, and `ldr_low_density_files` lists them.
The other project values do not change (pinned below).
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import pytest

from slop_detector.core import SlopDetector

# 40 functions of 4 code lines each: 160 lines, LDR 1.0.
DENSE = "\n".join(
    f"def f{i}(x):\n    y = x * {i}\n    z = y + {i}\n    return z - x\n" for i in range(40)
)
# Two stub functions: 4 lines, LDR 0.0.
HELPER = "def todo_a():\n    pass\n\n\ndef todo_b():\n    pass\n"
# 40 stub functions: 80 lines, LDR 0.0.
STUBS = "\n".join(f"def g{i}(x):\n    pass\n" for i in range(40))
# One real function, two stubs: 7 lines, LDR 4/7.
MIXED = (
    "import os\n\n\ndef real(p):\n    return os.path.join(p, 'x')\n\n\n"
    "def later():\n    pass\n\n\ndef stub():\n    raise NotImplementedError\n"
)


def _scan(root: Path, files: Dict[str, str], config: str = ""):
    root.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    path = None
    if config:
        path = root.parent / f"{root.name}.yaml"
        path.write_text(config, encoding="utf-8")
    detector = SlopDetector(config_path=str(path) if path else None, read_only=True)
    return detector.analyze_project(str(root))


def _weighted(project) -> float:
    rows = [(r.ldr.ldr_score, r.ldr.total_lines) for r in project.file_results]
    return sum(score * lines for score, lines in rows) / sum(lines for _, lines in rows)


def test_the_project_ldr_is_the_line_weighted_mean_of_its_files(tmp_path):
    project = _scan(tmp_path / "p", {"core.py": DENSE, "helper.py": HELPER, "mixed.py": MIXED})
    assert [r.ldr.total_lines for r in project.file_results] == [160, 4, 7]  # the case intended
    assert project.avg_ldr == pytest.approx(_weighted(project), abs=1e-12)


def test_a_small_stub_helper_moves_the_project_ldr_only_by_its_share_of_lines(tmp_path):
    base = _scan(tmp_path / "a", {"core.py": DENSE})
    more = _scan(tmp_path / "b", {"core.py": DENSE, "helper.py": HELPER})
    assert base.avg_ldr == pytest.approx(1.0)
    # The helper is 4 of 164 lines and its LDR differs from the rest by at most 1.
    assert base.avg_ldr - more.avg_ldr <= 4 / 164 + 1e-12


def test_a_large_low_density_file_shows_in_the_share_and_is_named(tmp_path):
    project = _scan(tmp_path / "p", {"core.py": DENSE, "stubs.py": STUBS})
    assert project.ldr_low_density_share == pytest.approx(80 / 240, abs=1e-12)
    files = project.ldr_low_density_files
    assert [Path(entry["file"]).name for entry in files] == ["stubs.py"]
    assert files[0]["lines"] == 80
    assert files[0]["ldr"] == pytest.approx(0.0)
    assert files[0]["share"] == pytest.approx(80 / 240, abs=1e-12)


def test_the_file_shares_add_up_to_the_project_share(tmp_path):
    project = _scan(
        tmp_path / "p",
        {"core.py": DENSE, "stubs.py": STUBS, "helper.py": HELPER, "mixed.py": MIXED},
    )
    files = project.ldr_low_density_files
    assert len(files) == 3  # stubs, helper, mixed: every file below 0.60
    total = sum(r.ldr.total_lines for r in project.file_results)
    for entry in files:
        assert entry["share"] == pytest.approx(entry["lines"] / total, abs=1e-12)
    assert sum(entry["share"] for entry in files) == pytest.approx(
        project.ldr_low_density_share, abs=1e-12
    )


def test_copying_every_file_changes_no_project_ldr_value(tmp_path):
    files = {"core.py": DENSE, "stubs.py": STUBS, "mixed.py": MIXED}
    once = _scan(tmp_path / "once", files)
    thrice = _scan(
        tmp_path / "thrice",
        {f"c{n}_{name}": text for n in range(3) for name, text in files.items()},
    )
    assert thrice.avg_ldr == pytest.approx(once.avg_ldr, abs=1e-12)
    assert thrice.ldr_low_density_share == pytest.approx(once.ldr_low_density_share, abs=1e-12)


def test_the_boundary_is_the_configured_acceptable_ldr(tmp_path):
    files = {"core.py": DENSE, "mixed.py": MIXED}  # mixed.py: LDR 4/7 = 0.571
    default = _scan(tmp_path / "d", files)
    assert [Path(e["file"]).name for e in default.ldr_low_density_files] == ["mixed.py"]
    lower = _scan(tmp_path / "l", files, "thresholds:\n  ldr:\n    acceptable: 0.5\n")
    assert lower.ldr_low_density_files == []
    assert lower.ldr_low_density_share == 0.0


def test_the_json_carries_the_new_keys(tmp_path):
    data = _scan(tmp_path / "p", {"core.py": DENSE, "stubs.py": STUBS}).to_dict()
    assert data["ldr_low_density_share"] == pytest.approx(80 / 240, abs=1e-12)
    assert [Path(e["file"]).name for e in data["ldr_low_density_files"]] == ["stubs.py"]
    assert set(data["ldr_low_density_files"][0]) == {"file", "lines", "ldr", "share"}


def test_the_values_other_than_ldr_are_unchanged(tmp_path):
    # Recorded with 3.23.2 on this fixture (2026-12-21) before the change.
    project = _scan(tmp_path / "p", {"core.py": DENSE, "helper.py": HELPER, "mixed.py": MIXED})
    assert project.weighted_deficit_score == pytest.approx(3.5695521023882666, abs=1e-12)
    assert project.avg_deficit_score == pytest.approx(43.35206711944732, abs=1e-12)
    assert project.avg_inflation == pytest.approx(0.0, abs=1e-12)
    assert project.avg_ddc == pytest.approx(1.0, abs=1e-12)
    assert project.overall_status.value == "clean"
