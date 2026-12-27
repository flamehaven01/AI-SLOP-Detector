"""Shared test setup: keep the suite away from the developer's real home.

History, the analysis cache and the self-calibrator store their databases
under ~/.slop-detector. Their default paths are computed when the modules are
imported, so a test that only sets HOME/USERPROFILE still reaches the real
files. Every test runs with an empty fake home instead, and the session fails
if the real ~/.slop-detector changed during the run.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Tuple

import pytest

from slop_detector import analysis_cache
from slop_detector.history import HistoryTracker
from slop_detector.ml.self_calibrator import SelfCalibrator

REAL_SLOP_HOME = Path.home() / ".slop-detector"
# git finds safe.directory in the global config under the real home; keep it
# reachable once HOME/USERPROFILE point elsewhere.
REAL_GIT_CONFIG_GLOBAL = os.environ.get("GIT_CONFIG_GLOBAL") or str(
    Path(os.environ.get("HOME") or Path.home()) / ".gitconfig"
)


def _stat_tree(root: Path) -> Dict[str, Tuple[int, int]]:
    if not root.is_dir():
        return {}
    snap = {}
    for path in root.rglob("*"):
        if path.is_file():
            st = path.stat()
            snap[str(path.relative_to(root))] = (st.st_size, st.st_mtime_ns)
    return snap


_REAL_BEFORE = _stat_tree(REAL_SLOP_HOME)


@pytest.fixture
def real_slop_home() -> Path:
    """The developer's real ~/.slop-detector, as seen before any test ran."""
    return REAL_SLOP_HOME


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", REAL_GIT_CONFIG_GLOBAL)
    # what a screen test draws must not depend on the terminal the suite is started from
    monkeypatch.setenv("TERM", "xterm-256color")
    for name in ("NO_COLOR", "FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE"):
        monkeypatch.delenv(name, raising=False)
    store = home / ".slop-detector"
    monkeypatch.setattr(HistoryTracker, "DEFAULT_DB", store / "history.db")
    monkeypatch.setattr(SelfCalibrator, "DEFAULT_DB", store / "history.db")
    monkeypatch.setattr(analysis_cache, "DEFAULT_CACHE_DB", store / "analysis_cache.db")
    return home


def pytest_sessionfinish(session, exitstatus):
    after = _stat_tree(REAL_SLOP_HOME)
    changed = sorted(
        k for k in set(_REAL_BEFORE) | set(after) if _REAL_BEFORE.get(k) != after.get(k)
    )
    if changed:
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(
                "REAL HOME CHANGED during the run (writer not identified): %s under %s"
                % (", ".join(changed), REAL_SLOP_HOME),
                red=True,
            )
        session.exitstatus = 1
