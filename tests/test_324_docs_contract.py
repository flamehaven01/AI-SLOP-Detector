"""3.24.0: what the public docs and npm types say about the new contract is what the code has."""

import re
from pathlib import Path

from slop_detector.config import Config
from slop_detector.mcp.contract import HINTS, RETRYABLE
from slop_detector.models import DDCResult, LDRResult

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def _interface(name):
    body = re.search(
        rf"export interface {name} \{{(.*?)\n\}}", _read("npm-wrapper/types.d.ts"), re.S
    )
    return set(re.findall(r"^  (\w+)\??:", body.group(1), re.M))


def test_the_guide_lists_every_mcp_failure_code():
    section = _read("docs/GUIDE.md").split("#### MCP answers and failures")[1]
    table = section.split("| `error` | When |")[1].split("\n\n")[0]
    first_cells = [row.split("|")[1] for row in table.splitlines() if row.startswith("| `")]
    assert {code for cell in first_cells for code in re.findall(r"`(\w+)`", cell)} == set(HINTS)
    assert RETRYABLE == {"busy"}  # the sentence above the table


def test_the_npm_types_have_every_key_of_the_metrics():
    ldr = LDRResult(total_lines=1, logic_lines=1, empty_lines=0, ldr_score=1.0, grade="excellent")
    ddc = DDCResult([], [], [], [], [], usage_ratio=1.0, grade="EXCELLENT")
    assert set(ldr.to_dict()) <= _interface("LdrResult")
    assert set(ddc.to_dict()) <= _interface("DdcResult")
    assert {"ldr_low_density_share", "ldr_low_density_files"} <= _interface("ScanOutput")
    assert _interface("LowDensityFile") == {"file", "lines", "ldr", "share"}


def test_the_documented_defaults_and_scores_are_the_ones_in_use():
    math = _read("docs/MATH_MODELS.md")
    default = Config.DEFAULT_CONFIG["exceptions"]["abc_interface"]["penalty_reduction"]
    assert f"penalty_reduction, default {default}" in math
    weight = Config.DEFAULT_CONFIG["weights"]["ddc"]
    for n in (1, 5, 10):
        ddc = DDCResult(
            [], [], ["x"] * n, [], [], usage_ratio=0.0, grade="SUSPICIOUS", runtime_import_count=n
        )
        points = 100 * (1 - ddc.scored_usage_ratio**weight)
        assert f"| {n} of {n} | {points:.1f} | 84.2 |" in math
