"""Tests never reach the developer's real ~/.slop-detector (history, cache, telemetry)."""

from __future__ import annotations

from pathlib import Path

from slop_detector import analysis_cache, telemetry
from slop_detector.history import HistoryTracker
from slop_detector.ml.self_calibrator import SelfCalibrator


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def test_default_stores_are_outside_the_real_home(real_slop_home):
    defaults = {
        "home": Path.home() / ".slop-detector",
        "history": HistoryTracker.DEFAULT_DB,
        "self_calibrator": SelfCalibrator.DEFAULT_DB,
        "analysis_cache": analysis_cache.DEFAULT_CACHE_DB,
        "telemetry": telemetry._telemetry_home(),
    }
    leaking = {name: str(path) for name, path in defaults.items() if _inside(path, real_slop_home)}
    assert leaking == {}
