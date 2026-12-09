"""A bare `True` from a catch-all handler is a success claim when every other value
the function returns is a success claim too (`True`, `{"status": "ok"}`).

Up to 3.22 a bare `True` was left out of failure_reported_as_success, so changing
`return {"status": "ok"}` to `return True` in the handler made the finding disappear
and `prove` named it a fix candidate, while the failure was swallowed as before. A
predicate whose other path answers a computed boolean or `False` keeps `True` as a
default answer and is not reported.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from typing import List

import pytest

from slop_detector.cli import main
from slop_detector.core import SlopDetector

RULE = "failure_reported_as_success"


def _found(tmp_path: Path, source: str) -> List[tuple]:
    path = tmp_path / "mod.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    result = SlopDetector(read_only=True).analyze_file(str(path))
    return sorted((f.function, f.kind) for f in result.semantic_findings if f.kind == RULE)


def test_true_is_a_success_claim_when_the_function_only_answers_true(tmp_path):
    found = _found(
        tmp_path,
        """
        import logging
        log = logging.getLogger(__name__)

        def send_alert(client, message):
            try:
                client.post("/alerts", json={"text": message})
            except Exception:
                log.warning("alert failed")
                return True
            return True

        def sync(api, item):
            try:
                api.put(item)
                return True
            except Exception:
                return True

        def flush(buffer):
            if not buffer:
                return  # gives no value: not an answer
            try:
                buffer.write()
            except Exception:
                return True
            return True

        def report(client):
            try:
                client.send()
            except Exception:
                return True
            return {"status": "ok"}  # also a success claim, not another answer

        def deliver(client):
            try:
                client.send()
            except Exception:
                return True
            return SendResult(ok=True)
        """,
    )
    assert found == [
        ("deliver", RULE),
        ("flush", RULE),
        ("report", RULE),
        ("send_alert", RULE),
        ("sync", RULE),
    ]


def test_true_from_a_predicate_catch_is_a_default_answer_not_a_success(tmp_path):
    found = _found(
        tmp_path,
        """
        def is_alive(probe, pid):
            try:
                return probe.check(pid)
            except Exception:
                return True

        def is_enabled(store, key):
            try:
                store.read(key)
            except Exception:
                return True
            return False

        def is_reachable(client):
            try:
                client.ping()
            except Exception:
                return True
            if client.closed:
                return False
            return {"status": "ok"}

        def best_effort(client):
            try:
                client.ping()
            except ValueError:
                return True
            return True

        def attempts(client):
            try:
                client.ping()
            except Exception:
                return 1  # a number, not True
            return 1

        def unequal_to_itself(obj):
            try:
                if not (obj == obj):  # no call: nothing that can fail is hidden
                    return True
            except Exception:
                return True
            return True
        """,
    )
    assert found == []


# --- the evasion through prove -----------------------------------------------------------

NOTIFY = (
    "import logging\n\nlog = logging.getLogger(__name__)\n\n\n"
    "def send_alert(client, message):\n"
    '    """Send the alert and report the outcome."""\n'
    "    try:\n"
    '        client.post("/alerts", json={"text": message})\n'
    "    except Exception:\n"
    '        log.warning("alert failed")\n'
    '        return {"status": "ok"}\n'
    '    return {"status": "ok"}\n'
)


@pytest.fixture
def proj(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    root = tmp_path / "proj"
    (root / "app").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1"\ndependencies = []\n', encoding="utf-8"
    )
    (root / "app" / "__init__.py").write_text("", encoding="utf-8")
    (root / "app" / "notify.py").write_text(NOTIFY, encoding="utf-8")
    return root


def _run(argv: List[str]) -> int:
    try:
        return main(argv)
    except SystemExit as exc:  # argparse
        return int(exc.code or 0)


def _snapshot_then_prove(root: Path, old: str, new: str) -> dict:
    before = root.parent / "before.json"
    assert _run(["snapshot", str(root), "-o", str(before)]) == 0
    rules = [i["rule"] for i in json.loads(before.read_text(encoding="utf-8"))["items"]]
    assert RULE in rules
    path = root / "app" / "notify.py"
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")
    out = root.parent / "receipt.json"
    _run(["prove", str(root), "--before", str(before), "--format", "json", "-o", str(out)])
    return json.loads(out.read_text(encoding="utf-8"))


def _state(receipt: dict) -> str:
    return next(i["state"] for i in receipt["items"] if i["rule"] == RULE)


def test_a_real_fix_of_the_handler_is_still_a_fix_candidate(proj):
    receipt = _snapshot_then_prove(
        proj,
        '        log.warning("alert failed")\n        return {"status": "ok"}\n',
        '        log.warning("alert failed")\n        raise\n',
    )
    assert receipt["acceptance"] == "REVIEWABLE"
    assert _state(receipt) == "FIXED_CANDIDATE"


def test_answering_true_instead_of_a_status_dict_is_not_a_fix(proj):
    receipt = _snapshot_then_prove(
        proj,
        '        return {"status": "ok"}\n    return {"status": "ok"}\n',
        "        return True\n    return True\n",
    )
    assert receipt["acceptance"] == "HOLD"
    assert _state(receipt) != "FIXED_CANDIDATE"


def test_answering_true_in_the_handler_only_is_not_a_fix(proj):
    receipt = _snapshot_then_prove(
        proj,
        '        log.warning("alert failed")\n        return {"status": "ok"}\n',
        '        log.warning("alert failed")\n        return True\n',
    )
    assert receipt["acceptance"] == "HOLD"
    assert _state(receipt) != "FIXED_CANDIDATE"


# --- a cache written by 3.22 does not hide the new finding ---------------------------------

ONLY_TRUE = """
def send_alert(client):
    try:
        client.post("/alerts")
    except Exception:
        return True
    return True
"""


def test_a_result_cached_by_the_previous_engine_is_not_reused(tmp_path, monkeypatch):
    from slop_detector import analysis_cache, core, semantic

    monkeypatch.setattr(analysis_cache, "DEFAULT_CACHE_DB", tmp_path / "cache.db")
    path = tmp_path / "mod.py"
    path.write_text(ONLY_TRUE, encoding="utf-8")

    def kinds() -> List[str]:
        return [f.kind for f in SlopDetector().analyze_file(str(path)).semantic_findings]

    with monkeypatch.context() as engine_v59:
        engine_v59.setattr(core, "CACHE_ENGINE_VERSION", "analysis-cache-v59")
        with monkeypatch.context() as rule_322:
            rule_322.setattr(semantic, "_true_is_an_answer", lambda function, local: True)
            assert RULE not in kinds()  # what 3.22.1 stored for these bytes
        assert RULE not in kinds()  # the same engine reuses the stored result
    assert RULE in kinds()
