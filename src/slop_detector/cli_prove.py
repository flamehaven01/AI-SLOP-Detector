"""`snapshot` and `prove`: the before and after of one fix (service/prove.py).

Exit codes of `prove`: 0 REVIEWABLE, 1 HOLD, 2 an input it refuses (no receipt).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def _write(text: str, output: Optional[str]) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _reason(item: Dict[str, Any]) -> str:
    """The reason, and for a fix candidate whether the original file had the finding."""
    return item["reason"] + (f" (origin: {item['origin']})" if "origin" in item else "")


def _markdown(receipt: Dict[str, Any]) -> str:
    lines: List[str] = [
        f"# Prove receipt: {receipt['acceptance']}",
        "",
        f"reasons: {', '.join(receipt['reasons']) or 'none'}",
        "",
        f"fix candidates confirmed in the original file: {receipt['origins']['CONFIRMED']}, "
        f"not checked: {receipt['origins']['NOT_CHECKED']} (not checked is not verified)",
        "",
    ]
    held = receipt.get("held_by_decision") or {}
    if held:
        lines += ["held by decision:"]
        lines += [f"- {reason}: {', '.join(ids)}" for reason, ids in held.items()]
        lines += [""]
    changed = receipt.get("changed")
    if changed is not None:
        counts = ", ".join(f"{state} {n}" for state, n in changed["counts"].items())
        by_id = {i["id"]: i for i in receipt["items"]}
        lines += [
            f"changed items: {len(changed['ids'])} of {len(receipt['items'])} ({counts}); "
            f"new findings: {changed['new_findings']}",
        ]
        if receipt["measurement_changes"]:
            lines += [f"measurement changed: {', '.join(receipt['measurement_changes'])}"]
        lines += [
            "",
            "| id | state | reason | rule | file |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {i['id']} | {i['state']} | {_reason(i)} | {i['rule']} | {i['file']} |"
            for i in (by_id[fid] for fid in changed["ids"])
        ]
        lines += ["", "all items:"]
    lines += [
        "| id | state | reason | rule | file | symbol |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {i['id']} | {i['state']} | {_reason(i)} | {i['rule']} | {i['file']} | {i['symbol']} |"
        for i in receipt["items"]
    ]
    advisory = [i for i in receipt["items"] if "comparison" in i]
    if advisory:
        lines += [
            "",
            "advisory comparison (the measurements differ; not a verdict, the items stay HOLD):",
        ]
        lines += [
            f"- {i['id']}: {i['comparison']['state']} {i['comparison']['reason']}" for i in advisory
        ]
    meanings = receipt.get("reason_meanings") or {}
    if meanings:
        lines += ["", "what the reasons mean:"]
        lines += [f"- {code}: {meaning}" for code, meaning in meanings.items()]
    if receipt["new_items"]:
        lines += ["", "new findings:"]
        lines += [f"- {n['rule']} in {n['file']} (+{n['count']})" for n in receipt["new_items"]]
    lines += ["", "tests: NOT_MEASURED", ""] + [f"- {limit}" for limit in receipt["limits"]]
    return "\n".join(lines) + "\n"


def run(command: str, argv: Sequence[str]) -> int:
    from slop_detector.service.prove import ProveInputError, check_output, prove, take_snapshot
    from slop_detector.service.scan import ScanFailedError

    parser = argparse.ArgumentParser(prog=f"slop-detector {command}")
    parser.add_argument("target", help="project directory")
    parser.add_argument("-o", "--output", help="write to this file instead of stdout")
    parser.add_argument(
        "--config", help="config file to scan with (SLOP_CONFIG wins over it)", default=None
    )
    if command == "prove":
        parser.add_argument("--before", required=True, help="snapshot taken before the fix")
        parser.add_argument("--decisions", help="verify record (ai-slop-verify-record/1)")
        parser.add_argument("--format", choices=("json", "md"), default="json")
    args = parser.parse_args(list(argv))
    target = Path(args.target)
    if not target.is_dir():
        print(f"[!] {target} is not a project directory", file=sys.stderr)
        return 2
    try:
        if args.output:
            before = Path(args.before) if command == "prove" else None
            check_output(Path(args.output), before)
    except ProveInputError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 2
    config = Path(args.config) if args.config else None
    try:
        if command == "snapshot":
            snap = take_snapshot(target, config)
        else:
            receipt = prove(
                target, Path(args.before), Path(args.decisions) if args.decisions else None, config
            )
    except (ProveInputError, ScanFailedError) as exc:  # ScanFailedError: e.g. a bad config
        print(f"[!] {exc}", file=sys.stderr)
        return 2
    if command == "snapshot":
        _write(json.dumps(snap, indent=1, ensure_ascii=False) + "\n", args.output)
        print(f"snapshot {snap['self_digest']}", file=sys.stderr)
        return 0
    text = (
        _markdown(receipt)
        if args.format == "md"
        else json.dumps(receipt, indent=1, ensure_ascii=False) + "\n"
    )
    _write(text, args.output)
    return 0 if receipt["acceptance"] == "REVIEWABLE" else 1
