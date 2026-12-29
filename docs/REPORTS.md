# Reports: what the detector shows, to whom, and how

Status: **released in 3.14.0**; `report.md` and `--details` list their
findings from the report view since 3.15.1. The report view, the terminal summary
(`--quiet`, `--details`, progress), the Markdown hollow section, the HTML
report and its A4 PDF, the AI report (`--format ai`, MCP `slop_ai_report`,
npm `aiReport()`), the AI work order (`--format ai-md`, see
[AI_WORK_ORDER.md](AI_WORK_ORDER.md)), the bundle (`--report-dir`) and the
hollow review list in the VS Code extension.

![HTML report of examples/demo_project](assets/html-report.png)

## 1. Two audiences, one source of truth

| Audience | Surfaces | Goal |
|---|---|---|
| A person | terminal, Markdown, HTML, PDF | see in one screen what matters, open one page for the rest, act on the top items |
| An AI agent | AI report (`ai-slop-report/1`), JSON | verify each item, fix it or reject it with evidence, prove the fix, report back - with the fewest tokens |

Every surface reads **one report view** built once from the analysis result
(`ReportView`). A renderer formats; it never computes a number, a status or a
ranking of its own. Two surfaces therefore cannot disagree. JSON stays the
full-fidelity record; the view and the AI report are derived from it.

## 2. Rules every surface follows

1. **The score and the hollow channel are separate.** The deficit score and
   its status come from the pattern and metric channel only. Semantic (hollow)
   results are shown in their own section and never change the score.
2. **Two kinds of item.**
   - `FINDING`: a pattern finding (rule, file:line, severity, evidence).
   - `REVIEW_CANDIDATE`: a semantic result (`success_without_effect`,
     `input_never_used`, ...). Shown as "review candidate", not as a defect,
     until its precision is measured on independent data.
3. **Measurement state is always shown, per channel.** `MEASURED`, `SKIPPED`
   or `UNMEASURED`. An `UNMEASURED` channel is shown as "not measured", never
   as "0 findings". A project shows how many files each state covers.
   With the JS/TS hollow checks turned on (3.21, experimental,
   `advanced: {js_hollow_enabled: true}` with `[js]`), the hollow state is also shown per
   language ("By language" in report.md / html, `hollow_by_language` in the
   AI report header). JS/TS test, mock, fixture and generated files are
   `NOT_APPLICABLE` and do not lower the total.
   Since 3.23.2 the reports also say which reader read each JS/TS, Go and Rust
   file: a line in the terminal, HTML, markdown and text reports when files were
   read without the syntax tree (how many, and why: `parser_unavailable`,
   `syntax_error`), `analysis_modes` in the AI report header and a `reader:` row
   in the work order's MEASUREMENT section, also when those files have no findings.
   Python files that did not parse are named in the AI report header (`not_parsed`)
   and in the work order (since 3.24.1): no rule looked at them.
4. **UNKNOWN is shown with its denominator.** For the semantic channel:
   functions analyzed, how many reached a definite effect state, how many are
   `EFFECT_UNKNOWN` and the main open-call reasons (`external`, `dynamic`,
   ...). "12 candidates" alone is not shown; "12 candidates in 340 functions,
   210 of them not decidable (calls into other modules)" is.
5. **The headline never contradicts the findings.** The status band is kept
   as it is (`CLEAN` means the deficit score is below 30; findings can exist
   under it), and the screen shows the findings next to it. The next-step
   text never says "no action needed" while findings are open; with a
   critical or high finding it asks for a review before the scan is accepted.
   (Observed in 3.13: a project with 11 findings, 1 high, printed "All
   metrics are healthy - no action needed".)
6. **Nothing is claimed beyond the detector's evidence.** No "safe",
   "verified", "AI-written" or "production-ready" wording. A candidate is
   evidence for a review, not a verdict.
7. **Internal names stay out of human surfaces, never out of machine ones.**
   Human text uses plain words with value, healthy direction and meaning; JSON
   and the AI report keep exact identifiers.

## 3. Terminal (default `scan`)

Before 3.14.0 the terminal printed one `[INFO] Analyzing: <path>` line per
file, then summary and metric tables, then next steps, and no hollow channel.

The important part fits one terminal screen: the verdict in a panel, then at
most 5 findings and 3 review candidates, then what to do. Output for
`examples/demo_project` (since 3.17.0):

```text
╭─ AI SLOP Detector 3.25.0 ────────────────────────────────────────────────────────────────────╮
│  13.5 / 100  CLEAN             ━━━━━───────────────────────────────────                      │
│  higher = more warning signs              30      50      70                                 │
│  weighted by lines of code                                                                   │
│  ● 0 critical   ● 2 high   ● 6 medium   ● 1 low   4 to review (not scored)                   │
│  3 files · Python 2 · JS/TS 1 · 0.9 s                                                        │
╰────────────────────────────────────────────────────────────────────── examples/demo_project ─╯

 Fix first  5 of 9
 HIGH    orders/pricing.py:1   return_constant_stub     Function 'compute_discount' returns con…
 HIGH    orders/pricing.py:15  pass_placeholder         Empty function with only pass
 MEDIUM  orders/pricing.py:1   ignored_parameter        Parameter 'order' of 'compute_discount'…
 MEDIUM  orders/pricing.py:3   todo_comment             TODO comment
 MEDIUM  orders/store.py:4     return_none_placeholder  Function only returns None
  +4 more (--details or -o report.md)

 To review (not scored)  3 of 4
   orders/pricing.py:7  claim_without_mechanism  total_parallel: promises "Sum the order values…
   orders/store.py:8    input_never_used         save_record [record]: the value reaches no res…
   orders/store.py:8    success_without_effect   save_record: reports success, and every call i…
  +1 more (--details or -o report.md)

 Next  The score is below every threshold, but 9 pattern finding(s) are open, 2 of them critical
       or high: review those before accepting this scan.

 Full tables: --details   Report file: -o report.md
 Choose reports to save: --interactive
```

- The panel: the score, its band, a meter of the score with the band limits
  (30 / 50 / 70) under it, "higher = more warning signs", what the score is
  weighted by, the findings per severity, the review candidates, and the files
  read per language. A scan that did not measure everything says so there
  (`measurement: PARTIAL` and what could not be analyzed).
- One line per item: the location, the rule and the first clause of the
  message. A message that does not fit is cut, never wrapped; the whole
  message, the fix and the evidence are in `--details` and every report file.
- Lists are capped at 5 pattern findings and 3 review candidates
  (`report_view.TERMINAL_LIMITS`), with the remaining count shown.
- `Next` shows one step: the one that says where to start, or the first, and
  counts the others (`+2 more in --details`). JSON, `--details` and the report
  files keep every step. The summary of `examples/demo_project` is at most 29
  lines at 80 to 120 columns (a test holds it there), so the panel stays on
  screen in a 30-row terminal.
- A channel that did not measure is never a count: `review candidates: not
  measured`, `docstring promises: skipped`. A project without a Python file
  has no line about these Python channels.
- Progress: on a TTY, a box that names what is running and goes away when the
  scan ends; nothing when the output is not a TTY. Per-file lines only with
  `--verbose`.
- ASCII: a console that cannot encode the box characters, or a Windows
  console without VT processing on an East Asian code page (949, 932, 936,
  950; it draws `●`, `·` and `…` two cells wide), gets the screen and the box
  in ASCII (`+-|`, `#` meter, `*` dots). The last line, `Choose reports to
  save: --interactive`, is left out when the run already has `--interactive`.

```text
╭─ AI SLOP Detector 3.25.0 ────────────────────────────────────────────────────────────────────╮
│  ✓  Find files  3 files · Python 2 · JS/TS 1                                                 │
│  ▸  Analyze     ━━━━━━━━━━━━━━━━────────  2/3  store.py                                      │
│  ·  Score                                                                                    │
╰──────────────────────────────────────────────────────────────────────────────────────────────╯
```

- Text of the scanned repository (paths, messages, docstrings) is printed as
  it is, never read as formatting.
- A console that cannot encode the box-drawing characters (cp1252, a
  redirected ASCII stream) gets the same screen drawn with `+ - | # *`.
- `--interactive` (since 3.17.0): after the summary, a line asks which report
  files to save: `[1] HTML  [2] Markdown  [3] AI work order  [4] JSON`,
  several at once (`1 3`), Enter to finish. Each choice writes the file
  `--report-dir` writes, under `slop-report/` in the current directory;
  nothing is written before a choice, and Enter, end of input and Ctrl+C
  write nothing. It asks only when the option is given and stdin and stdout
  are both terminals: a scan without the option never waits for input, and
  the option without a terminal prints a note and returns. It is refused
  (exit 2) together with an option that already decides the output
  (`--json`, `--output`, `--quiet`, `--format ai`, `--report-dir`), a CI
  option (`--ci-mode`, `--ci-report`, `--ci-claims-strict`), `--read-only`,
  or any option `--read-only` itself refuses (it writes a file, changes
  state or runs something other than the scan report: `--fix`, `--init`,
  the history options, ...).
- `--details` prints the full tables, then every finding and hollow review
  candidate with its location, rule, evidence and fix (since 3.15.1; before,
  findings were listed only for files in a deficit band, and JS/TS and Go
  findings not at all).
- `--quiet`: one summary line (for CI logs). Exit codes do not change.
- `--json` / `--format json` unchanged.

## 4. Report files

| Command | Writes |
|---|---|
| `-o report.md` / `-o report.html` | rebuilt on the report view: every finding of every language with its own fix, the files, the hollow candidates (`report.md` since 3.15.1) |
| `-o report.pdf` | new: the HTML report printed to A4 |
| `--report-dir DIR` | new, only when given: the bundle `report.md`, `report.html`, `report.pdf`, `ai-report.jsonl`, `ai-report.md`, `scan.json` |
| `--format ai` | new: the AI report (JSON Lines) on stdout |
| `--format ai-md` | new: the same records as one Markdown work order for an agent ([AI_WORK_ORDER.md](AI_WORK_ORDER.md)) |

- A plain `scan` writes no file, as today. `--read-only` keeps refusing file
  output.
- `-o report.pdf` without a PDF engine fails with a clear `ENV_BLOCKED` error
  and the HTML print alternative; it never writes a broken PDF or skips
  silently.
- `--report-dir`: files of the same name in `DIR` are replaced; the command
  lists every file it wrote and every file it could not write (for example
  the PDF without an engine) and exits non-zero when one is missing. A
  partial bundle is never reported as complete.

## 5. Human Markdown

Sections, in this order: Summary (score, status, counts, measurement state) /
Findings by severity (file:line, rule and its id, evidence, suggestion) / Hollow review
candidates (with the denominator of rule 4) / Coverage (what was and was not
measured) / Next steps (since 3.25 with the files that fail `--ci-mode hard`). Then, after a rule, the diagnostics earlier releases
printed (metrics, since 3.24 with the low-density share and its files, ML scoring, suppressions, test files, hotspots,
jargon); they read the result only. Tables stay narrow (at most 4-5 columns); long text
goes into the row below, not into a wide column.

## 6. Human HTML and PDF (one design)

Each item, in Markdown, HTML and PDF, shows its id from the AI report of
the same scan (`ai_report.item_id`), the id a work order, a verify record
and a prove receipt use. A project scan names files from the project root, a
single-file scan from that file's folder, so one finding has a different id in
each.

The PDF is the HTML printed. Same sections, same order, one stylesheet with a
print part, so the two cannot drift.

**HTML**: one self-contained file (inline CSS and SVG, no network, no
external script), a sticky section bar, severity filter chips, collapsible
evidence. Sections: Summary / Findings / Hollow review candidates / Coverage /
Next steps / Appendix (full file list, full paths).

**PDF on A4**, the layout problems to design out:

| Problem | Rule |
|---|---|
| A wide table pushed to the next page leaves the previous page half empty | No wide tables. Findings print as compact rows (2 lines per item: location + rule / evidence), not as a 7-column table. Long paths are shortened in the middle in the body; the full path is in the appendix |
| A row or card split across pages | `break-inside: avoid` on each row and card; a section heading never ends a page (`break-after: avoid`) |
| A long table loses its header on page 2 | the table header repeats on every page |
| Page 1 overflows or is half empty | Page 1 is a one-page brief with a fixed content budget: headline, counts, measurement state, the top 5 items by priority (at most 3 of them hollow candidates, marked as such), the count of the rest, next steps. The rest starts on page 2. Since 3.25, a report whose items all fit the brief has none: each item is listed once, in Findings, on page 1 |
| Every section on a new page wastes paper | only the page-1 brief forces a page break; every other section flows (a forced break before the appendix left a page holding one short table in the large sample) |

Acceptance: three sample sizes (a few files, a medium project, a large one)
rendered to PDF and checked page by page before the format is called done:
no split row, no orphan heading, page 1 complete on its own.

**PDF engine** (decided: optional headless Chromium):

| Option | For | Against |
|---|---|---|
| Headless Chromium (via an optional extra) | the PDF looks exactly like the HTML print preview | a large optional download |
| WeasyPrint | Python package, print CSS support | needs system libraries on Windows |
| ReportLab | no browser | a second layout to maintain: HTML and PDF can drift |

Decision: print CSS in the HTML from the start (a browser's "Print to PDF"
gives the same A4 layout), and `-o report.pdf` through an optional extra that
drives an installed Chromium. The scan never downloads or installs a browser.
The same HTML is not promised to be pixel-identical across Chromium versions;
A4 layout is accepted by the page-by-page check above.

Safety: the analyzed repository is untrusted input. Every string from it is
HTML-escaped, the report loads no remote resource, and PDF rendering runs
with no network access and no script from the repository.

## 7. AI report: `ai-slop-report/1`

For an agent only: JSON Lines, one record per line, stable order, every item
bound to the source it was computed from. The first record is the header:
schema, tool and engine version, target, measurement state per channel,
counts, and the rules shared by every item (`hold_if`, `forbid`, `verify`,
`prove`), stated once so items stay short. Each following record is one
finding (by severity) or hollow candidate. Output of a two-function demo,
abridged (`...` marks cut fields):

```
{"schema": "ai-slop-report/1", "record": "header", "tool": "ai-slop-detector", "version": "3.14.0", "engine": "analysis-cache-v53", "target": "demo", "files": 1, "score": 12.5, "status": "CLEAN", "measurement": {"pattern": "COMPLETE", "hollow": "MEASURED"}, "findings": 2, "candidates": 3, ..., "emitted": 5, "truncated": 0, "loop": ["VERIFY", "ACK_OR_REJECT", "FIX", "PROVE", "REPORT"], "hold_if": [...], "forbid": [...], "verify": {...}, "prove": {...}}
{"record": "item", "id": "F25121da30296", "kind": "FINDING", "rule": "return_none_placeholder", "severity": "medium", "file": "pkg/store.py", "line": 4, "source_sha256": "ae59...", "channel_state": "COMPLETE", "evidence": "Function only returns None - likely placeholder", "fix": "Implement the function or clarify intent"}
{"record": "item", "id": "Cda889280e711", "kind": "REVIEW_CANDIDATE", "rule": "failure_reported_as_success", "severity": null, "file": "pkg/store.py", "line": 21, "source_sha256": "ae59...", "channel_state": "MEASURED", "evidence": "send: a catch-all handler swallows the failure and the function goes on to report success", "fix": "NOT-APPLICABLE: decide in VERIFY first"}
```

- Per item: a stable id (from the semantic key and the locator, no line
  number; see [AI_WORK_ORDER.md](AI_WORK_ORDER.md)), kind, rule,
  severity (null for a candidate), path relative to the target, line, the
  file's SHA-256, the channel's state, one-line evidence and the fix
  direction. The models in `ai_report.py` are the schema (`schema()` gives
  it as JSON Schema).
- The header's `prove` rule names the check after a fix: `snapshot` before
  it and `prove` after it (since 3.19); `prove` re-scans read-only and runs
  nothing from the analyzed repository. The project's tests are run outside
  the tool, under an approved test profile.
- The agent loop it is written for: VERIFY (source sha and locator still
  match) -> ACK or REJECT with evidence (a rejection is the false-alarm
  channel) -> FIX -> PROVE (the `prove` receipt, REVIEWABLE or HOLD; tests
  under an approved profile) -> REPORT (one completion line). A stale sha or
  an unmeasured channel -> HOLD.
- Empty values are explicit: `NOT-MEASURED`, `NOT-APPLICABLE: <why>`,
  `MISSING`. A null result is a result.
- The report is checked against its JSON schema before it is written; if the
  check fails, nothing is written and the command fails (fail closed).
- Size is bounded (`--ai-limit N`, the truncated count is stated).
- The same records as a Markdown work order, with the rules, the evidence
  and a response form in one document: `--format ai-md`, described in
  [AI_WORK_ORDER.md](AI_WORK_ORDER.md).

## 8. Same report on every entry point

| Entry point | What it gets |
|---|---|
| CLI | sections 3-7 |
| npm wrapper | `npx ai-slop-detector ...` passes every flag through; `aiReport(target, { limit })` returns the parsed records (typed in `types.d.ts`) |
| MCP | tool `slop_ai_report` (`target`, `limit`): the JSON Lines as text and the records as `structuredContent`; since 3.24 also in parts with `detail`, `offset` and `item_id` ([GUIDE.md](GUIDE.md#mcp-answers-and-failures)); the JSON snapshots stay on `slop_analyze_file` / `slop_analyze_project` |
| VS Code extension | findings as diagnostics as today; hollow candidates as a separate, lower-level "review" list, never as errors |

## 9. Build order

| Step | Work | Check |
|---|---|---|
| O1 | this contract, reviewed | approved |
| O2 | `ReportView` + Markdown + terminal (sections 3, 5) | done: renderer tests and controls (UNMEASURED never "0", the advice matches the findings), 3.13 / 3.14 comparison on one interpreter |
| O3 | HTML + print CSS + PDF (section 6) | done: three sample sizes, page-by-page PDF check |
| O4 | AI report + schema, `--format ai`, `--report-dir`, MCP, npm (sections 4, 7, 8) | done: schema and fail-closed tests, bundle failure contract, MCP and npm tests |
| O5 | VS Code review list | done: Information-level diagnostics and a separate list |
| O6 | AI work order (`--format ai-md`), auditor and agent modes, token budget | done: see [AI_WORK_ORDER.md](AI_WORK_ORDER.md) |

## 10. Decisions

1. PDF engine: optional headless Chromium (section 6).
2. AI report: JSON Lines, schema `ai-slop-report/1` (section 7).
3. Caps: terminal 5 findings + 3 candidates; PDF page 1 top 5 (at most 3
   candidates), the rest counted.
4. Bundle: only with an explicit `--report-dir`.
