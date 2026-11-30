"""3.20 detection reliability: observed false negatives and false positives.

C1. lint_escape skipped every line that held a string literal, so a real
suppression comment after a string on the same line was never reported
(`with open(path, newline="") as handle:  # type: ignore`, seen on a real
repository). Only comment tokens are matched now; text inside a string is still
not a comment, and a line that is only a comment is still not reported.
"""

from __future__ import annotations

import ast
from pathlib import Path

from slop_detector.patterns.python_lint import LintEscapePattern


def _escapes(source: str):
    issues = LintEscapePattern().check(ast.parse(source), Path("m.py"), source)
    return [(i.line, i.column, i.message) for i in issues]


def test_c1_a_suppression_after_a_string_is_reported():
    source = 'def read(path):\n    with open(path, newline="") as handle:  # type: ignore\n        return handle.read()\n'
    found = _escapes(source)
    assert [(line, msg) for line, _, msg in found] == [
        (2, "Type error suppressed with '# type: ignore'")
    ], found
    assert found[0][1] == source.splitlines()[1].index("# type")


def test_c1_bare_noqa_after_a_string_is_reported():
    found = _escapes('MESSAGE = "text"  # noqa\n')
    assert [m for _, _, m in found] == ["Bare '# noqa' suppresses ALL linter warnings on this line"]


def test_c1_the_column_is_the_comment_not_a_hash_in_the_string():
    source = 'SEP = "#"; WIDTH = 1  # pylint: disable=invalid-name\n'
    found = _escapes(source)
    assert [(c, m) for _, c, m in found] == [
        (source.index("# pylint"), "Pylint check disabled inline")
    ], found


def test_c1_text_inside_a_string_is_not_a_comment():
    source = (
        'HINT = "add # noqa to silence it"\n'
        'MARK = "# type: ignore"  # the marker text, not a suppression\n'
        "def f():\n"
        '    """Example:\n\n        x = 1  # type: ignore\n    """\n'
        "    return HINT\n"
    )
    assert _escapes(source) == []


def test_c1_a_line_that_is_only_a_comment_is_still_not_reported():
    assert _escapes("# type: ignore\nVALUE = 1\n") == []


# C2. `import hydra` with hydra-core declared was phantom_import HIGH, and its message
# said no dependency declaration supplies 'hydra': the declaration was there, only the
# names hydra-core provides were not known. hydra-core -> hydra joins the shipped
# mapping (Hydra's documented import name; AUDIT_PENDING: no artifact was checked),
# and an unknown provider is worded as not identified, naming the declared
# distributions whose import names are not known as where to look.

import re  # noqa: E402

from slop_detector.core import SlopDetector  # noqa: E402

_EXTENSION_MODULE = re.compile(r"\bsupplies ['\"]([A-Za-z_][\w.]*)['\"]")  # codeActions.ts


def _import_findings(tmp_path, dependencies, source):
    deps = ", ".join(f'"{d}"' for d in dependencies)
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "demo"\nversion = "0.1"\ndependencies = [{deps}]\n', encoding="utf-8"
    )
    path = tmp_path / "m.py"
    path.write_text(source, encoding="utf-8")
    result = SlopDetector(read_only=True).analyze_file(str(path))
    return {
        i.subject: i
        for i in result.pattern_issues
        if i.subject in ("hydra", "example", "zzz_ghost")
    }


USES = "import hydra\nimport example\nimport zzz_ghost\n\n\ndef f():\n    return hydra, example, zzz_ghost\n"


def test_c2_hydra_core_supplies_hydra(tmp_path):
    found = _import_findings(tmp_path, ["hydra-core", "example-core", "pillow"], USES)
    hydra = found["hydra"]
    assert (hydra.pattern_id, hydra.severity.value) == ("runtime_unavailable_dependency", "medium")
    assert hydra.evidence["provider_state"] == "MAPPING_SUPPORTED"
    assert hydra.evidence["mapping_audit"] == "AUDIT_PENDING"


def test_c2_an_unknown_core_suffix_is_not_taken_as_a_provider(tmp_path):
    found = _import_findings(tmp_path, ["hydra-core", "example-core", "pillow"], USES)
    for name in ("example", "zzz_ghost"):
        issue = found[name]
        assert (issue.pattern_id, issue.severity.value) == ("phantom_import", "high"), name
        assert issue.evidence["provider_state"] == "PROVIDER_UNKNOWN"
        # where to look, not a match: hydra-core and pillow have known names
        assert issue.evidence["unresolved_declarations"] == ["example-core"], name


def test_c2_an_unknown_provider_is_not_identified_not_absent(tmp_path):
    found = _import_findings(tmp_path, ["example-core"], USES)
    message = found["zzz_ghost"].message
    assert (
        "no installed distribution, dependency declaration or known provider supplies"
        not in message
    )
    assert "not identified" in message and "example-core" in message, message
    assert _EXTENSION_MODULE.search(message).group(1) == "zzz_ghost"  # Quick Fix still reads it


def test_c2_without_unresolved_declarations_nothing_is_listed(tmp_path):
    found = _import_findings(tmp_path, ["pillow"], USES)
    issue = found["zzz_ghost"]
    assert "unresolved_declarations" not in issue.evidence
    assert _EXTENSION_MODULE.search(issue.message).group(1) == "zzz_ghost"
