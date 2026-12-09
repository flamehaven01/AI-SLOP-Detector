# Usage Guide

**Last reviewed:** 2026-12-09 (for 3.23.0)

This page is the short entry point. The canonical command reference is
[CLI_USAGE.md](CLI_USAGE.md); it supersedes older examples that mentioned
removed options such as `--pattern`, `--ignore`, `--no-ml`, or `--debug`.

## Start Here

```bash
# Current file or directory baseline
slop-detector scan . --format json

# Changed-code review
slop-detector review . --format json

# Prioritize repository hotspots
slop-detector pulse . --format json

# Plan a bounded cleanup family
slop-detector sweep dead-code . --format json
```

The compatible `slop-detector path/to/file.py` and
`slop-detector --project .` forms remain available, but new automation should
use `scan`, `review`, `pulse`, and `sweep`.

To fix findings, take the AI work order, a snapshot before the change and
`prove` after it (since 3.19); a finding that disappears is not proof of a fix:

```bash
slop-detector scan . --format ai-md -o work-order.md
slop-detector snapshot . -o before.json
slop-detector prove . --before before.json --format md   # REVIEWABLE or HOLD, with reasons
```

See [Agent workflow](AGENT_WORKFLOW.md) and [AI work order](AI_WORK_ORDER.md).

When a person has reviewed `phantom_import` findings as false positives,
`slop-detector config propose . --before before.json --decisions verify.json`
(3.23) proposes the allowlist entry and shows what it would remove; it writes
nothing. See [Proposing a configuration change](AI_WORK_ORDER.md#proposing-a-configuration-change).

## Read Results Safely

A weighted `clean` status is not a claim that the project has no findings or
that every file was analyzed. For a project JSON report, inspect:

- `finding_summary` for aggregate findings and severities
- `scan_coverage` for analyzed, excluded, and unsupported files
- `ml_scoring` for the optional ML capability state

Use `--include-tests` only when test-file findings are relevant. It includes
the built-in test-file exclusions only; configured ignores and build-artifact
exclusions continue to apply.

## Choose the Right Guide

- [CLI usage](CLI_USAGE.md): commands, output formats, init, history, and CI
- [Configuration](CONFIGURATION.md): `.slopconfig.yaml` and profiles
- [Agent workflow](AGENT_WORKFLOW.md): JSON-first review and cleanup loop
- [Claude Code skill](CLAUDE_CODE_SKILL.md): installation and agent boundaries
- [API](API.md): optional local FastAPI surface
- [Validation](VALIDATION.md): what the score does and does not establish

## Installation

```bash
pip install ai-slop-detector
slop-detector --version
```

JS/TS, Go and Rust files are analyzed by this install. The `[js]` and `[rust]`
extras add tree-sitter parsing on Python 3.10+ (see the
[language table](../README.md#languages)). For a Node-first transport wrapper,
see the npm section of [CLI_USAGE.md](CLI_USAGE.md).

## Help

```bash
slop-detector --help
slop-detector scan --help
slop-detector review --help
```

Return to the [main README](../README.md) for the product overview.
