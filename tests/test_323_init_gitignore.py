"""`--init` leaves `.gitignore` alone (behavior change in 3.23).

Before 3.23 an init appended `.slopconfig.yaml` to `.gitignore`, saying the file
holds `domain_overrides`; a generated file has `domain_overrides: []`, and an
ignored config makes CI, teammates and other checkouts scan with defaults. Now
the init writes no `.gitignore`, keeps an existing one byte for byte, says so in
one line when that file already ignores the config, and still says the config
can name internal modules and paths.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from slop_detector.cli import main
from slop_detector.config import generate_slopconfig_template


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("def f(a):\n    return a\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return root


def test_init_writes_no_gitignore(repo):
    assert main(["--init", str(repo)]) == 0
    assert (repo / ".slopconfig.yaml").exists()
    assert not (repo / ".gitignore").exists()


def test_an_existing_gitignore_is_kept_byte_for_byte(repo):
    text = b"build/\r\n*.pyc\n"
    (repo / ".gitignore").write_bytes(text)
    assert main(["--init", str(repo)]) == 0
    assert (repo / ".gitignore").read_bytes() == text


@pytest.mark.parametrize("line", [".slopconfig.yaml", "/.slopconfig.yaml"])
def test_a_gitignore_that_ignores_the_config_is_named(repo, capsys, line):
    text = f"build/\n{line}\n".encode("utf-8")
    (repo / ".gitignore").write_bytes(text)
    assert main(["--init", str(repo)]) == 0
    out = capsys.readouterr().out
    assert ".gitignore ignores .slopconfig.yaml" in out
    assert (repo / ".gitignore").read_bytes() == text


def test_no_notice_when_the_config_is_not_ignored(repo, capsys):
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    assert main(["--init", str(repo)]) == 0
    assert ".gitignore ignores" not in capsys.readouterr().out


def test_the_init_says_what_the_config_can_reveal(repo, capsys):
    assert main(["--init", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "internal modules and paths" in out
    assert "is in .gitignore" not in out
    assert "acceptable-complexity" not in out


def test_the_template_no_longer_claims_a_gitignore_entry():
    text = generate_slopconfig_template()
    assert "in .gitignore by default" not in text
    assert "acceptable-complexity" not in text
    assert "internal modules and paths" in text
