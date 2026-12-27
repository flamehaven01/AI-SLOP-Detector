# Architecture

**Current contract:** v3.24.2 (score contract `3.24`). This page describes the implementation of the released version, not a product roadmap or a performance benchmark.

## Purpose And Boundary

AI-SLOP Detector is a deterministic static-analysis tool for structural-risk signals in source code. It reports metrics, pattern findings, scan coverage, and optional operational guidance.

It does not prove semantic correctness, security, authorship, or that a score is an externally validated governance control. See [VALIDATION.md](VALIDATION.md) for the evidence boundary.

## Runtime Shape

```text
CLI / npm wrapper / MCP / optional local API
                    |
                    v
  ScanService (config, run options, gate, events)
                    |
                    v
             SlopDetector facade
                    |
     +--------------+---------------+
     |              |               |
     v              v               v
core_scoring   core_topology   core_project
     |              |               |
     +--------------+---------------+
                    |
                    v
 metrics + patterns + language analyzers
                    |
                    v
 FileAnalysis / ProjectAnalysis contracts
                    |
     +--------------+---------------+
     |              |               |
     v              v               v
 renderers      operations      snapshot / prove
```

`core.py` is a compatibility facade. It coordinates analysis and retains the existing private seams used by integrations and tests. Focused modules own the pure scoring, structural-topology, and project-aggregation logic.

- `core_scoring.py`: four-dimensional score and penalty attribution. The status is the band of the score, from `diagnostic_bands.py`.
- `core_topology.py`: DCF, Jensen-Shannon distance, and exact or deterministic approximate coherence calculations.
- `core_project.py`: discovery policy, coverage envelope, and project result aggregation.
- `service/`: `ScanService` runs one scan the same way for every surface (config resolution, per-run options, gate and threshold decisions, progress events, cancellation, typed failures); `ExportService` renders the CLI's report formats; `prove.py` takes the `snapshot` and judges the `prove` receipt (below). It adds no analysis. Its default writes nothing (`WritePolicy.READ_ONLY`: no analysis cache, no history); the CLI asks it to keep the analysis cache and records history itself.
- `service/proposal_evidence.py`, `proposal_k2.py`, `proposal_compare.py` (3.23): `config propose` reads the review decisions bound to a snapshot, names the top-level modules that reviewed false positives support, and compares two read-only scans of the same bytes (current configuration and one candidate) before a proposal is `REVIEWABLE`; nothing is written.
- `analysis_cache.py`: a SQLite cache of Python file results and, since 3.22, of JS/TS file results (`languages/js_cache.py`). A stored result is reused only for the same bytes and the same configuration, options and engine version; read-only scans (`--read-only`, `snapshot`, `prove`) have none. An MCP server keeps one in memory while it runs (3.24).
- `import_providers.py`: which distribution provides an import name, from the strongest evidence available (installed files of a virtual environment inside the project, read as files and never executed; distribution metadata; the shipped mapping). Absent evidence is not proof of absence. See [IMPORT_PROVIDER_RESOLUTION.md](IMPORT_PROVIDER_RESOLUTION.md).

## Review Channels And Reports

Two channels run beside the pattern and metric channel on each Python file. Neither changes the score or the status band; a failure inside either marks that channel `UNMEASURED` for the file, and the file is still analyzed.

- `semantic.py` (hollow channel): a closed call graph of one module. A function's effect state is `EFFECT_OBSERVED`, `EFFECT_UNKNOWN` or `NO_EFFECT_IN_CLOSED_GRAPH`; only the last can produce a review candidate (`success_without_effect`, `input_never_used`, `failure_reported_as_success`, ...). Calls the graph does not follow are counted with their reason in `semantic_coverage`.
- JS/TS (3.21, experimental, off unless `advanced.js_hollow_enabled` is true):
  `languages/js_semantic.py` runs the rules `js_rule_failure.py`,
  `js_rule_async.py`, `js_rule_input.py` and `js_rule_effect.py` over the facts
  of one module (`js_facts.py`: scopes, bindings, calls) and fills the same
  `semantic_findings` / `semantic_coverage` fields on JS/TS file results. It
  needs the tree-sitter parser (`[js]`); without it the channel is
  `UNMEASURED` (`no_parser`).
- `claims.py` and `claim_judge.py` (docstring promises): the first sentence's own action is extracted, then judged against the body as supported, delegated, undecided or contradicted; `claim_findings.py` turns a contradiction into a `claim_without_mechanism` candidate or merges it into an existing finding.

Every report reads one `ReportView` (`report_view.py`) built once from the result; renderers format it and compute nothing of their own:

- `renderer_terminal.py`, `renderer_markdown.py`, `renderer_html.py` (and `report_pdf.py`, which prints the HTML with an installed Chromium) for people.
- `ai_report.py`: the AI report `ai-slop-report/1`, pydantic-validated records with ids from `finding_identity.py` (symbol, subject, line fingerprint, structural locator) and the scan-time SHA-256 of each file.
- `ai_report_md.py`: the same records as the AI work order, its rule texts from `config/work_order_rules.json` (loaded and digested by `work_order_rules.py`). See [AI_WORK_ORDER.md](AI_WORK_ORDER.md).
- `report_bundle.py`: `--report-dir`.

What each surface shows: [REPORTS.md](REPORTS.md).

## Remediation Loop (snapshot and prove)

`snapshot` records the state a later check compares with: every AI-report item, the SHA-256 and measurement state of each analyzed file, excluded files, the measurement fingerprint (detector version, engine, effective configuration), the environment, test-file digests and suppressions, and since 3.23.1, for each JS/TS file with findings, the qualified names of the functions holding them (`languages/js_symbols.py`), and since 3.25.0 the score of each Python file with the values and weights it came from, sealed by a `self_digest`. `prove` first computes those scores again with its own copy of the formula (`service/score_check.py`) and refuses a snapshot that does not add up. For each file with findings the snapshot also gives what the functions around them are defined as, which finding is in which function and which functions did nothing already; `prove` needs all of it. A snapshot that gives a part of it, or whose parts disagree, is refused (exit 2), and where a file could not be read, before or after the change, a gone finding is held as `symbol_unverifiable`, never passed. After an agent's change, it scans again (read-only) and writes a receipt that is `REVIEWABLE` or `HOLD` with its reasons. A finding that disappeared is not taken as fixed: a suppression, an `fp:` declaration, a configuration change, an excluded or unparsable file, a deleted function (for JS/TS: one not found exactly once again, or a review candidate its rule no longer judges), a changed test file or a new finding holds the receipt. For a Python finding that is gone, the original file is looked up in git by its SHA-256 and analyzed again (`service/origin_check.py`): one it never had is held, and so is one whose file gives other values than the snapshot says. For JS/TS and Go the functions around the findings are compared with the original in the same way; their rules are not run on it. When the function a gone finding sat in still does nothing, or the error it was about is still dropped, the item is held too (`service/effect_check.py`; `languages/idle_code.py` for JS/TS and Go). An item held only by a changed measurement keeps an advisory `comparison`, never a verdict. Tests are not run; a person accepts the change. The tool never edits code. See [AI_WORK_ORDER.md](AI_WORK_ORDER.md) and [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md).

## Source Scope

The project scanner recognizes Python, JavaScript, TypeScript, Go and Rust. It distinguishes analyzed files from intentionally excluded supported files and known unsupported source files. The default `ignore` list excludes build products and dependency trees (`build`, `dist`, `.tox`, `node_modules`, `.next`, virtual environments, `site-packages`, `htmlcov`), and also `__init__.py`, `tests/**`, `test_*.py` / `*_test.py` and `.pyi` stubs; a project config can change the list.

Language support is not a claim of equivalent analysis depth. Python supplies the core metric and pattern path; JS/TS, Go and Rust use language analyzers and are included in the project contract. Inspect `scan_coverage` and language-specific result arrays before treating a project result as complete scope.

## Deterministic Scoring

For a Python file, the base quality gate is a weighted geometric mean of four dimensions:

```text
GQG = exp(sum(weight_i * log(max(1e-4, dimension_i))) / sum(weight_i))
base_deficit = 100 * (1 - GQG)
deficit = min(base_deficit + pattern_penalty, 100)
```

Default weights are LDR `0.40`, inflation `0.30`, dependency usage (DDC) `0.20`, and critical-pattern purity `0.10`. A geometric mean is deliberate: one near-zero dimension cannot be hidden by high values in the others. Pattern penalties are added after the base score; the penalty is capped at `50` points and the total at `100`.

The detailed formula and ranges live in [MATH_MODELS.md](MATH_MODELS.md). A status is the band of the deficit score (CLEAN <30, SUSPICIOUS <50, INFLATED_SIGNAL <70, CRITICAL_DEFICIT >=70), the same for files, projects, JS/TS, Go and Rust; no rule overrides it. The score is deterministic for the same input and configuration; that is reproducibility, not external validation.

## Project Results

`ProjectAnalysis` keeps language result arrays separate while calculating a project-level deficit. The weighted deficit uses analyzed line counts when weighted analysis is enabled. Project LDR is the line-weighted mean of the files; `ldr_low_density_files` names the files below the acceptable LDR, so a weighted mean does not hide them ([MATH_MODELS.md](MATH_MODELS.md#6-project-level-aggregation)).

Python structural coherence is derived from distributional code fingerprints (DCF) and an MST over pairwise square-root Jensen-Shannon distances. Exact calculation is used through the configured ceiling; above it, the default is a deterministic sample. Only the JSON and API results carry it, with `coherence_level` saying whether it is exact or approximate; the reports for people leave it out since 3.25, because the single most distant file sets it. See its limits in [GUIDE.md](GUIDE.md#structural-coherence-level).

## Operations And Enforcement

The normal score, cleanup planning, and enforcement are separate layers:

- `scan` gives a baseline result.
- `review` (an alias for `audit`) attributes changed-code findings against a git base.
- `pulse` (an alias for `health`) prioritizes hotspots.
- `sweep` gathers a bounded cleanup family (`dead-code`, `dupes`, `unused-deps`, `stale-suppressions`, `boundary-violations`) and attaches confidence and evidence.
- `snapshot` / `prove` check an agent's fix (Remediation Loop above); `explain <rule>` prints a rule's review question and what a fix may not do.
- `--ci-mode` turns the result into an exit code; it does not change the score.

Cleanup confidence is prioritization evidence, not permission for blind deletion. Neither a gate nor a receipt makes the mathematical score a compliance certification.

## History, Calibration, And Telemetry

Normal scans record local history unless `--no-history` is used; they never run calibration. `--self-calibrate` reads it and prints an advisory weight report; it never writes weights, and `--apply-calibration` is disabled (writes nothing, exits 2). Since v3.10 (Calibration v2) every row records its measurement provenance (detector version, measurement fingerprint, weights, canonical project root) and the report compares only runs of one project root measured the same way; rows written before v3.10 are legacy and not evidence. Since 3.16.2 (history schema v7) every analyzed language is recorded with its language and parser mode, a metric that was not measured is NULL, the report reads history read-only and shows each rule's evidence states, and the one-time upgrade of an older database first keeps a checked copy. See [SELF_CALIBRATION.md](SELF_CALIBRATION.md) and [HISTORY_TRACKING.md](HISTORY_TRACKING.md).

This adaptation is repository-scoped and is not an external validation loop. It does not export history as a validation channel. Local impact tracking is opt-in, and telemetry is off by default; inspect its payload before enabling it. See [SELF_CALIBRATION.md](SELF_CALIBRATION.md) and [HISTORY_TRACKING.md](HISTORY_TRACKING.md).

## Integration Boundaries

The optional `try_bridge_snp` adapter has not been integration-tested against `supreme_nexus_pipeline`. Its current conversion omits `not_measured`; do not assume that information survives conversion until the external `GateDecision` contract is available and tested.

The npm package is a transport layer over the Python CLI, not a second analyzer.

The MCP server (`slop-detector mcp` or `slop-mcp`) runs on the official MCP SDK, an optional extra (`[mcp]`, Python 3.10+); without it the command ends with an explicit error. Its tools (`slop_analyze_file`, `slop_analyze_project`, `slop_ai_report`, `slop_work_order`, `slop_snapshot`, `slop_prove`, `slop_schema`) call the services the CLI uses, so an agent gets the same results. Scans are read-only (nothing written, no history); while it runs the server keeps Python and JS/TS file results in memory and analyzes again only the files that changed (3.24). `mcp/tiers.py` selects parts of an answer, `mcp/contract.py` holds the failure form and output schemas, and `evidence_binding.py` binds an answer to the files it was computed from ([GUIDE.md](GUIDE.md#mcp-answers-and-failures)). Every path a tool reads or writes must be inside the server root (default: the working directory). Since 3.22 every scanning tool reads one configuration per request, in the CLI's order: `SLOP_CONFIG`, then `config_path`, then the project's `.slopconfig.yaml`.

The optional FastAPI service is a local integration surface. It binds `127.0.0.1` by default, scans read-only, and records history only when a request sets `save_history`. It has no built-in authentication or request authorization. Since 3.18.0 it answers local clients only: no cross-origin access unless origins are listed with `create_app(allowed_origins=[...])`, and only loopback host names (`127.0.0.1`, `localhost`, `[::1]`) plus the address `run_server` binds. Do not expose it directly to an untrusted network. Its webhook and project-status stubs are not supported deployment features; see [API.md](API.md).

## Related Documents

- [USAGE.md](USAGE.md): short safe starting path.
- [CLI_USAGE.md](CLI_USAGE.md): complete command reference.
- [CONFIGURATION.md](CONFIGURATION.md): config and adaptive init.
- [PATTERNS.md](PATTERNS.md): pattern catalog and fix boundaries.
- [GOVERNANCE.md](GOVERNANCE.md): what replaced the governance record.
- [VALIDATION.md](VALIDATION.md): claims this implementation does not make.
