# CLI Usage

**Current contract:** v3.23.0. Run `slop-detector --help` in the installed environment for the authoritative option list.

## Canonical Commands

```bash
# Baseline analysis. `scan` is the preferred spelling.
slop-detector scan <target>

# Changed-code attribution. `review` maps to the audit operation.
slop-detector review <target> --base HEAD

# Repository hotspots. `pulse` maps to the health operation.
slop-detector pulse <target>

# Bounded cleanup families.
slop-detector sweep dead-code <target>
slop-detector sweep dupes <target>
slop-detector sweep unused-deps <target>
slop-detector sweep stale-suppressions <target>
slop-detector sweep boundary-violations <target>

# Check a fix.
slop-detector snapshot <target> -o before.json
slop-detector prove <target> --before before.json
```

Compatible forms remain available: `slop-detector <path>`, `slop-detector --project <directory>`, `audit`, `health`, and direct cleanup family commands. New automation should prefer the canonical forms above.

A directory is scanned as a project. A single `.py` file is scanned as Python; a
single `.js`, `.jsx`, `.ts`, `.tsx`, `.go` or `.rs` file is scanned in its own language
(as a project of that one file).

`--read-only` (also accepted as `--inspector-read-only`) changes nothing in the
project or in the detector's state (history, impact, telemetry, analysis cache)
and refuses write-capable options such as `--output`, `--fix`, `--init`,
`--ci-mode` and `--ci-report`.

## Structured Output

```bash
slop-detector scan . --format json --output scan.json
slop-detector review . --base origin/main --json --output review.json
slop-detector pulse . --format=json
```

`--json` and `--format json` are equivalent, and they are the only way to get the full JSON result: for normal scans the output file's extension selects the human renderer (`.md` for Markdown, `.html` for HTML, `.pdf` for the HTML report printed to A4 by an installed Chrome, Edge or Chromium), and any other name, `.json` included, receives the plain-text report. Operational commands support plain text and JSON; use JSON for agents and CI.

Read project results with their scope:

- `finding_summary`: aggregate finding and severity totals.
- `scan_coverage`: analyzed, excluded, unsupported, and failed source files; `complete` is false when any file could not be analyzed (a hard gate then fails with "analysis incomplete"); `analysis_modes.javascript` says whether JS/TS was analyzed with tree-sitter or the regex fallback.
- `scan_coverage.measurement_state`: `COMPLETE`, `PARTIAL` (some files or checks could not be measured; the score covers the rest) or `NO_MEASUREMENT` (no file was analyzed; `score_valid` is false and `reason` is `all_analysis_failed`, `all_excluded` or `no_eligible_files`). Human reports then show `NOT EVALUATED` and `N/A`.
- `ml_scoring`: optional ML capability state.
- `structural_coherence`, `coherence_level`: how alike the Python files are in syntax, and whether all files or a sample were compared. One small file can set the value ([limits](GUIDE.md#structural-coherence-level)); reports for people leave it out since 3.25.
- Per file (3.14+): `source_sha256` and `content_origin` (the bytes the scan analyzed); `semantic_findings` and `semantic_coverage` (the hollow channel: candidates, functions analyzed, effect states and why functions were not decidable); `claim_findings` and `claim_coverage` (docstring promises and their verdicts). JS/TS file results carry `semantic_findings` and `semantic_coverage` too since 3.21, filled only when `advanced.js_hollow_enabled` is true (experimental, off by default). These channels are not part of the score; an empty coverage (`{}`) means the channel did not run for that file.

`--fail-threshold N` exits 1 when the headline score (weighted for a project) is above `N`, and when every file failed to analyze; a scan with nothing to measure is not evaluated and exits 0. A hard CI gate (`--ci-mode hard`) fails an incomplete scan and warns without failing when there was nothing to measure.

`clean` means the measured configured signals are below the applicable status threshold. It is not a claim that the project is complete, safe, or fully covered.

## Reports

```bash
slop-detector scan .                    # one-screen summary
slop-detector scan . --details          # the full metric tables
slop-detector scan . --quiet            # one line, for CI logs
slop-detector scan . -o report.html     # or report.md / report.pdf
slop-detector scan . --format ai -o ai-report.jsonl     # AI report, JSON Lines
slop-detector scan . --format ai-md -o ai-report.md     # AI work order (auditor)
slop-detector scan . --format ai-md --ai-mode agent -o ai-work.md
slop-detector scan . --format ai-md --ai-token-budget 32000 -o ai-report.md
slop-detector scan . --report-dir slop-report           # all of the above at once
slop-detector --project . --interactive                 # choose which of them to save, on a terminal
```

- `--ai-limit N` caps the AI report at N items (the header counts the rest);
  with `ai-md` it gives N full blocks and one backlog line for each other
  item. `--ai-limit` and `--ai-token-budget` together are refused.
- `--report-dir DIR` writes `report.md`, `report.html`, `report.pdf`,
  `ai-report.jsonl`, `ai-report.md` and `scan.json`, lists any file it could
  not write and exits 2 when incomplete. `--read-only` refuses file output.
- `--interactive` asks after the summary which report files to save under
  `slop-report/` (`[1] HTML  [2] Markdown  [3] AI work order  [4] JSON`, Enter
  to finish). It asks only when the option is given and stdin and stdout are
  both terminals; a scan without the option never waits for input. Details:
  [REPORTS.md](REPORTS.md).
- An AI report that fails its schema or ruleset check writes nothing and
  exits 2.

What each surface shows: [REPORTS.md](REPORTS.md). The work order:
[AI_WORK_ORDER.md](AI_WORK_ORDER.md).

## Configuration And Init

```bash
# Create the baseline config in the current directory, or in a given one.
slop-detector --init
slop-detector path/to/repo --init

# Preview adaptive suggestions without writing.
slop-detector --init --adaptive-init --init-preview

# Explicitly merge adaptive suggestions.
slop-detector --init --adaptive-init --apply-init-suggestions

# Use a chosen config.
slop-detector scan . --config .slopconfig.yaml

# An allowlist entry backed by reviewed false-positive decisions (writes nothing).
slop-detector config propose . --before before.json --decisions verify.json --format md
```

`config propose` exits 0 when every proposal is `REVIEWABLE` or nothing is
proposed, 1 when one is `HOLD` or `CONTROL_ONLY`, 2 when it refuses an input.
The decision format and the gates: [AI_WORK_ORDER.md](AI_WORK_ORDER.md#proposing-a-configuration-change).

`--include-tests` removes only the built-in test-file exclusions. It does not override user-configured ignores or artifact exclusions.

See [CONFIGURATION.md](CONFIGURATION.md) and [CONFIG_EXAMPLES.md](CONFIG_EXAMPLES.md).

## Fixes And Suppressions

```bash
# Deprecated: line edits that nothing verifies (dry run shows them).
slop-detector scan module.py --fix --dry-run

# A checked fix: snapshot before, prove after.
slop-detector snapshot . -o before.json
slop-detector prove . --before before.json

# Disable one pattern for this invocation.
slop-detector scan module.py --disable todo_comment
```

Check a fix before and after (read-only; details in [AI_WORK_ORDER.md](AI_WORK_ORDER.md#proving-a-fix)):

```bash
slop-detector snapshot . -o before.json
slop-detector prove . --before before.json --format md   # exit 0 REVIEWABLE, 1 HOLD, 2 input refused

# What a rule's finding asks you to check, and what a fix may not do.
slop-detector explain ignored_parameter
```

`snapshot` and `prove` take `--config` (since 3.20); `SLOP_CONFIG` wins over it,
and it wins over the project's `.slopconfig.yaml`. Use the same config for both.

A finding that disappears because of a suppression, a disabled rule, an excluded or unparsable file or a deleted function is held, not counted as fixed.

`--fix` is deprecated (3.19): its line edits are never verified, and since 3.20 only the `js_push` and `csharp_length` patchers remain. `--gate` (use `--ci-mode`) and `--emit-calibration-yaml` are deprecated too (3.20); they still run and print a notice to stderr. `--governance` and `verify-governance` were removed in 3.25.0 ([GOVERNANCE.md](GOVERNANCE.md)). Cleanup confidence and a dry-run result are review evidence, not autonomous authorization to modify code. Use inline suppressions or `.slopconfig.yaml` only with an explanation that can be reviewed later.

## History And Calibration

```bash
# Avoid writing local history for this run.
slop-detector scan . --no-history

# Advisory weight report from local history (never writes weights).
slop-detector . --self-calibrate

# The same report as one JSON object ("applied": false); writes nothing.
slop-detector . --self-calibrate --json
```

History is local, and scans never run calibration. Every analyzed language is recorded; LDR, inflation and DDC are stored only when measured. The report (Calibration v2) uses only rows of the scanned project root that were measured the same way (detector, engine, configuration and parser); rows written before v3.10 are not evidence. It reads history without writing it, shows each rule's evidence (warnings resolved, unchanged warnings, plain suppressions, `fp:` declarations), and an `ok` status means the best candidate passed the gap test on this history's own labels, not that detection accuracy was validated (`externally_validated: not_tested`). `--apply-calibration` is disabled: it writes nothing and exits 2. The first 3.16.2 run on an older history database keeps a copy (`history.pre-v7.db`) before upgrading it; see [HISTORY_TRACKING.md](HISTORY_TRACKING.md) and [SELF_CALIBRATION.md](SELF_CALIBRATION.md).

## CI

```bash
slop-detector scan . --ci-mode soft --ci-report --output slop-report.md
slop-detector scan . --ci-mode hard
```

`--ci-mode` keeps the normal scan report (text, `--json`, or `--output`) and adds the gate's exit code. `--ci-report` replaces the scan report with the gate report, written to `--output` when given and otherwise printed to stdout; it does not publish a pull-request comment. A gate verdict is not a compliance certification. See [CI_CD.md](CI_CD.md).

## Node And Local Observability

```bash
npm install --save-dev ai-slop-detector     # or run it with npx, no install
npx ai-slop-detector review . --format json

slop-detector impact enable
slop-detector telemetry inspect --example
```

The npm wrapper (`ai-slop-detector` on npm) has the same version as the PyPI release. It delegates to an installed Python CLI, or, when none is installed, runs that PyPI release through uvx or pipx. It does not implement a second analyzer. `slop-detector mcp` (or `slop-mcp`) is an MCP stdio server on the official MCP SDK; it needs the `[mcp]` extra on Python 3.10+ (`pip install 'ai-slop-detector[mcp]'`) and exits with an error without it. Every path a tool reads or writes stays inside `--root` (default: the working directory); the tools give the AI report, the work order and the snapshot / prove loop. Since 3.22 every scanning tool reads one config per request, in the CLI's order: `SLOP_CONFIG`, then `config_path`, then the project's `.slopconfig.yaml`. Impact tracking is opt-in and local; telemetry is off by default. Inspect telemetry payloads before enabling it.

For agent-specific guidance, see [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) and [CLAUDE_CODE_SKILL.md](CLAUDE_CODE_SKILL.md).
