"""3.20 legacy cleanup.

D1. The --fix patches for pass_placeholder and ellipsis_placeholder replaced the
body with `raise NotImplementedError`, which the next scan reports as
not_implemented: one unfinished body traded for another. They are withdrawn;
the detection rules stay.

D2. --gate, --governance and --emit-calibration-yaml predate the fix loop. They still
run in 3.20 and say on stderr that they are deprecated; stdout and the exit code
stay as they were (the VS Code extension reads `--gate --json`).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import yaml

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


def test_d2_gate_json_then_the_decision_the_extension_reads(project, tmp_path, monkeypatch, capsys):
    base_code, base_out, _ = _run(
        [str(project / "app.py"), "--json"], tmp_path, monkeypatch, capsys
    )
    code, out, err = _run(
        [str(project / "app.py"), "--json", "--gate"], tmp_path, monkeypatch, capsys
    )
    assert "--gate is deprecated" in err and "deprecated" not in out
    assert code == base_code
    report, _, decision = out.partition("\n[Gate Decision]\n")
    assert json.loads(report) == json.loads(base_out)  # the whole JSON, unchanged
    body = [line.strip() for line in decision.splitlines() if line.startswith("  ")]
    field = {
        line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip() for line in body if ":" in line
    }
    # what vscode-extension/src/backendText.ts parseGateDecision reads
    assert (field["Status"], field["Allowed"]) in {("PASS", "True"), ("HALT", "False")}, field
    assert any(line.startswith("sr9=") for line in body), body


def test_d2_governance_still_writes_its_session(project, tmp_path, monkeypatch, capsys):
    base_code, _, _ = _run(["--project", str(project)], tmp_path, monkeypatch, capsys)
    code, out, err = _run(
        ["--project", str(project), "--governance"], tmp_path, monkeypatch, capsys
    )
    assert "--governance is deprecated" in err and "deprecated" not in out
    assert code == base_code
    session = json.loads((project / ".cr-ep" / "session.json").read_text(encoding="utf-8"))
    assert session


def test_d2_the_injection_yaml_is_still_written(project, tmp_path, monkeypatch, capsys):
    base_code, _, _ = _run(["--project", str(project)], tmp_path, monkeypatch, capsys)
    code, out, err = _run(
        ["--project", str(project), "--emit-calibration-yaml", "--calibration-output", "out.yaml"],
        tmp_path,
        monkeypatch,
        capsys,
    )
    assert "--emit-calibration-yaml is deprecated" in err and "deprecated" not in out
    assert code == base_code
    payload = yaml.safe_load((tmp_path / "out.yaml").read_text(encoding="utf-8"))
    assert isinstance(payload, dict) and payload


def test_d2_pre_323_option_spellings_still_work(project, tmp_path, monkeypatch, capsys):
    code, out, err = _run(
        [
            "--project",
            str(project),
            "--emit-leda-yaml",
            "--leda-output",
            "old.yaml",
            "--leda-profile",
            "public",
        ],
        tmp_path,
        monkeypatch,
        capsys,
    )
    assert "--emit-calibration-yaml is deprecated" in err
    payload = yaml.safe_load((tmp_path / "old.yaml").read_text(encoding="utf-8"))
    assert isinstance(payload, dict) and payload
    assert payload["security"]["classification"] == "public"


# D4. The mutable_default_arg patch turned `x=[]` into `x=None` and added no guard: the
# function then returned None, or failed on None, where it had a list. It is withdrawn;
# the detection rule stays.


def test_d4_a_mutable_default_is_reported_and_not_rewritten(tmp_path, capsys):
    from slop_detector.cli_commands import _run_autofix
    from slop_detector.core import SlopDetector

    src = tmp_path / "m.py"
    before = b"def collect(value, items=[]):\n    items.append(value)\n    return items\n"
    src.write_bytes(before)
    found = SlopDetector(read_only=True).analyze_file(str(src)).pattern_issues
    issues = [i for i in found if i.pattern_id == "mutable_default_arg"]
    assert issues, [i.pattern_id for i in found]
    assert "mutable_default_arg" not in autofix._PATCHERS
    result = FixEngine().fix_file(str(src), issues, dry_run=False)
    assert result.change_count == 0 and "mutable_default_arg" in result.unfixable
    _run_autofix(SimpleNamespace(file_path=str(src), pattern_issues=issues), dry_run=True)
    assert "Proposed 0 unverified edits" in capsys.readouterr().out
    assert src.read_bytes() == before
