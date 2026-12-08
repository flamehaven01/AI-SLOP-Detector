"""`config propose`: a configuration change backed by reviewed decisions
(service/proposal_k2.py).

Exit codes: 0 every proposal REVIEWABLE, or ABSTAIN (nothing to propose);
1 a proposal HOLD or CONTROL_ONLY; 2 an input it refuses (nothing written).
Read-only: the project, its configuration, history and cache are not written;
the user applies the diff.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

HEADING = "# Config proposal:"


def run(argv: Sequence[str]) -> int:
    from slop_detector.service.proposal_k2 import SCHEMA, propose
    from slop_detector.service.prove import ProveInputError
    from slop_detector.service.scan import ScanFailedError

    parser = argparse.ArgumentParser(prog="slop-detector config propose")
    parser.add_argument("target", nargs="?", default=".", help="project directory (default: .)")
    parser.add_argument("--before", required=True, help="snapshot the decisions were made on")
    parser.add_argument(
        "--decisions",
        required=True,
        help="verify record whose REJECT decisions carry classification and decided_by",
    )
    parser.add_argument(
        "--config", default=None, help="current config file (default: the one the scan finds)"
    )
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("-o", "--output", help="write to this file instead of stdout")
    args = parser.parse_args(list(argv))
    target = Path(args.target)
    if not target.is_dir():
        print(f"[!] {target} is not a project directory", file=sys.stderr)
        return 2
    try:
        if args.output:
            _check_output(Path(args.output), SCHEMA)
        receipt = propose(
            target,
            Path(args.before),
            Path(args.decisions),
            Path(args.config) if args.config else None,
        )
    except (ProveInputError, ScanFailedError) as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 2
    text = (
        _markdown(receipt)
        if args.format == "md"
        else json.dumps(receipt, indent=1, ensure_ascii=False) + "\n"
    )
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    held = [p for p in receipt["proposals"] if p["verdict"]["acceptance"] != "REVIEWABLE"]
    return 1 if held else 0


def _check_output(path: Path, schema: str) -> None:
    """Refuse to overwrite an existing file that is not a previous proposal receipt."""
    from slop_detector.service.proposal_evidence import ProposalInputError

    if not path.exists():
        return
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ProposalInputError(f"{path} exists and is not a proposal receipt: {exc}") from exc
    if text.startswith(HEADING):
        return
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not (isinstance(data, dict) and data.get("schema") == schema):
        raise ProposalInputError(f"{path} exists and is not a proposal receipt; not overwritten")


def _markdown(receipt: Dict[str, Any]) -> str:
    lines: List[str] = [
        f"{HEADING} {receipt['status']}",
        "",
        f"reasons: {', '.join(receipt['reasons']) or 'none'}",
    ]
    if receipt["abstain"]:
        lines += [
            "not proposed: "
            + ", ".join(f"{name} ({why})" for name, why in receipt["abstain"].items())
        ]
    inputs = receipt["inputs"]
    lines += [
        f"snapshot: {inputs['before_snapshot_sha256']}",
        f"decisions: {inputs['decisions_sha256']}",
        f"current config: {inputs['current_config'] or '(defaults)'}"
        f" (effective sha256 {inputs['current_config_sha256']})",
    ]
    for proposal in receipt["proposals"]:
        lines += [""] + _proposal(proposal)
    lines += ["", "limits:"] + [f"- {limit}" for limit in receipt["limits"]]
    return "\n".join(lines) + "\n"


def _proposal(proposal: Dict[str, Any]) -> List[str]:
    verdict, name = proposal["verdict"], proposal["name"]
    scope: Optional[Dict[str, Any]] = verdict["scope"].get(name)
    gates = ", ".join(f"{gate} {state}" for gate, state in verdict["gates"].items())
    lines = [
        f"## {name}: {verdict['acceptance']}",
        "",
        f"basis: {proposal['basis']} ({len(proposal['ids'])} reviewed findings;"
        " decided_by is self-reported, not authenticated)",
        f"gates: {gates}",
        f"reasons: {', '.join(verdict['reasons']) or 'none'}",
    ]
    if scope is not None:
        lines += [
            f"findings under {name}: {len(scope['findings'])} "
            f"(removed {len(scope['removed'])}, kept {len(scope['kept'])}); "
            f"rules: {', '.join(scope['rules']) or 'none'}",
            f"undecided import records lost: {len(scope['undecided_lost'])}",
        ]
    disclosed = verdict["disclosed"]
    lines += [
        f"new findings: {len(disclosed['new'])}; changed findings: {len(disclosed['changed'])}",
        "",
        "diff (apply it yourself):",
        "```diff",
        proposal["yaml_diff"].rstrip("\n"),
        "```",
    ]
    return lines
