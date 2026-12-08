"""Command-line interface for SLOP detector."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

from slop_detector.calibration_injection import (
    build_calibration_injection,
    write_calibration_injection,
)
from slop_detector.core import SlopDetector  # re-exported for CLI patch surface/tests
from slop_detector.service.policy import resolve_config_path, threshold_breach
from slop_detector.service.scan import ScanFailedError, ScanRequest, ScanService, WritePolicy

_OPERATIONS_COMMANDS = {
    "audit",
    "health",
    "dead-code",
    "dupes",
    "unused-deps",
    "stale-suppressions",
    "boundary-violations",
    "watch",
    "fix",
    "explain",
}
_CLEANUP_FAMILIES = {
    "dead-code",
    "dupes",
    "unused-deps",
    "stale-suppressions",
    "boundary-violations",
}
_CANONICAL_COMMAND_ALIASES = {
    "review": "audit",
    "pulse": "health",
}


def setup_logging(verbose: bool = False) -> None:
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="[%(levelname)s] %(message)s", stream=sys.stderr)


def _build_arg_parser():
    from slop_detector.cli_parsers import _build_arg_parser as _impl

    return _impl()


def _normalize_format_args(args) -> None:
    from slop_detector.cli_parsers import _normalize_format_args as _impl

    _impl(args)


def _apply_runtime_overrides(args, detector) -> None:
    from slop_detector.cli_analysis import _apply_runtime_overrides as _impl

    _impl(args, detector)


def _scan_request(args) -> ScanRequest:
    """The service request for a scan; config discovery already ran (args.config)."""
    return ScanRequest(
        target=Path(args.path),
        mode="project" if args.project else "auto",
        config_path=Path(args.config) if args.config else None,
        discover_config=False,
        include_tests=bool(getattr(args, "include_tests", False)),
        patterns_only=bool(getattr(args, "patterns_only", False)),
        disabled_patterns=tuple(getattr(args, "disable", None) or ()),
        topology_ceiling=getattr(args, "topology_ceiling", None),
        topology_mode=getattr(args, "topology_mode", None),
        writes=(
            WritePolicy.READ_ONLY if getattr(args, "read_only", False) else WritePolicy.CACHE_ONLY
        ),
    )


def _progress(args):
    """The one-line terminal progress for a scan printed to the screen, or None."""
    if (
        args.json
        or getattr(args, "ai", False)
        or getattr(args, "quiet", False)
        or args.output
        or getattr(args, "ci_report", False)
    ):
        return None
    from slop_detector.renderer_terminal import Progress

    return Progress()


def _report_scan_failure(exc: ScanFailedError) -> int:
    """The CLI's messages and exit codes for a scan that produced no result."""
    if exc.stage == "setup" and exc.kind == "invalid_request":
        print(f"[!] Invalid runtime override: {exc.detail}", file=sys.stderr)
        return 2
    if exc.stage == "setup":
        print(f"[!] Failed to initialize detector: {exc.detail}", file=sys.stderr)
        return 1
    print(f"[!] Analysis failed: {exc.detail}", file=sys.stderr)
    return 1


def _record_optional_impact(command_name: str, result) -> None:
    from slop_detector.cli_observability import _record_optional_impact as _impl

    _impl(command_name, result)


def _capture_optional_telemetry(command_name: str, result) -> None:
    from slop_detector.cli_observability import _capture_optional_telemetry as _impl

    _impl(command_name, result)


def _handle_output(args, result) -> None:
    from slop_detector.cli_output import _handle_output as _impl

    _impl(args, result)


def generate_html_report(*args, **kwargs):
    from slop_detector.cli_renderer import generate_html_report as _impl

    return _impl(*args, **kwargs)


def generate_markdown_report(*args, **kwargs):
    from slop_detector.cli_renderer import generate_markdown_report as _impl

    return _impl(*args, **kwargs)


def generate_text_report(*args, **kwargs):
    from slop_detector.cli_renderer import generate_text_report as _impl

    return _impl(*args, **kwargs)


def get_mitigation(*args, **kwargs):
    from slop_detector.cli_renderer import get_mitigation as _impl

    return _impl(*args, **kwargs)


def list_patterns(*args, **kwargs):
    from slop_detector.cli_renderer import list_patterns as _impl

    return _impl(*args, **kwargs)


def print_rich_report(*args, **kwargs):
    from slop_detector.cli_renderer import print_rich_report as _impl

    return _impl(*args, **kwargs)


def _export_history(*args, **kwargs):
    from slop_detector.cli_commands import _export_history as _impl

    return _impl(*args, **kwargs)


def _get_git_context(*args, **kwargs):
    from slop_detector.cli_commands import _get_git_context as _impl

    return _impl(*args, **kwargs)


def _record_history(*args, **kwargs):
    from slop_detector.cli_commands import _record_history as _impl

    return _impl(*args, **kwargs)


def _run_init(*args, **kwargs):
    from slop_detector.cli_commands import _run_init as _impl

    return _impl(*args, **kwargs)


def _run_self_calibration(*args, **kwargs):
    from slop_detector.cli_commands import _run_self_calibration as _impl

    return _impl(*args, **kwargs)


def _run_verify_governance(*args, **kwargs):
    from slop_detector.cli_commands import _run_verify_governance as _impl

    return _impl(*args, **kwargs)


def _show_file_history(*args, **kwargs):
    from slop_detector.cli_commands import _show_file_history as _impl

    return _impl(*args, **kwargs)


def _show_trends(*args, **kwargs):
    from slop_detector.cli_commands import _show_trends as _impl

    return _impl(*args, **kwargs)


def _run_impact_command(argv: list[str]) -> int:
    """Execute local impact summary and control commands."""
    from slop_detector.cli_handlers import run_impact_command as _impl

    return _impl(argv)


def _run_telemetry_command(argv: list[str]) -> int:
    """Execute telemetry control commands."""
    from slop_detector.cli_handlers import run_telemetry_command as _impl

    return _impl(argv)


def _run_operations_command(command: str, argv: list[str]) -> int:
    """Execute an operational command family (audit / health / cleanup / explain / watch)."""
    from slop_detector.cli_handlers import run_operations_command as _impl

    return _impl(
        command,
        argv,
        setup_logging_fn=setup_logging,
        detector_cls=SlopDetector,
    )


def _run_sweep_command(argv: list[str]) -> int:
    """Execute canonical cleanup sweep surface."""
    from slop_detector.cli_handlers import run_sweep_command as _impl

    return _impl(
        argv,
        cleanup_families=_CLEANUP_FAMILIES,
        setup_logging_fn=setup_logging,
        detector_cls=SlopDetector,
    )


def _evaluate_ci_gate(args, result):
    """Run CI gate evaluation; return exit code or None to continue."""
    from slop_detector.cli_handlers import evaluate_ci_gate as _impl

    return _impl(args, result)


def _run_optional_features(args, result) -> None:
    """Run optional post-output features (gate, fix, js, cross-file, governance)."""
    from slop_detector.cli_handlers import run_optional_features as _impl

    _impl(args, result)


def _emit_calibration_yaml(args, result) -> None:
    """Build and write calibration injection YAML."""
    from slop_detector.cli_commands import deprecated_option

    deprecated_option("--emit-calibration-yaml")
    payload = build_calibration_injection(
        result,
        path=args.path,
        config_path=args.config,
        profile=args.calibration_profile,
    )
    written = write_calibration_injection(args.calibration_output, payload)
    print(f"[+] calibration injection YAML saved to {written}")


def write_capable_options(args) -> dict:
    """The options that write a file, change state or run something other than
    the scan report, with whether each is set. --read-only refuses them, and so
    does --interactive (report_chooser): one table for both."""
    return {
        "--output": bool(getattr(args, "output", None)),
        "--report-dir": bool(getattr(args, "report_dir", None)),
        "--fix": bool(getattr(args, "fix", False)),
        "--dry-run": bool(getattr(args, "dry_run", False)),
        "--governance": bool(getattr(args, "governance", False)),
        "--emit-calibration-yaml": bool(getattr(args, "emit_calibration_yaml", False)),
        "--show-history": bool(getattr(args, "show_history", False)),
        "--history-trends": bool(getattr(args, "history_trends", False)),
        "--export-history": bool(getattr(args, "export_history", None)),
        "--self-calibrate": bool(getattr(args, "self_calibrate", False)),
        "--apply-calibration": bool(getattr(args, "apply_calibration", None)),
        "--init": bool(getattr(args, "init", False)),
        "--force-init": bool(getattr(args, "force_init", False)),
        "--adaptive-init": bool(getattr(args, "adaptive_init", False)),
        "--apply-init-suggestions": bool(getattr(args, "apply_init_suggestions", False)),
        "--ci-mode": bool(getattr(args, "ci_mode", None)),
        "--ci-report": bool(getattr(args, "ci_report", False)),
    }


def _activate_read_only(args) -> Optional[str]:
    """Apply the read-only contract or return a conflict message.

    Read-only means the run leaves no change in the analyzed project and creates
    or modifies none of the detector's own state (history, impact, telemetry,
    analysis cache). Write-capable options are refused.
    """
    if not getattr(args, "read_only", False):
        return None

    incompatible = write_capable_options(args)
    conflicts = sorted(name for name, enabled in incompatible.items() if enabled)
    if conflicts:
        return "--read-only is incompatible with: " + ", ".join(conflicts)

    args.no_history = True
    return None


def _escape_unencodable_output() -> None:
    """A character the terminal's encoding cannot hold (Korean text in a
    user's comment on a cp1252 console, an em dash on cp949) is printed
    escaped, never an error that ends the run; report files are UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point. When a step needs the history database and its
    pre-upgrade copy failed, that step's command ends with one line on stderr
    and exit 1, not a traceback; a scan's own recording and the history
    commands handle the failure before it reaches here."""
    from slop_detector.history import HISTORY_NOT_OPENED, HistoryBackupError

    try:
        return _main(argv)
    except HistoryBackupError as exc:
        logging.debug("history not opened: %s", exc)
        print(HISTORY_NOT_OPENED, file=sys.stderr)
        return 1


def _main(argv: Optional[Sequence[str]] = None) -> int:
    _escape_unencodable_output()
    argv_list = list(sys.argv[1:] if argv is None else argv)

    if argv_list and argv_list[0] in _OPERATIONS_COMMANDS:
        return _run_operations_command(argv_list[0], argv_list[1:])
    if argv_list and argv_list[0] in _CANONICAL_COMMAND_ALIASES:
        return _run_operations_command(_CANONICAL_COMMAND_ALIASES[argv_list[0]], argv_list[1:])
    if argv_list and argv_list[0] == "sweep":
        return _run_sweep_command(argv_list[1:])
    if argv_list and argv_list[0] == "impact":
        return _run_impact_command(argv_list[1:])
    if argv_list and argv_list[0] in ("snapshot", "prove"):
        from slop_detector.cli_prove import run as run_prove_command

        return run_prove_command(argv_list[0], argv_list[1:])
    if argv_list[:2] == ["config", "propose"]:  # a directory named config still scans
        from slop_detector.cli_config import run as run_config_propose

        return run_config_propose(argv_list[2:])
    if argv_list and argv_list[0] == "telemetry":
        return _run_telemetry_command(argv_list[1:])
    if argv_list and argv_list[0] == "mcp":
        from slop_detector.mcp.server import run_stdio_server

        return run_stdio_server(argv_list[1:])
    if argv_list and argv_list[0] == "verify-governance":
        verify_parser = argparse.ArgumentParser(
            prog="slop-detector verify-governance",
            description="Verify CR-EP governance artifacts",
        )
        verify_parser.add_argument(
            "target",
            nargs="?",
            default=".",
            help="Project root or .cr-ep/governance_record.json path",
        )
        verify_args = verify_parser.parse_args(argv_list[1:])
        return _run_verify_governance(verify_args.target)
    if argv_list and argv_list[0] == "scan":
        argv_list = argv_list[1:]

    args = _build_arg_parser().parse_args(argv_list)
    _normalize_format_args(args)
    setup_logging(args.verbose)

    read_only_conflict = _activate_read_only(args)
    if read_only_conflict:
        print(f"[!] {read_only_conflict}", file=sys.stderr)
        return 2
    from slop_detector.report_chooser import conflicts as interactive_conflicts

    interactive_conflict = interactive_conflicts(args)
    if interactive_conflict:
        names = ", ".join(interactive_conflict)
        print(f"[!] --interactive is incompatible with: {names}", file=sys.stderr)
        return 2

    # Each returns 1 when history could not be opened (cli_history._open_history).
    if getattr(args, "history_trends", False):
        return _show_trends()
    if getattr(args, "export_history", None):
        return _export_history(args.export_history)
    if getattr(args, "show_history", False):
        return _show_file_history(args.path)
    if getattr(args, "init", False):
        return _run_init(args)
    if getattr(args, "self_calibrate", False):
        return _run_self_calibration(args)

    if Path(args.path).is_dir() and not args.project:
        args.project = True
        logging.debug("Directory detected, enabling --project mode")

    # Auto-detect .slopconfig.yaml when --config is not specified.
    # In project mode the config lives in the project root; in single-file
    # mode it lives next to the file.  Either way, prefer it over defaults.
    if args.config is None:
        args.config = resolve_config_path(Path(args.path), bool(args.project), None)
        if args.config is not None:
            logging.info(f"Auto-detected config: {args.config}")

    if args.list_patterns:
        list_patterns()
        return 0

    # The CLI keeps its own gate, threshold and history steps (their order and
    # output); the scan itself runs through the same service as the GUI.
    started = time.perf_counter()
    try:
        outcome = ScanService().run(_scan_request(args), on_event=_progress(args))
    except ScanFailedError as exc:
        return _report_scan_failure(exc)
    result = outcome.result
    args.elapsed = time.perf_counter() - started

    # --ci-mode (and --ci-claims-strict) add an exit policy to the normal scan;
    # only --ci-report replaces the normal report with the gate report.
    ci_exit = _evaluate_ci_gate(args, result)
    if getattr(args, "ci_report", False):
        return ci_exit or 0

    _handle_output(args, result)

    if getattr(args, "emit_calibration_yaml", False):
        _emit_calibration_yaml(args, result)

    breach = threshold_breach(result, args.fail_threshold)
    if breach is not None:
        print(f"\n[!] FAIL: {breach}", file=sys.stderr)
        return 1

    _run_optional_features(args, result)

    if not getattr(args, "read_only", False):
        _record_optional_impact("scan", result)
        _capture_optional_telemetry("scan", result)

    if not getattr(args, "no_history", False):
        _record_history(result, outcome.config, args.path, bool(args.project))

    return ci_exit or 0


if __name__ == "__main__":
    sys.exit(main())
