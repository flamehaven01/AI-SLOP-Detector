"""The constants of the score, held by values worked out by hand.

A test that reads a constant from the code and computes the expectation with it passes
whatever the constant becomes. Every number below was derived on paper from the formulas in
docs/MATH_MODELS.md (sections 2 and 4); the derivation is beside it. If one fails, the score
of every scanned project has changed: that is a decision, not a refactoring.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from slop_detector.cli import main
from slop_detector.config import Config, ConfigError
from slop_detector.core_scoring import compute_deficit_breakdown, compute_gqg
from slop_detector.metrics.inflation import InflationCalculator

DEFAULTS = {"ldr": 0.40, "inflation": 0.30, "ddc": 0.20, "purity": 0.10}


def _ldr(value):
    return SimpleNamespace(ldr_score=value)


def _ddc(value):
    return SimpleNamespace(usage_ratio=value, scored_usage_ratio=value)


# -- the floor of the logarithm, 1e-4 ------------------------------------------------------


@pytest.mark.parametrize(
    "ldr, inflation, ddc, purity, want",
    [
        # one dimension at 0, the others perfect: (1e-4) ** weight = 10 ** (-4 * weight)
        (0.0, 0.0, 1.0, 1.0, 0.025118864315),  # 10 ** -1.6
        (1.0, 1.0, 1.0, 1.0, 0.063095734448),  # 10 ** -1.2
        (1.0, 0.0, 0.0, 1.0, 0.158489319246),  # 10 ** -0.8
        (1.0, 0.0, 1.0, 0.0, 0.398107170553),  # 10 ** -0.4
        (0.0, 1.0, 0.0, 0.0, 0.0001),  # everything at 0: the floor itself
        # above the floor nothing is lifted: 0.01 ** 0.4 = 10 ** -0.8
        (0.01, 0.0, 1.0, 1.0, 0.158489319246),
    ],
)
def test_a_dimension_at_zero_counts_as_one_ten_thousandth(ldr, inflation, ddc, purity, want):
    got = compute_gqg(DEFAULTS, _ldr(ldr), inflation, _ddc(ddc), purity)
    assert got == pytest.approx(want, rel=1e-9)


def test_the_breakdown_uses_the_same_floor():
    """ldr 0 and ddc 0.01 lose 0.4 * 4 and 0.2 * 2 decades: 1.6 and 0.4, so 80% and 20% of a
    deficit of 100 * (1 - 10 ** -2) = 99."""
    got = compute_deficit_breakdown(DEFAULTS, _ldr(0.0), 0.0, _ddc(0.01), 1.0, 99.0, 99.0)
    assert got["ldr_penalty"] == 79.2 and got["ddc_penalty"] == 19.8
    assert got["inflation_penalty"] == got["purity_penalty"] == 0.0


# -- inflation: factor 10, complexity divisor 10, at least 15 lines, at most 10 ------------


@pytest.mark.parametrize(
    "words, lines, complexity, want",
    [
        (1, 20, 1.0, 0.5),  # 1/20 * 10
        (3, 100, 1.0, 0.3),  # 3/100 * 10
        (1, 20, 11.0, 1.0),  # the same, * (1 + 10/10)
        (1, 20, 6.0, 0.75),  # the same, * (1 + 5/10)
        (1, 20, 0.0, 0.5),  # simpler than 1 is not cheaper
        (3, 5, 1.0, 2.0),  # 5 lines count as 15: 3/15 * 10
        (3, 15, 1.0, 2.0),
        (3, 16, 1.0, 1.875),  # 3/16 * 10
        (30, 20, 1.0, 10.0),  # 15, held at 10
        (1, 0, 1.0, 10.0),  # words and no code at all
        (0, 0, 1.0, 0.0),
    ],
)
def test_the_inflation_formula(words, lines, complexity, want):
    got = InflationCalculator(Config())._compute_inflation_score(words, lines, complexity, False)
    assert got == pytest.approx(want, rel=1e-12)


# -- the weights ---------------------------------------------------------------------------


def test_the_default_weights():
    assert Config().get_weights() == DEFAULTS


def test_a_missing_weight_is_not_filled_in_by_the_formula():
    """The defaults are written once, in config.py; a second copy can drift from it."""
    partial = {"ldr": 0.4, "inflation": 0.3, "ddc": 0.2}
    with pytest.raises(KeyError):
        compute_gqg(partial, _ldr(1.0), 0.0, _ddc(1.0), 1.0)
    with pytest.raises(KeyError):
        compute_deficit_breakdown(partial, _ldr(1.0), 0.0, _ddc(1.0), 1.0, 0.0, 0.0)


ALL_ZERO = "weights: {ldr: 0, inflation: 0.0, ddc: 0, purity: 0}\n"
NOT_A_NUMBER = "weights: {ldr: .nan}\n"


@pytest.fixture
def scanned(tmp_path):
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "m.py").write_text("def f(x):\n    pass\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "text, said", [(ALL_ZERO, "above 0"), (NOT_A_NUMBER, "weights.ldr: Input should be a finite")]
)
def test_weights_that_give_no_score_are_refused(scanned, capsys, text, said):
    """All zero ended a scan in a division by zero and left `snapshot` with exit code 0. NaN
    made every score null, and a null score passed the CI gate."""
    config = scanned / "c.yaml"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=said):
        Config(str(config))

    proj, out = str(scanned / "proj"), scanned / "before.json"
    assert main(["scan", proj, "--config", str(config), "--ci-mode", "hard", "--no-history"]) != 0
    assert said in capsys.readouterr().err
    assert main(["snapshot", proj, "--config", str(config), "-o", str(out)]) == 2
    assert said in capsys.readouterr().err and not out.exists()


def test_a_number_that_is_not_one_is_refused_everywhere(tmp_path):
    config = tmp_path / "c.yaml"
    config.write_text("thresholds: {ldr: {critical: .nan}}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="thresholds.ldr.critical: Input should be a finite"):
        Config(str(config))


@pytest.mark.parametrize(
    "text",
    [
        "weights: {ldr: 1, inflation: 0, ddc: 0, purity: 0}\n",
        "weights: {ldr: 0, inflation: 0, ddc: 0}\n",  # purity keeps its default
        "weights: {ldr: 0, inflation: 0, ddc: 0, purity: null}\n",
    ],
)
def test_one_weight_is_enough(scanned, capsys, text):
    config = scanned / "c.yaml"
    config.write_text(text, encoding="utf-8")
    target = str(scanned / "proj" / "m.py")
    assert main(["scan", target, "--config", str(config), "--json", "--no-history"]) == 0
    assert isinstance(json.loads(capsys.readouterr().out)["deficit_score"], float)
