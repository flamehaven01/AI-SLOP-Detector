"""3.20 legacy cleanup.

D1. The --fix patches for pass_placeholder and ellipsis_placeholder replaced the
body with `raise NotImplementedError`, which the next scan reports as
not_implemented: one unfinished body traded for another. They are withdrawn;
the detection rules stay.

D2. --gate, --governance and --emit-leda-yaml predate the fix loop. They still
run in 3.20 and say on stderr that they are deprecated; stdout and the exit code
stay as they were (the VS Code extension reads `--gate --json`).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from slop_detector.autofix import engine as autofix
from slop_detector.autofix.engine import FixEngine
from slop_detector.cli import main


@pytest.mark.parametrize(
    "pattern_id, body", [("pass_placeholder", "pass"), ("ellipsis_placeholder", "...")]
)
def test_d1_a_placeholder_body_is_not_rewritten(tmp_path, pattern_id, body):
    src = tmp_path / "m.py"
    before = f"def todo():\n    {body}\n".encode("utf-8")
    src.write_bytes(before)
    issue = SimpleNamespace(pattern_id=pattern_id, line=2, column=0)
    result = FixEngine().fix_file(str(src), [issue], dry_run=False)
    assert pattern_id not in autofix._PATCHERS
    assert result.change_count == 0 and pattern_id in result.unfixable
    assert src.read_bytes() == before


def _run(argv, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    code = main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def project(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "app.py").write_text(
        "def load(path):\n    return open(path).read()\n", encoding="utf-8"
    )
    (tmp_path / "home").mkdir()
    return proj


@pytest.mark.parametrize(
    "flag, extra",
    [
        ("--gate", ["--json"]),
        ("--governance", []),
        ("--emit-leda-yaml", ["--leda-output", "leda.yaml"]),
    ],
)
def test_d2_a_legacy_option_still_runs_and_says_so_on_stderr(
    flag, extra, project, tmp_path, monkeypatch, capsys
):
    target = [str(project / "app.py")] if flag == "--gate" else ["--project", str(project)]
    base_code, base_out, _ = _run(
        target + extra[:1] if flag == "--gate" else target, tmp_path, monkeypatch, capsys
    )
    code, out, err = _run(target + [flag] + extra, tmp_path, monkeypatch, capsys)
    assert f"{flag} is deprecated" in err, err
    assert "deprecated" not in out
    if flag == "--gate":
        assert out.startswith(base_out.rstrip()[:200])  # the JSON first, then the decision
    assert code == base_code
