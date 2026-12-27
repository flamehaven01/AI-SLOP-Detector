"""Whether a finding that is gone was in the file it was reported in, and the values the
snapshot gives that file are the ones it has.

A snapshot can add up (service/score_check.py) and still not be of the code it names.
The bytes it names by SHA-256 are looked up in git and analyzed again as that file; a
finding they do not have was never there, so nothing was fixed.

The same detector reads the original, so this finds a snapshot that is not of the code,
not a rule that is wrong.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

CONFIRMED = "CONFIRMED"
NOT_CHECKED = "NOT_CHECKED"
NOT_IN_ORIGINAL = "not_in_original"
# the ids of the findings, the score inputs, what it gives about its functions
_Original = Tuple[Set[str], Dict[str, Any], Dict[str, Any]]
# These read the project's declarations, its other modules and the installed packages, which
# can have changed with the fix: not seeing one again does not show it was never there.
_READS_OUTSIDE_THE_FILE = frozenset(
    {
        "phantom_import",
        "phantom_member",
        "provider_conflict",
        "undeclared_dependency",
        "undeclared_optional_dependency",
        "runtime_unavailable_dependency",
        "declared_outside_primary_metadata",
    }
)


def _git(root: Path, *args: str) -> Optional[bytes]:
    try:
        done = subprocess.run(
            ["git", "-c", "core.quotepath=off", "-c", "log.showSignature=false", *args],
            cwd=str(root),
            capture_output=True,
            check=True,
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return done.stdout


def _blobs(root: Path, rel: str) -> Iterator[str]:
    """The stored versions of the file: HEAD, the index, then its history, newest first."""
    for spec in (f"HEAD:./{rel}", f":./{rel}"):
        found = _git(root, "rev-parse", "--verify", "--quiet", spec)
        if found:
            yield found.decode("ascii").strip()
    history = _git(
        root, "log", "--format=", "--raw", "--no-abbrev", "--no-renames", "--", f":(literal){rel}"
    )
    for line in (history or b"").splitlines():
        fields = line.split()  # :mode mode old new status path
        if len(fields) >= 5:
            yield from (blob.decode("ascii") for blob in (fields[3], fields[2]) if blob.strip(b"0"))


def original_bytes(root: Path, rel: str, sha256: str) -> Optional[bytes]:
    """The version of the file with this SHA-256, or None. Git can store LF and check out
    CRLF, so each stored version is compared in both forms."""
    seen: Set[str] = set()
    for blob in _blobs(root, rel):
        if blob in seen:
            continue
        seen.add(blob)
        stored = _git(root, "cat-file", "blob", blob)
        if stored is None:
            continue
        for data in (stored, stored.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")):
            if hashlib.sha256(data).hexdigest() == sha256:
                return data
    return None


class Origin:
    """The findings of the original files and what the snapshot has to give for them, each
    file read and analyzed at most once. inputs: the score inputs of an analyzed file
    (prove._score_inputs); evidence: what its path and bytes give about its functions
    (prove._evidence). JS/TS and Go: only the functions are compared, their rules are not
    run on the original, so a finding there is never CONFIRMED."""

    def __init__(
        self,
        root: Path,
        detector: Any,
        inputs: Callable[[Any], Dict[str, Any]],
        evidence: Callable[[str, bytes], Dict[str, Any]],
    ) -> None:
        self.root = root
        self.detector = detector
        self.inputs = inputs
        self.evidence = evidence
        self._read_files: Dict[str, Optional[_Original]] = {}

    def state(self, item: Dict[str, Any], entry: Dict[str, Any]) -> str:
        """`entry`: the inventory entry of the item's file in the snapshot."""
        rel = item["file"]
        if rel not in self._read_files:
            self._read_files[rel] = self._read(rel, entry["sha256"])
        original = self._read_files[rel]
        if original is None:
            return NOT_CHECKED
        ids, inputs, evidence = original
        score = entry.get("score")
        if score is not None and any(score[name] != value for name, value in inputs.items()):
            return NOT_IN_ORIGINAL
        if any(entry.get(name) != value for name, value in evidence.items()):
            return NOT_IN_ORIGINAL
        if not rel.endswith(".py"):
            return NOT_CHECKED
        if item["id"] in ids:
            return CONFIRMED
        return NOT_CHECKED if item["rule"] in _READS_OUTSIDE_THE_FILE else NOT_IN_ORIGINAL

    def _read(self, rel: str, sha256: str) -> Optional[_Original]:
        from slop_detector.ai_report import item_id
        from slop_detector.report_view import file_items

        data = original_bytes(self.root, rel, sha256)
        if data is None:
            return None
        if not rel.endswith(".py"):
            return set(), {}, self.evidence(rel, data)
        text = data.decode("utf-8-sig", errors="ignore")  # as the scan decodes a file
        result = self.detector.analyze_code_string(text, rel, str(self.root))
        items: List[Any] = file_items(result)
        ids = {item_id(item, str(self.root)) for item in items}
        return ids, self.inputs(result), self.evidence(rel, data)
