# Release Notes

Detailed change history for AI-SLOP Detector.
For a condensed summary see the [Changelog](../CHANGELOG.md).

---

## v3.25.0 — 2026-12-29

### Summary

LDR, Inflation and DDC read the syntax tree instead of the layout of the text,
and `prove` checks the snapshot itself before it judges from it. The score
formula, weights, severities and bands are unchanged. Details in the
[Changelog](../CHANGELOG.md).

### Changes

- **prove**: a snapshot whose scores do not follow from its own values is
  refused; a gone Python finding is looked up in the original file in git.
- **LDR**: strings and comments that look like `pass` do not count; a raise that
  refuses one case of a working function is code.
- **Inflation**: denied words, names, paths and URLs are not claims.
- **DDC**: types written in strings, defaults and fallbacks are uses; a local
  name that hides an import is not.
- **Interfaces**: naming `ABC` without an abstract method excuses nothing.
- **Reports**: structural coherence is in the JSON only.
- **Python API**: `languages.get_analyzer_for_file("x.py")` gives the detector's own
  result; `LanguageAnalyzer` and `AnalysisResult` are gone.
- **Removed**: `--governance` and `verify-governance`; use `snapshot` and `prove`.
- **After upgrading**: take a new snapshot, and update the VS Code extension with
  the CLI.

---

## v3.24.2 — 2026-12-24

### Summary

`prove` no longer calls a warning fixed because its class was turned into an
interface, and it can check Go fixes. Rules, weights, severities and bands are
unchanged. Details in the [Changelog](../CHANGELOG.md).

### Changes

- **Interface files**: a Python file whose classes all name `ABC` or `Protocol`
  is read by the pattern rules; a file of declarations only stays clean.
- **prove (Python)**: a finding that goes while its function or class is newly
  made an interface is held as `suppressed`.
- **prove (Go, with `[go]`)**: a gone finding is a fix candidate when its
  function is found again, by receiver type and name; deleted, renamed or moved
  functions are held.
- **After upgrading**: take a new snapshot before `prove`.

---

## v3.24.1 — 2026-12-23

### Summary

Fixes from a review of 3.24.0. `prove` no longer calls a warning hidden by
`# slop-disable` without a rule name, or by `@slop.ignore` on a method, a fix.
Rules, weights, severities and bands are unchanged. Details in the
[Changelog](../CHANGELOG.md).

### Changes

- **prove**: suppressions without a rule name, ignored methods and nested
  functions, and one deleted definition of several are held.
- **Project DDC**: modules that only re-export are left out, as in their own score.
- **LDR**: `abstractmethod` counts only in a class that can be abstract; names
  redefined in the file exempt nothing.
- **MCP**: a library that changes while the server runs is read again; answers
  carry a `context` digest; wrong output paths are no longer called a defect of
  the detector.
- **AI report and work order**: files that do not parse are named.
- **After upgrading**: take a new snapshot before `prove`.

---

## v3.24.0 — 2026-12-23

### Summary

The core metrics read what they claim to measure, and an agent can read an MCP
report in parts. Findings, weights, severity penalties and bands are unchanged.
Many scores are lower, mostly because import problems are charged by cause; that
is a fairer charge, not better code. Details in the [Changelog](../CHANGELOG.md).

### Changes

- **DDC**: a file with no import used is scored by how many it has: 12.9 for
  one, 38.1 for ten (both were 84.2).
- **LDR**: empty abstract methods, `Protocol` methods and `overload` signatures
  are declarations, decided per function; other empty functions stay empty.
- **Import findings**: a declared package that is only missing on the machine
  that scans adds nothing; any other import problem adds once per file and
  package. Every line is still reported.
- **Project values**: LDR and inflation weighted by lines, DDC by imports;
  reports name the low-density files.
- **MCP**: summary first, then one finding by `item_id`; unchanged files are not
  analyzed again while the server runs; answers name the files they read; every
  failure has a code, a hint and whether to retry.
- **Single files**: a file no reader reads (`notes.txt`) is refused with exit
  code 1; it was scored as Python.
- **After upgrading**: take a new snapshot before `prove`; check a project
  `--gate`, whose inputs changed.

---

## v3.23.2 — 2026-12-21

### Summary

With the `[go]` extra, Go files are read from the tree-sitter-go syntax tree.
The six Go rules keep their ids, severities and scoring; what they read is
narrower where text matching over-read, and wider where it missed
(`v, _ := f()`). Without the extra, or for a file the parser cannot read, the
regex reader runs and the result says why. Details in the
[Changelog](../CHANGELOG.md).

### Changes

- **Reader**: syntax tree with `[go]`; regex reader otherwise, with
  `fallback_reason` (`parser_unavailable` / `syntax_error`).
- **Rules**: empty functions are declarations with no statements (not `{}` in a
  signature); ignored results are calls only, including `:=`; stdout prints
  only, through the file's `fmt` and `os` imports; `panic` unless declared in
  the function; function size from signature to closing brace.
- **Messages**: no claim that a discarded value is an error or that stdout
  output is debugging; regex messages say they come from a text match.
- **Reader in every report**: terminal, HTML, markdown, text, the AI report
  header (`analysis_modes`) and the work order (`reader:` rows) say how many
  files were read without the syntax tree and why, also when they have no
  findings. Rust results carry `fallback_reason` too. On Python 3.8/3.9 the
  line says syntax-tree analysis needs Python 3.10+ instead of an install hint.
- **VS Code extension 3.23.2**: runs the 3.23.2 backend when none is installed.
- **Limits**: names are checked per function, not per block; package-level
  names, call-shaped conversions and Go 1.26 `new(expr)` are not resolved;
  tree-sitter-go 0.23.0 also does not read generic type aliases (Go 1.24), so
  those files use the regex reader; `prove` still holds Go findings.

---

## v3.23.1 — 2026-12-14

### Summary

`prove` can name a JS/TS fix a fix candidate. It checks that the function of a
gone finding is still there, and that the finding's rule judged that function
again; anything it cannot show stays held. The opt-in JS/TS review rule gets
the success-object boundary of 3.23.0. Details in the
[Changelog](../CHANGELOG.md).

### Changes

- **JS/TS fixes in `prove`**: the snapshot records, for each JS/TS file with
  findings, the function and class names holding a finding's line (qualified,
  such as `Orders.save` or `api.save`; every definition of each) with their
  lines and kind, from the measured bytes. A gone finding whose function is
  found once again, of the same kind, is compared like a Python finding. Held
  otherwise: `symbol_removed` (deleted, renamed, moved, or rewritten as another
  kind of function), `symbol_ambiguous` (new: two functions of that name, or
  two on the same lines), `symbol_unverifiable` (no parser, a parse error, an
  anonymous function, a 3.23.0 snapshot). Name matching within one file, not
  full symbol resolution.
- **Rule judgment**: a gone JS/TS review candidate needs its rule to have
  decided its function again. A rule that no longer applies, could not
  decide, or skipped the construct it reads gives `rule_not_decided` (new).
- **Advisory comparison**: an item held only by `measurement_changed` stays
  `HOLD` (receipt and exit code too) and keeps, under `comparison`, what its
  comparison gives when the measurements are read as equal, marked
  `ADVISORY_ONLY`. Nothing counts it as a fix.
- **`failure_reported_as_success` (JS/TS, opt-in)**: a catch answering `true`
  is a candidate when the function's other returns are `true` or success
  objects (`{ status: "ok" }`), as in Python since 3.23.0.
- Go and Rust are unchanged (gone findings held); Python is unchanged. JS/TS
  cache key `js-cache-v3`.

**Upgrading:** `prove` against a snapshot taken with 3.23.0 reads it, reports
`measurement_changed` (another detector version) and holds; a Python item whose
finding is gone keeps its advisory `comparison`, and JS/TS findings stay
`symbol_unverifiable` (the snapshot has no names). Take a new snapshot after
upgrading.

---

## v3.23.0 — 2026-12-11

### Summary

Reviewed configuration proposals. When a person has reviewed `phantom_import`
findings as false positives, `config propose` turns those decisions into one
`phantom_import_allowlist` entry per top-level module name and shows, with two
scans of the same bytes, everything the entry would remove. It writes nothing.
`--init` no longer edits `.gitignore`. A Python fix closes a way to hide a
swallowed failure from `prove`. Details in the [Changelog](../CHANGELOG.md).

### Changes

- **`config propose PATH --before SNAPSHOT --decisions RECORD`**: a decision is
  review evidence when it is a `REJECT` with a reason,
  `"classification": "FALSE_POSITIVE"` and `"decided_by": "human"`; decisions
  marked `agent_dev` or `synthetic` are kept apart as controls. Each proposal
  is `REVIEWABLE`, `CONTROL_ONLY` or `HOLD` with reasons (for example
  `unreviewed_removed` when the name would also hide findings nobody decided).
  The receipt `ai-slop-config-proposal/1` carries the YAML diff; you apply it.
  Exit 0 / 1 / 2. `decided_by` is recorded, not authenticated.
- **`--init` and `.gitignore`** (behavior change): the config is no longer
  added to `.gitignore`, so CI and teammates scan with the same settings. If an
  earlier `--init` added that line, remove it. The file can name internal
  modules, paths and functions; the docs say so.
- **Bare `True` from a catch-all handler**: a handler around work that answers
  `True` is now a `failure_reported_as_success` review candidate when every
  other value the function returns is a success claim too (`True`,
  `{"status": "ok"}`). Before, changing the handler's `return {"status": "ok"}`
  to `return True` made the candidate disappear and `prove` called it a fix. A
  predicate whose other path returns a computed boolean or `False` is not
  reported. Review candidates are not scored.
- **Self-calibration YAML options** renamed to `--emit-calibration-yaml`,
  `--calibration-output` and `--calibration-profile`; the 3.22 spellings still
  work.
- **Cache**: the analysis cache key is `analysis-cache-v60`.

**Upgrading:** `prove` against a snapshot taken with 3.22.1 reports
`measurement_changed` and holds; take a new snapshot after upgrading. The JS/TS
review rule (opt-in) still counts only a literal `true` on the other paths; it
gets the same boundary in a later release. Real-world usefulness of the proposals is not
established yet: no review labels written by people exist so far.

**Measured:** on a locked corpus of 14 real Python repositories (8,771 items),
every finding, id and score is the same as in 3.22.1; only the analysis engine
version and the measurement fingerprint differ.

---

## v3.22.1 — 2026-12-07

### Summary

A patch for projects that the AI report, the work order and `snapshot`
refused with "the AI report has two items with one id". Three causes, all
present since 3.14.0, are fixed. Findings, severities and scores do not
change, except that a statement after `raise` or `return` in an `except`
handler is now counted once instead of twice. Details in the
[Changelog](../CHANGELOG.md).

### Changes

- **`dead_code` in `except` handlers**: a statement after `raise` or `return`
  inside an `except` handler was reported twice, so its penalty counted twice
  and the two findings shared one id. It is now one finding. The score of a
  file with such a statement goes down where the pattern penalty is not
  already at its cap.
- **Ids on decorator lines**: findings on decorator lines with the same text in
  one class or module (for example `@property  # type: ignore` on two
  methods) shared one id. A decorator line is now addressed by the definition
  it decorates and its place among the decorators
  (`body[1]/decorator_list[0]`).
- **Ids on equal lines inside one statement or decorator**: two findings of
  one rule on lines with the same text inside one call or decorator shared one
  id. They now carry their order inside it (`#1`, `#2`). A finding that shares
  its id with no other keeps it.
- **`prove` and numbered copies**: when one of several numbered copies goes and
  others are left, the rest are numbered again, so `prove` holds the missing
  one (`HOLD`) instead of naming it a fix. When every copy is gone, each is a
  fix candidate.
- **Cache**: the analysis cache key is `analysis-cache-v59`, so results cached
  by 3.22.0 are analyzed again, not reused.

**Upgrading:** the id of an affected finding changes once. `prove` against a
snapshot taken with 3.22.0 reports `measurement_changed` and never reads a
changed id as a fix; take a new snapshot after upgrading.

### Verification

- Full test suites on the release candidate pass on Python 3.14 (with the
  extras) and Python 3.8 (base install) on Windows, and on Python 3.12 on
  Linux; CI passes on Python 3.8 to 3.12.
- Corpus of 14 repositories: compared with 3.22.0, the only changes are two
  double-counted `dead_code` findings removed and six decorator-line ids; every
  AI report validates and no scan failed.
- Ids are the same on Windows and Linux and with LF or CRLF line endings.
- Targeted mutation tests of the fixes, including the `prove` hold: every
  mutant was caught.
- The wheel and sdist installed in clean Python 3.8 (base) and Python 3.14
  (`[mcp]`) environments: the AI report, the work order, the MCP report,
  snapshot and prove tools, and CLI `snapshot` / `prove` on a project with all
  three cases.

### Limits

- Two findings of one rule on one line are still refused as a duplicate.
- A copy that `prove` holds because the copies were numbered again shows the
  reason `reworded`; it means that which copy went is not known.
- `PERSISTS` for a numbered copy means a copy with that text and order is
  still there, not that it is the same physical copy.

---

## v3.22.0 — 2026-12-06

### Summary

Every MCP tool that scans now reads one config per request, the same one the
CLI would read, and JS/TS results are cached across CLI scans like Python
results. Scores, findings and finding ids do not change. The JS/TS hollow
review stays experimental, unscored and off by default. Details in the
[Changelog](../CHANGELOG.md).

**Behavior change for MCP users:** `slop_analyze_file`, `slop_analyze_project`,
`slop_ai_report` and `slop_work_order` now read the project's
`.slopconfig.yaml` when no `config_path` is given, as `slop_snapshot` and
`slop_prove` already did. The order is `SLOP_CONFIG`, then `config_path`, then
the project's file, then the defaults. An invalid or missing config, or one
outside the server root, is an error on every tool.

```mermaid
flowchart LR
    R["MCP request"] --> C["one config<br/>SLOP_CONFIG > config_path > .slopconfig.yaml"]
    C --> T["analyze / ai_report / work_order<br/>snapshot / prove"]
    F["CLI scan of a JS/TS file"] --> K{"same bytes, path, root,<br/>config, parser, version?"}
    K -- yes --> H["reuse the stored result"]
    K -- no --> A["analyze and store"]
```

### Changes

- **One config per MCP request** (above).
- **JS/TS analysis cache**: a CLI scan reuses a JS/TS file's stored result while
  the file's bytes and path, the scan root, the config and analyzer options,
  the parser and grammar versions and the detector version are unchanged. A
  reused result is the result a fresh analysis gives. `--read-only`, MCP,
  `snapshot` and `prove` do not use the cache; `advanced.analysis_cache_enabled:
  false` turns it off.
- **Fixed**: `--js` with `--format ai` or `--format ai-md` no longer prints a
  text summary after the report.

### Verification

- Full test suites on the release candidate pass on Python 3.14 (with the
  extras) and Python 3.8 (base install, no parser) on Windows, and on Python
  3.12 on Linux; CI passes on Python 3.8 to 3.12.
- Corpus of 16 repositories and a control project: every scan result is identical to the result
  before the cache, read-only, on the first cached scan and on a repeated
  scan, with the JS/TS checks on and off. Repeated scans write nothing.
- The four JS/TS checks through every surface (JSON, AI report, work order,
  report.md / report.html, MCP, snapshot / prove): the same candidate ids with
  and without the cache, scores unchanged with the checks on or off, and a
  candidate that disappears is still held, never counted as fixed.
- Targeted mutation tests of the cache: every tested mutant was caught.
- The wheel and sdist installed in clean Python 3.8 (base) and Python 3.14
  (`[mcp]`, tree-sitter) environments: the CLI, the fix loop, the MCP server
  (all scanning tools reading the project config), the JS/TS checks and the
  cache.

### Limits

- The cache helps repeated CLI scans only. A first scan, with an empty cache
  (for example in CI without a kept cache), does some extra work per JS/TS file.
  Read-only scans, MCP, snapshot and prove are unchanged.
- One cache entry per file path: alternating between two configs analyzes
  again. Results whose JS/TS hollow coverage is `UNMEASURED` are not stored.
- Each stored result carries a checksum, which catches accidental damage; it is
  not protection against someone who can write the cache file.
- The JS/TS checks are unchanged from 3.21: `input_ignored_with_constant_result`
  and `success_without_effect` read function declarations only, and their
  usefulness is not yet established.

---

## v3.21.0 — 2026-12-04

### Summary

Hollow-code review for JavaScript and TypeScript, as an experimental feature
that is off by default. Turned on, JS/TS files get unscored review candidates
of the kind Python already has: a `catch` or `finally` that reports success
over a failure, async work not awaited before a success return, an input
ignored by a function with a constant result, and success without effect.
When a check cannot decide it says why. Scores and the findings of the
existing rules do not change, on or off. Details in the
[Changelog](../CHANGELOG.md).

To try it, install the parser and turn the checks on in `.slopconfig.yaml`
(installing `[js]` alone does not turn them on):

```yaml
advanced:
  js_hollow_enabled: true
```

```mermaid
flowchart LR
    T["JS/TS file<br/>tree-sitter"] --> F["facts of one file<br/>scopes, bindings, calls"]
    F --> R["four checks"]
    R --> C["review candidate<br/>not scored"]
    R --> U["undecided<br/>with the reason"]
    C --> W["report / work order<br/>prove: HOLD if gone"]
```

### Verification

- Full test suites on the release candidate pass on Python 3.14 (with the
  extras) and on Python 3.8 (base install, no parser).
- 19-repository corpus: with the checks off (the default), every scan result
  is identical to the 3.20 analysis (with its one later fix) apart from the
  two JS/TS fields, which are empty; turned on, every result is identical to
  the result of the checks before they became opt-in.
- The four checks through every surface (JSON, Markdown, HTML, AI report,
  work order, snapshot / prove, MCP), on and off; a JS/TS candidate that
  disappears is held, never counted as fixed, and turning the checks on or
  off between snapshot and prove is reported as a measurement change.
- Off, none of the new analysis code runs (counted per call on two projects).
- Targeted mutation tests of each check: every tested mutant was caught.
- The wheel and sdist installed in clean Python 3.8 (base) and Python 3.14
  (`[mcp]`, tree-sitter) environments: the CLI, the fix loop, the MCP server,
  and the JS/TS checks (off by default; turned on: candidates with tree-sitter,
  `no_parser` without it).

### Limits

- Usefulness is not established. On the corpus and on four further JS/TS
  projects the checks raised one candidate, and on review it was not a hidden
  failure (a handler returning `true` as "handled" after sending an HTTP 400).
  Detection accuracy was not independently validated.
- Scope: `input_ignored_with_constant_result` and `success_without_effect`
  read function declarations only; arrow functions, methods and callers in
  other files are not covered. Code written mostly with arrow functions gets
  little from them.
- Cost: with the checks on, JS/TS scans take noticeably longer (observed on
  two JS/TS projects; the runs were not controlled enough to publish a
  figure). JS/TS results are not cached, so the cost recurs on every scan.
  Off, the default, they do not run.

---

## v3.20.0 — 2026-12-02

### Summary

Reliability and the people around the fix loop, with no new analysis. A
Python file is parsed once per analysis and its walks are shared, so the same
findings come out faster. Two detection defects are fixed: suppression
comments after code on lines with strings were missed, and `hydra` imports
from `hydra-core` read as phantom. The `--fix` patches that changed behaviour
without a test are withdrawn and three legacy flags are deprecated. Reports
show each item's id, the prove receipt leads with what changed, `snapshot` and
`prove` take a config, and the VS Code extension shows a receipt read-only in
**Show Fix Loop**. Details in the [Changelog](../CHANGELOG.md).

```mermaid
flowchart LR
    R["report.md / html<br/>item ids"] --> W["work order<br/>same ids"]
    W --> S["snapshot --config"]
    S --> F["agent fixes"]
    F --> P["prove --config"]
    P --> V["Show Fix Loop<br/>read-only"]
    V --> H["a person reviews"]
```

### Verification

- Full test suites on the candidate source before the version change (the
  release differs in version strings and documentation only): Python 3.14
  2,622 passed, Python 3.8 2,556 passed.
- 14-repository corpus against 3.19.0: all 86 pattern-finding changes are the
  intended ones (74 `lint_escape` added; 6 `hydra` imports move from
  `phantom_import` HIGH to `runtime_unavailable_dependency` MEDIUM), 339
  messages are reworded, and no semantic, claim or scan-coverage difference
  was observed. The performance steps were each replayed with identical JSON.
- Targeted mutation tests of the new receipt, config and Fix Loop checks:
  every tested mutant was caught by a test.
- Linux CI (Python 3.8 to 3.12, with the MCP and REST tests that must not
  skip) and the wheel and sdist installed in clean Python 3.8 and Python
  3.14 `[mcp]` environments: the CLI, the loop with `--config` and the MCP
  server with the official client.

### Limits

- Detection accuracy was not independently validated in this release: the
  checks above show the findings changed only where intended, not how many of
  them are right.
- In the Fix Loop view a matching snapshot digest is a reference match; the
  view does not re-hash files.

---

## v3.19.0 — 2026-11-29

### Summary

The agent remediation loop. `snapshot` before a fix and `prove` after it give
an agent an answer to "is it fixed?" that is not its own: the receipt is
`REVIEWABLE` (a candidate for a person to review, never an approval) or `HOLD`
with the reasons, what each reason means and which decision holds which item.
An MCP server on the official SDK (`[mcp]` extra, Python 3.10+) serves the work
order, the AI report and the loop as tools and tells the agent their order on
connect. `report.md` leads with the findings, the legacy `--fix` is deprecated
and no longer damages files, and three edge cases of 3.18.2 are fixed. Details
in the [Changelog](../CHANGELOG.md).

```mermaid
flowchart LR
    W["work order"] --> V{"verify each item<br/>ACK / REJECT / UNSURE"}
    V --> S["snapshot"]
    S --> F["agent fixes"]
    F --> P["prove"]
    P -->|HOLD| F
    P -->|REVIEWABLE| H["a person reviews"]
```

### Verification

- Deliberate fake fixes (a suppression comment, an `fp:` declaration, a
  disabled rule, an excluded file, a deleted or renamed function, a file that
  no longer parses) come back `HOLD`, never `REVIEWABLE`. Every guard of the
  loop was removed in a copy of the source and a test failed every time
  (prove 44 of 44, MCP server 15 of 15).
- Frozen 14-repository corpus against 3.18.2: no pattern finding added or
  removed and scores equal; 43 dotted-import findings are reworded.
- Wheel and sdist installed in isolated environments on Python 3.8 (base) and
  3.14 (`[mcp]`): the CLI, the loop and the MCP server with the official
  client.

### Correction

The 3.18.2 notes said a `locals()` / `vars()` snapshot that reaches the result
"carries every parameter"; it counts as a use of every parameter.

---

## v3.18.2 — 2026-11-26

### Summary

A reliability patch for agents. `ignored_parameter` no longer reports
parameters when a `locals()` / `vars()` snapshot that reaches the result counts as a use of them, a
well-known import name with no identified provider is an undeclared dependency
(MEDIUM) instead of a phantom import (HIGH), `explain <rule>` gives the rule's
own question, and the agent documents point at the work order. Scores change
where those findings occur. Details in the [Changelog](../CHANGELOG.md).

### Verification

- Frozen 14-repository corpus against 3.18.1: 291 `phantom_import` findings
  became `undeclared_dependency` at the same location, 8 `ignored_parameter`
  findings were removed, no other finding changed.
- Semantics-preserving pairs (a value read directly or through `locals()`)
  and the cases that must still be reported (a dropped snapshot, an unread
  parameter, a shadowed `locals`) are tests; each guard was removed in a copy
  of the source and a test failed every time.

---

## v3.18.1 — 2026-11-25

### Summary

A patch release with no change to analysis, findings or scores. The VS Code
extension goes to 3.18.1 with the 3.18 backend: the `phantom_import` Quick Fix
works again with the reworded 3.18 message, and Show Gate Decision, Show File
History, Show History Trends and Install Git Pre-Commit Hook, which never
worked, do. The documentation is corrected where it no longer described the
code, including a 3.18.0 change the notes left out: the import graph follows
the new module roots and scan boundary. Details in the
[Changelog](../CHANGELOG.md).

### Verification

- The detector's own source scanned before and after: 127 files, the same
  findings (rule, severity, message, evidence), metrics and project score; two
  findings moved up one line where a docstring line was removed.
- The changed source files have the same executable AST apart from docstrings
  and comments.
- The extension's Quick Fix and gate reading are tested on real 3.17.0 and
  3.18.0 backend output, without VS Code.

---

## v3.18.0 — 2026-11-23

### Summary

Python import findings are judged by which distribution provides the import
and where that evidence comes from, instead of by spelling and by what the
analyzer happens to have installed. The REST API answers local clients only,
and the experimental `slop_detector.auth` package is removed. Scores change
where import findings occur. Every change is listed in the
[Changelog](../CHANGELOG.md); the design, the evidence ladder and the limits
are in [IMPORT_PROVIDER_RESOLUTION.md](IMPORT_PROVIDER_RESOLUTION.md).

### What moves when you upgrade

- **Declared dependencies with another import name are declared**: `Pillow`
  -> `PIL`, `scikit-learn` -> `sklearn` and the like are
  `runtime_unavailable_dependency` (MEDIUM) or `declared_outside_primary_metadata`
  (LOW) where the package is not installed, not `phantom_import`. Import names
  are compared exactly. PEP 735 `[dependency-groups]` and `[tool.uv]
  dev-dependencies` are read.
- **`phantom_import` is HIGH at most** (it was CRITICAL) and means that no
  installed distribution, declaration or known provider supplies the name. Its
  suggestion asks which package was meant before anything is installed or
  declared. The CI gate's `critical_patterns_fail`, purity, `has_critical`,
  history and governance no longer count it as CRITICAL.
- **New rules**: `undeclared_dependency` (the provider is known but not
  declared; MEDIUM, HIGH only when the project's own environment identifies the
  one provider) and `provider_conflict` (MEDIUM: the installed module comes
  from another distribution than the declared one; `phantom_member` no longer
  checks names against it).
- **The project's own virtual environment** (a directory with `pyvenv.cfg`
  directly in the project root) is read as files, never executed; markers and
  platform tests are evaluated for it. Import resolution stays inside the scan
  root and does not follow links out of it.
- **Evidence on every import finding** (`evidence`: import name, provider,
  provider state, environment, and more where it applies); other findings
  serialize as before.
- **Scores**: score contract `3.18` (an analyzer-only `provider_conflict` adds
  nothing; `undeclared_dependency` adds once per file and provider) and the
  `phantom_import` severity change; analysis cache `analysis-cache-v55`.
- **REST API**: no cross-origin access by default and only loopback host
  names; a browser page of another origin that called it must be listed with
  `create_app(allowed_origins=[...])`.
- **Removed**: `slop_detector.auth` (simulated OAuth, SAML without signature
  verification, never used by the analyzer, CLI, MCP server or REST API).
- **Known limits**: the shipped distribution-to-import mapping is
  hand-curated (10 of 30 entries verified against local artifacts); the names
  a relative import asks for are not checked; the MCP server still frames
  messages with `Content-Length` (a server on the official MCP SDK is planned
  for 3.19).

---

## v3.17.0 — 2026-11-19

### Summary

The default terminal screen is redrawn to fit one window, `--interactive`
lets you choose which report files to save, six fix texts now name only
changes that resolve their finding, and the AI work order shows both keys its
PROVE step compares. How scores are computed and the findings are unchanged.
Every change is listed in the [Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **The terminal summary is a panel**: the score, its band and a meter,
  findings per severity and files per language, then `Fix first` (at most 5)
  and `To review (not scored)` (at most 3), one line per item, and one `Next`
  step. `--details`, `--quiet`, JSON and the report files are unchanged; a
  script that read the summary's text should read `--quiet` or JSON.
- **Progress is a box** that names the phase and disappears when the scan
  ends; nothing is drawn when stderr is not a terminal. A console that cannot
  draw the box characters, or a Windows console without VT processing on an
  East Asian code page, gets it in ASCII.
- **`--interactive`** asks, after the summary, which reports to save
  (`[1] HTML  [2] Markdown  [3] AI work order  [4] JSON`); it never asks
  without the option or without a terminal, and refuses options that already
  decide the output, CI options and `--read-only`.
- **Six fix texts changed** (`empty_except`, the optional import guard,
  `return_none_placeholder`, `todo_comment`, the two `lint_escape`
  suppressions, `placeholder_variable_naming`): each offered a change the
  detector does not accept (a comment, a docstring, a ticket number, a
  narrower `# noqa`, a setting that does not exist for the rule). Only the
  `suggestion` / `fix` text changes; findings, scores and the rest of the
  JSON are byte-identical. The analysis cache is `analysis-cache-v54`: the
  first scan after upgrading analyzes each file again.
- **The AI work order** shows each item's `cause_key` next to its
  `semantic_key`.
- **`review` and `--gate`** say what their verdict judged (`per file: 0
  failed, 2 warned of 129 files`; a HALT recommends only the conditions that
  failed). The `--gate` JSON's `recommendation` changes the same way.
- **The MCP server is no longer recommended**: it frames messages with a
  `Content-Length` header, while the MCP specification's stdio transport is
  newline-delimited JSON, so a client that follows the specification gets no
  reply. Use the CLI JSON or the Claude Code skill; a server on the official
  MCP SDK is planned for 3.18.
- **The VS Code extension is 3.17.0**: it bundles the 3.17.0 npm wrapper and
  runs the Python package of its configured interpreter; its own behavior is
  unchanged.

---

## v3.16.3 — 2026-11-18

### Summary

A fix for files with an `fp:` declaration (added in 3.16.2). From the second
scan on, such a file failed to load from the analysis cache: a single-file
scan failed with exit 1, and a project scan finished with exit 0 but left the
file out of its results. 3.16.3 reads the declaration back from the cache as
it was written. Scoring, the scan JSON format and the gate are unchanged.

### What moves when you upgrade

- **A declared file stays in every scan.** A project scan reports the same
  files on the first and on later runs; before, the declared file was missing
  from later runs and from the file count.
- **The first scan after upgrading analyzes each file once more**, as after
  any upgrade: the cache key includes the installed packages. Later scans use
  the cache. The cache format and version are unchanged.
- **Not affected:** `--read-only` scans, and MCP and REST scans (read-only by
  default); none of them uses the cache.
- **The VS Code extension** runs the Python package of its configured
  interpreter, so upgrading the package (`pip install -U ai-slop-detector`)
  fixes the extension's scans; the extension version stays 3.16.2.
- Before upgrading, turn the cache off in `.slopconfig.yaml` to avoid the
  problem: `advanced: {analysis_cache_enabled: false}`.

---

## v3.16.2 — 2026-11-18

### Summary

Self-calibration says where its evidence comes from and how far it can be
trusted. History records every analyzed language and stores a metric only
when it was measured. `--self-calibrate` reads history without writing it,
shows each rule's evidence, and can print its report as JSON. How scores are
computed and the scan JSON format are unchanged; a suppression comment with
words after `fp:` can show findings again (below). Every change is listed in the
[Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **The first scan upgrades `~/.slop-detector/history.db` once** (schema v7)
  and first keeps the database as it was in `history.pre-v7.db`, next to it.
  It prints one line: `Notice: History database upgraded to v7. ...`. Some
  history commands of older releases fail on the upgraded database
  (`--show-history` on a row without a metric, `--history-trends` on a day
  without an LDR value); to go back, restore the copy
  ([HISTORY_TRACKING.md](HISTORY_TRACKING.md)). The copy is a way back, not
  compatibility. If the copy cannot be made, history is not recorded for that
  run (one warning line) and the database is left as it was.
- **JS/TS, Go and Rust files are recorded in history** (only Python files
  were); their rows hold no LDR, inflation or DDC.
- **`fp:` declares a false positive**:
  `# slop-disable-next-line <rule> fp: <reason>` suppresses what the plain
  directive suppresses and records the user's judgment. A directive that
  already had `fp:` followed by words now suppresses only the rules before
  `fp:` (the words after it were read as rule ids, so a reason containing
  `all` suppressed every rule), so such a line can show findings again.
- **`--self-calibrate` changes its screen**: a table of evidence per rule
  (warning resolved, unchanged warning, plain suppression, `fp:`
  declaration); the per-rule number is an unchanged-warning rate (it was
  labeled a false-positive rate, with advice to exclude rules); an `ok`
  status says the gap test passed and detection accuracy was not validated.
  `--self-calibrate --json` prints the report as data with `"applied": false`.
  Weights are still never written.
- How scores are computed and the scan JSON format are unchanged. Apart from
  the `fp:` case above, a scan gives the same findings, scores and gate
  decisions as 3.16.1 (three sample scans give byte-identical JSON).

---

## v3.16.1 — 2026-11-17

### Summary

Rust files are analyzed, and the regex readers of Go and JS/TS no longer read
text inside strings and comments as code. The README is rewritten: what
the tool is, a quick start, a picture of the terminal screen, and a short
section each for VS Code, CI/CD, AI agents, local calibration and security;
the full reference is in [GUIDE.md](GUIDE.md). A test holds its "no network
calls" line: a scan with every network connection refused attempts none. There is no
3.16.0 on PyPI or npm (the number was used by a VS Code Marketplace build
only). Every change is listed in the [Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **A project with `.rs` files gets Rust findings**: `todo!()` and
  `unimplemented!()` outside test code (high), `dbg!()` (medium), TODO/FIXME/
  HACK/XXX comments (low, not scored). They count toward the project score
  and `--ci-mode` judges them like JS/TS and Go files, so **the gate's
  decision can change for such a project**. One stub call alone is 25 points
  and does not fail `--ci-mode hard`; three in a short file reach the
  critical band.
- **Go and JS/TS (regex reader) scores can drop.** `fmt.Println(...)`,
  `panic(...)`, `console.log(...)` or `: any` written inside a string or a
  comment is no longer a finding, and a brace inside a Go string no longer
  ends a function early. A file that failed the gate on such text no longer
  does.
- With the `[go]` extra installed, Go results say `ast_mode: false` and scan
  coverage says `mode: regex` (they said tree-sitter although the regex
  reader produced the result). Go findings and scores are unchanged by this.
- JSON, REST and the npm types gain `rust_file_results` and a `rust` entry in
  scan coverage (additive keys).
- The `--ci-report` body starts with the gate's verdict and its reason and
  lists files that could not be analyzed.
- The next steps name the file with the most severe findings in any language.

### Verification

- Rust: the token scanner and the tree-sitter reader are held to the same
  findings by parity tests; the CI job that installs the `[rust]` extra fails
  if any of them is skipped.
- A new language reaches every consumer (reports, gate, summary, history,
  JSON, REST) through one registry; 16 deliberately broken copies of that
  wiring were caught ([ADDING_A_LANGUAGE.md](ADDING_A_LANGUAGE.md)).
- The rule counts in the README (Python 37, JS/TS 8, Go 6, Rust 4) are
  checked against the pattern registry by a test.

---

## v3.15.2 — 2026-11-13

### Summary

A gate patch. `--ci-mode` judges JS/TS and Go files with the thresholds of
Python files. Findings, scores and the analysis are unchanged; the gate's
decision can change. Every change is listed in the [Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **JS/TS and Go files are judged by the gate.** A file whose score is in the
  critical band, or that has three critical findings, fails `--ci-mode hard`;
  one in the suspicious band, or with five high findings, warns. Up to 3.15.1
  the gate read Python files only: a Go-only project at score 100 with three
  critical `go_panic` findings passed with exit 0. **A project with JS/TS or Go
  files can now fail a gate it passed before.**
- Inflation and DDC are Python metrics; JS/TS and Go files are not judged on
  them.

### Verification

- 12 new controls (the measured Go-only project through the CLI gate path,
  and every threshold for JS/TS and Go in hard, soft and quarantine mode);
  9 of them fail on 3.15.1. 11 of 11 deliberately broken copies of the gate
  were caught.

---

## v3.15.1 — 2026-11-13

### Summary

A patch for the human reports. Every finding of every language now reaches
`report.md` and `--details`, each with its fix. Findings, scores and the
analysis are unchanged. Every change is listed in the [Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **`report.md` matches the HTML report.** It lists every finding (JS/TS and
  Go included, which it never did) with its own fix, then the files, and names
  the tool version. The fixed closing recommendations are gone.
- **`--details` lists what it counts.** Every finding and hollow review
  candidate, with location, rule, evidence and fix, in plain and rich output.
  Before, a clean-band scan said findings were open and listed none.
- **JS/TS and Go findings carry a fix in the default install.** The regex
  fallback (no `ai-slop-detector[js]`) and two Go rules left the fix empty
  (`MISSING` in the AI report and work order).

### Why it happened

The analysis was right in every case; the reports were not. 3.14.0 built one
report view for the terminal summary, the HTML report and the AI outputs, but
the findings of `report.md` and `--details` still came from older code that read
Python file results only and listed files by their deficit band. The fallback
analyzers were written without fix texts. Details: the 3.15.1 entry of the
[Changelog](../CHANGELOG.md).

### Verification

- 9 new controls fail on the 3.15.0 code and pass on 3.15.1; 12 of 12
  deliberately broken copies of the new code were caught.

### Known limitations

- `--ci-mode hard` judged Python files only; fixed in 3.15.2.
- The limitations listed for v3.14.0 still apply.

---

## v3.15.0 — 2026-11-13

### Summary

A work-order release. The AI work order (`--format ai-md`) groups its items
into families, binds each file to its scan-time SHA-256 once, and reads itself
back before it is written. The JSON Lines report, findings, scores and the
analysis are unchanged. Every change is listed in the [Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **The work order has a new layout and names it.** The header reads
  `format: ai-slop-work-order/2 markdown work order | records ai-slop-report/1`.
  Items are `#### Wnn` blocks under `### Gnn` family headers that state the
  shared fix and channel once; a `## FILES` table holds each file's SHA-256 and
  binding, and items point to their row (`B01`). A tool that parses the
  Markdown work order needs to follow this layout; the item fields are the same.
  The JSON Lines report (`--format ai`) does not change.
- **A lossy work order is never written.** The renderer reads the document
  back: every item exactly once, every field it shows equal to its record,
  every item bound to its file's hash, family counts that add up. Otherwise it
  stops with `the work order is not lossless` and writes nothing.
- **More evidence within the same token budget.** Short functions whose whole
  body costs less than an excerpt are drawn whole, and family headers are paid
  for in the allocation. On a snapshot of this repository (227 items), the
  auditor work order at 32,000 estimated tokens shows the evidence of 144 items
  instead of 113 with 3.14.2.
- **VS Code extension:** "Copy work order" carries the item's family header and
  its FILES row; it still reads a work order from a 3.14 backend.

### Verification

- Test suite: 2,010 passed, 2 skipped (Python 3.14); 1,969 passed, 34 skipped
  (Python 3.8).
- Mutation testing: 24 of 24 deliberately broken copies of the family key,
  file table, read-back check and budget allocation were caught.

### Known limitations

- Severity stands in for a fix-risk tier in the family key; the detector does
  not compute a fix-risk tier yet.
- The limitations listed for v3.14.0 still apply.

---

## v3.14.2 — 2026-11-12

### Summary

A patch for one defect of the AI outputs with tree-sitter installed, and the
JS/TS and Go fix of the VS Code extension. Findings, scores and the analysis
are unchanged. Every change is listed in the [Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **Two findings of one rule on one line keep two ids.** A TypeScript line
  such as `(a: any, b: any)` gave two `js_any_type` findings with one id, and
  the AI report, the work order and `--report-dir` then refused the whole
  project ("two items with one id"). With `ai-slop-detector[js]` installed,
  this project's own 3.13.0 tree had three such lines. They are now located
  by their column (JS/TS) or their order on the line (Go); a finding alone on
  its line keeps its id.
- **VS Code extension: JS/TS and Go files show their findings.** A JS/TS or Go
  file analyzed on its own was rejected ("CLI output schema mismatch") and
  showed no line findings; it now shows them, and Analyze Workspace lists
  these files. Their summary shows the language and its LDR-equivalent
  instead of inflation and DDC printed as 0.

### Known limitations

- The limitations listed for v3.14.0 still apply.

---

## v3.14.1 — 2026-11-12

### Summary

A patch for two defects of the 3.14.0 AI outputs, and the VS Code extension
brought up to the 3.14 report surfaces. Findings, scores and the analysis
are unchanged. Every change is listed in the
[Changelog](../CHANGELOG.md).

### What moves when you upgrade

- **AI outputs on any console.** `--format ai` and `--format ai-md` printed to
  a console whose code page lacks a character of the report (cp949 on a
  Korean Windows, an em dash in a JS rule message or a docstring) failed with
  `UnicodeEncodeError`. They are now written as UTF-8, like the `-o` file.
- **A file scanned on its own is named.** A single JS/TS or Go file scanned
  alone was located as `.` (`at [FACT]: .:3` in the work order); it is
  located by its file name in every report.
- **VS Code extension.** Docstring-promise candidates in the editor; "Copy
  work order for an AI agent" copies the item as the backend's work order
  writes it; Export Report writes the AI work order (auditor or agent); lines
  of a file edited after its analysis are marked as possibly moved; each
  channel's measurement state is shown. See the extension's README.
- npm types declare the 3.14 file-result fields (`claim_findings`,
  `claim_coverage`, `source_sha256`, `content_origin`).

### Known limitations

- The limitations listed for v3.14.0 still apply.

---

## v3.14.0 — 2026-11-12

### Summary

A report release. One report view now feeds a one-screen terminal summary,
Markdown, a self-contained HTML report and its A4 PDF, and two outputs for AI
agents: the AI report (`--format ai`, JSON Lines) and the AI work order
(`--format ai-md`), a Markdown document an agent can verify, fix and prove
from. A new hollow channel lists code that reports work it does not do as
review candidates, separately from the score. Every change is listed in the
[Changelog](../CHANGELOG.md). The surfaces are shown in the README under
[What You Get](GUIDE.md#what-you-get); the work order is described in
[AI_WORK_ORDER.md](AI_WORK_ORDER.md).

### What moves when you upgrade

- **The terminal shows a summary.** The default screen holds the score, the
  top 5 findings, the top 3 hollow candidates and the next steps. The 3.13
  tables are behind `--details`; `--quiet` prints one line. Scripts that read
  stdout should use `--json` or `--format ai`; JSON only gains keys and exit
  codes are unchanged.
- **Hollow review candidates are new and unscored.** `success_without_effect`,
  `input_never_used`, `failure_reported_as_success`,
  `finally_return_hides_failure`, `success_ignores_outcome`,
  `effect_never_runs` and `claim_without_mechanism` appear in their own
  section, with how many functions were analyzed and how many could not be
  decided. They never change the score or the status band.
- **Some placeholder findings move.** An empty registered method is reported
  unless it declares the no-op; a comment marking the body unfinished keeps
  the finding; success text is never a declared answer; fixed text where the
  docstring promises a state lookup is reported. `ignored_parameter` is
  narrower for named bases and parameter families. Scores of the affected
  files move by the existing penalty of each finding.
- **New outputs.** `-o report.html`, `-o report.pdf` (needs an installed
  Chrome, Edge or Chromium), `--format ai`, `--format ai-md` with
  `--ai-mode`, `--ai-limit`, `--ai-token-budget`, and `--report-dir` for all of
  them at once.
- Analysis cache `analysis-cache-v53`; entries from 3.13 are recomputed.

### Known limitations

- The hollow channel follows calls inside one module. A call into another
  module, a parameter's method or a value chosen at run time is open, and a
  function that depends on one is `EFFECT_UNKNOWN`, not a candidate. On the
  code measured during development that was more than half of the functions,
  so many hollow functions are not found.
- Docstring promises are checked for pagination, parallel work, aggregation,
  rejection, validation, live data and computed results. Retry and cache
  promises are extracted but `NOT_EVALUATED`. A parallel promise counts a
  `Thread` or `Process` as its mechanism only when the function starts it
  (`.start()` on the object, its name, or the list a loop starts); threads
  appended to a list and started elsewhere leave the promise undecided.
- JS/TS and Go item locators are lines: a line shift changes their ids.
- The token budget is an estimate (characters / 4). On a very large project
  the index of every item alone can exceed a model's context; splitting a work
  order is not available yet.
- The agent work order states its preconditions; the detector does not check
  them or the agent's response.
- The limitations listed for v3.13.0 still apply.

---

## v3.13.0 — 2026-11-08

### Summary

Fewer placeholder findings on null objects, base-class defaults and framework
hooks that declare their defaults, and a few more stubs caught.

### What moves when you upgrade

- **Declared defaults are not stubs.** A class named as a null object or a base
  (`NullRenderer`, `BaseFeature`), a constant answer in a subclass of such a
  base, an empty `@click.group()` body, and `raise NotImplementedError` where a
  base or sibling methods fix the interface no longer produce placeholder
  findings. A log line in front, a constructed success answer or a docstring
  that says "placeholder" keeps the finding.
- **A declared no-op is not a stub.** An empty body whose docstring summary
  sentence says no-op or does nothing, in a method whose signature a base fixes
  or a callback registered by value, is no longer reported. The words alone
  never exempt: a denial or demand in that sentence, "placeholder", "for now",
  a declaration only in a later sentence, or a function with no base or
  registration keeps the finding.
- **More stubs are caught.** Print or log lines before `raise
  NotImplementedError`, a class built from literals with a success mark, a
  swallowed failure followed by a constant the comment calls invented, a
  documented parameter never read, and a function that only builds values it
  throws away.
- Scores of files with declared defaults go down; the scoring formula, bands
  and JSON keys are unchanged. Analysis cache `analysis-cache-v37`.
- **The VS Code extension carries the core's version again** (3.13.0; it had
  stayed at 3.8.9). Its views read the same JSON fields as before.

### Known limitations

- A base no-op overridden in another file, a no-op hook whose reason is only
  in its docstring, a null object not named as one, and a helper returning a
  fixed symbol can still be reported: the evidence is not in one file or name.
- An ignored input whose call site is in another module, and a hollow result
  only the meaning of names reveals (a "mail sent" with no recipient), are not
  found.
- An empty `pass` body under a registering decorator is treated as declared
  (`@register(...) def load_checkpoint(...): pass` is not reported).
- `ignored_parameter` can report parameters kept by a signature that siblings,
  a framework callback or a base interface fix.
- `return_constant_stub` can report functions whose name or docstring says the
  constant is the answer (`*_prompt`, `*_message`, a tool acknowledgement).
- Interface no-ops are reported when their base is outside the module or their
  reason is only in a comment, including a `@singledispatch` default that
  raises `NotImplementedError`.

---

## v3.12.0 — 2026-10-26

### Summary

v3.12.0 is a detection release: it reports code that looks finished but is not.
A realistic, lint-clean hollow module (a fraud screen that always answers 0.0, a
gateway that always answers `True`) scored clean on v3.11.0. Four rules now catch
it. Each change is listed in the
[Changelog](../CHANGELOG.md#3120---2026-10-26).

### What moves when you upgrade

- **Stubs hidden behind logging are stubs.** `logger.debug(...); return 0.0` is
  reported like `return 0.0` (`return_constant_stub`); logging then returning an
  argument unchanged is `return_input_stub` (Medium).
- **A failure that answers like a success is reported.** A catch-all handler
  returning the same result as the `try` body's only return is
  `failure_as_success` (High).
- **Ignored inputs are reported.** An option (a parameter with a default) that is
  never read, or any input of a module function answering with a literal, is
  `ignored_parameter` (Medium).
- Scores of files with such code go up by the existing penalty of each finding.
  The scoring formula, band boundaries and JSON keys are unchanged.

### Upgrade notes

- New pattern ids: `return_input_stub`, `failure_as_success`, `ignored_parameter`.
  Disable one with `--disable <id>` or `patterns.disabled` in `.slopconfig.yaml`.
- The analysis cache is recomputed once (`analysis-cache-v34`).

---

## v3.11.0 — 2026-10-23

### Summary

v3.11.0 puts one scan engine, `ScanService`, behind the CLI, the MCP tools
and the REST API, and makes the two programmatic surfaces read-only by
default. Findings, scores and the analysis cache are the same as in v3.10.1;
no scoring or precision change is part of this release. Each change is listed
in the [Changelog](../CHANGELOG.md#3110---2026-10-23).

### What moves when you upgrade

- **MCP and REST scans write nothing by default.** The MCP tools write
  neither the analysis cache nor history. The REST routes write no cache, and
  record history only when a request sets `"save_history": true` (the default
  is now `false`).
- **The REST server listens on this machine only.** `slop-api` binds
  `127.0.0.1:8000`; pass `host="0.0.0.0"` to `run_server` to open it to the
  network.
- **Agents can tell a measured score from an empty one.** The agent project
  response adds `measurement_state`, `score_valid` and `reason` to its
  `summary`. A scan whose files all failed still reports `overall_status:
  clean`; `score_valid: false` says the score measured nothing.
- **A Python API for embedding the scanner.** `ScanService` runs a scan with
  progress events, cancellation and typed errors, read-only unless asked
  otherwise; `ExportService` writes the same JSON, Markdown, HTML and text
  reports as the CLI. The planned desktop application is built on it.

### Upgrade notes

- **These are behavior changes in a minor version.** If a client relied on
  REST history being recorded by default, send `"save_history": true`. If a
  client reached the API from another machine, start the server with an
  explicit host, and put authentication in front of it: the API has none.
- A REST server started with an invalid configuration answers `500` with the
  configuration error as `detail` instead of a bare `Internal Server Error`.
- The CLI is unchanged apart from one message: a target that does not exist
  is reported as `<path> does not exist` (exit code 1 as before).
- The analysis cache is kept (`analysis-cache-v32`).

### Known limitations

- `slop_detector.auth` is an experimental module the analyzer does not use;
  it needs PyJWT, which is not a declared dependency.
- The REST API allows any origin (CORS). Binding `127.0.0.1` keeps other
  machines out, not web pages open in a local browser.

---

## v3.10.1 — 2026-10-14

### Summary

v3.10.1 fixes results that were wrong for reasons unrelated to the analyzed
code, and runs that read as clean while measuring nothing. Each change is
listed in the [Changelog](../CHANGELOG.md#3101---2026-10-14).

### What moves when you upgrade

- **Fewer `god_function` and nesting findings.** Length counts logical lines
  (a multi-line literal or call is one line), and `try` / `with` wrappers are
  not nesting levels. On the 18-repository corpus: `god_function` -608,
  `nested_complexity` -471, `deep_nesting` -472, none added.
- **Files that were mis-scored are analyzed.** UTF-8 files with a byte order
  mark parse; a single JS/TS/Go file given on the command line is analyzed in
  its language instead of failing as Python.
- **Crashes fixed:** project scans of git repositories in folders with
  non-ASCII names, and HTML reports of projects.
- **Nothing measured is never a pass.** `scan_coverage.measurement_state`,
  `score_valid` and `reason` say whether the score measures anything; human
  reports show `NOT EVALUATED` / `N/A` and name files that could not be
  analyzed; `--fail-threshold` fails when every file failed.
- **Configuration errors stop the run** before analysis, with the file, key
  path and expected type. The check needs only the standard library (not
  pydantic), and a null value leaves its key at the default.

### Upgrade notes

- A config with a wrong-typed value (`complexity_threshold: "10"`,
  `hotspot_limit: true`), an unknown `topology_mode_above_ceiling`, or a
  `--config` / `SLOP_CONFIG` path that does not exist is now refused. Fix the
  value or path the message names.
- A pre-commit hook installed with `GitIntegration.install_pre_commit_hook`
  by an earlier version never worked (it called options the CLI does not
  have). Delete it and install again; the installer does not replace a hook
  it did not write.
- `SlopDetector.analyze_file` raises `UnsupportedLanguageError` for JS/TS and
  Go files; use `analyze_js_file`, `analyze_go_file` or `analyze_project`.
- The analysis cache is recomputed once (`analysis-cache-v32`).

---

## v3.10.0 — 2026-10-11

### Summary

v3.10.0 makes every score say what it looked at and what it came from, and
asks evidence of each finding. It comes from re-scanning three
private research codebases with 3.9.3 and from an 18-repository
precision study; each change was replayed on that corpus and its effect is
listed, per change, in the [Changelog](../CHANGELOG.md#3100---2026-10-11).

### What moves when you upgrade

- **Fewer findings without evidence.** Imports that are declared (Poetry,
  setup.py, setup.cfg, Pipfile, conda, nested requirements) or that are local
  packages next to a script are no longer `phantom_import`; placeholder
  findings respect declared interfaces and overridden hooks; clone clusters
  leave out protocol methods and per-class overrides; inflation counts claim
  words only. A bare `except: pass` is one finding, and `mutable_default_arg`
  is HIGH unless the function mutates or returns the default.
- **Scores move, mostly down**, for those reasons; static data modules no
  longer dilute a project's weighted score (jieba 0.09 -> 13.30), so a
  project dominated by data tables can move up.
- **Coverage is disclosed.** `scan_coverage` gains unanalyzed code files by
  extension, custom-rule exclusions, unevaluated tests, partially measured
  files and the checks a fallback analyzer could not run. A partially
  measured scan is not complete: a hard CI gate fails.
- **`--init`** keeps the default weights for every profile and never writes
  function exemptions.

### Upgrade notes

- The analysis cache is recomputed once (`analysis-cache-v30`).
- History migrates in place to schema v6; `--self-calibrate` (Calibration v2)
  ignores rows written before 3.10, so it reports `insufficient_data` until
  new comparable scans accumulate.
- `analyze_code_string(content)` no longer reads the working directory: an
  unresolvable import is listed in `unverified_imports` instead of reported.
  Pass `project_root=` to analyze the source as a file of a project.
- Cold scans are 2.6-3x faster (two private codebases: 11.1 s -> 4.3 s and
  33.1 s -> 10.9 s): one project walk, one AST walk per module.
- The npm wrapper is not on the npm registry; install it from the
  repository's `npm-wrapper/`.

---

## v3.9.3 — 2026-10-09

### Summary

v3.9.3 corrects what a cross-domain precision study of the published 3.9.2
found: two kinds of findings that were not there, a score given to files
with nothing to measure, a file-loss path in project scans, and two JS/TS
output contracts. The study ran 3.9.2 on 12 repositories outside this
project (mature libraries, ML research code, web/API, finance, numerical,
CLI, a TypeScript library and two agent repositories); the per-change
numbers are in the [Changelog](../CHANGELOG.md#393---2026-10-09).

### What Changed

- **`elif` is not nesting.** A flat `if/elif` chain was reported as deep
  nesting (depth 11 for eleven branches). `deep_nesting` and
  `nested_complexity` now count an `elif` as part of its `if`; complexity
  still counts each `elif`.
- **`@overload` is not a placeholder.** `@overload` / `@typing.overload`
  signatures no longer raise `ellipsis_placeholder`; other decorators still
  do not exempt an `...` body.
- **No code, no LDR.** A module with no executable code (empty, whitespace,
  comments, docstring only) is flagged `no_executable_code` and skips LDR and
  DDC instead of scoring 97.49; patterns still run on it.
- **Incomplete scans are visible.** A file whose analysis raises is listed in
  `scan_coverage.failed`, `scan_coverage.complete` is false, and a hard gate
  fails with "analysis incomplete" (soft and quarantine warn). The file is not
  scored.
- **One JS pass.** `--js` renders the project scan's JS/TS results; `--json
  --js` prints one JSON document. `scan_coverage.analysis_modes.javascript`
  says whether tree-sitter or the regex fallback was used.

### Regression Risk (v3.9.3)

| Change | Who notices | What to do |
|---|---|---|
| Fewer `deep_nesting` / `nested_complexity` / `ellipsis_placeholder` findings; lower scores | Baselines and trend charts | Re-baseline after upgrading |
| Remaining nesting findings report a smaller depth | Scripts that parse the message | Read the finding, not the number in its message |
| A hard gate can fail on an incomplete scan | CI on machines that run out of memory or file handles | Read `scan_coverage.failed`; fix the environment, or run soft mode |
| `--json --js` no longer prints the JS text block | Anyone who read that block from stdout | Read `js_file_results` from the JSON, or run without `--json` |
| New `scan_coverage` keys `failed`, `complete`, `analysis_modes` | Strict schema validators | The keys are additive |
| Cache `analysis-cache-v25` | First run after upgrade | It re-analyzes every file once |

### Verification

- 39 contract tests (24 of them failed on 3.9.2), 16 mutants killed, full
  suite on Python 3.8-3.12 in CI.
- Study corpus and the 9-codebase replay: every removed finding is an
  `elif`-only or `@overload` finding; no other finding changes; every file
  score equals the 3.9.2 score recomputed with only those changes; all 18
  replay exit codes unchanged.
- A private research codebase, frozen copy with predictions recorded
  before the change: 11 of 11 checks pass.

---

## v3.9.2 — 2026-10-09

### Summary

v3.9.2 makes one analysis result mean the same thing on every surface and
removes places where the score counted something twice or counted something
that is not logic. It also closes a write-safety gap in `--init` and turns
the legacy self-calibration into an advisory report. Every change was
measured before it was committed; the per-change numbers are in the
[Changelog](../CHANGELOG.md#392---2026-10-09). The
[Regression Risk](#regression-risk-v392) table lists what an existing user
can notice.

What the detector is has not changed: a static analyzer that reports
signals of code that looks finished but isn't, with the evidence for each
signal. It does not tell whether code was written by an AI.

### What Changed

- **One band set.** CLEAN <30, SUSPICIOUS 30-<50, INFLATED_SIGNAL 50-<70,
  CRITICAL_DEFICIT >=70 for files, projects, JS and Go
  (`slop_detector.diagnostic_bands`). `dependency_noise` and `parse_error`
  are flags beside the band, not statuses.
- **What counts as logic.** Docstrings count like comments in logic density
  and in `god_function`'s line count; a function made of calls is not empty.
- **No double counting.** A `deep_nesting` finding at the location of a
  `nested_complexity` finding adds no penalty (both are still reported).
- **Exact duplicates.** The same-file pattern and the cross-file report
  compare function bodies only (name, docstring, decorators and annotations
  excluded; operators and call targets kept) and share one size floor of 8
  semantic nodes, a precision-oriented value derived from the current
  dogfood corpus. Trivial bodies (`pass`, `raise NotImplementedError`) are no
  longer duplicates; renamed copies are found.
- **Import evidence.** A project scan resolves imports from the nearest
  project root and the scan root, so a service directory with its own
  `requirements.txt` no longer reports repository modules as phantom imports.
  Results follow the project's current dependency files and module layout,
  cached or not.
- **Determinism.** The same target in the same environment gives
  byte-identical output whatever the working directory, hash seed, Rust
  helper or cache state.
- **Self-calibration** prints an advisory report with a warning and writes
  nothing; `--apply-calibration` exits 2.
- **Configuration.** Documented keys that no code read
  (`patterns.severity_threshold`, `patterns.enabled`, `thresholds.inflation`,
  `thresholds.ddc`, `advanced.min_file_size`, `advanced.max_file_size`,
  `advanced.ml_detection`, the example config's `thresholds.bcr` /
  `weights.bcr`) are removed; a config that sets one loads, warns, and gives
  the same results.
- **`--init <path>`** reads and writes `<path>`; a missing path or a file is
  refused with exit 2.
- **CI gate output.** `--ci-mode` without `--ci-report` prints the normal
  report again; verdicts and exit codes are unchanged.
- Seven pattern classes that were never registered are removed, and four
  cross-language patterns fire only on proven built-in receivers.
- `--cross-file` adds candidate-only connection evidence
  (`structure_evidence.connections`); it changes no score.

### Regression Risk (v3.9.2)

| Change | Who notices | What to do |
|---|---|---|
| Project and JS/Go bands unified | Scripts or dashboards keyed on project `critical_deficit` at >=50, or JS `clean` <20 | Read the new band; set CI strictness with the gate thresholds |
| `dependency_noise` is a flag | Scripts matching `status == "dependency_noise"` | Read `flags` |
| `CrossFileReport.risk_score` removed | Scripts reading the cross-file "Risk Score" | Use the cycle, duplicate and hotspot lists |
| Scores move (LDR docstrings, god_function lines, nested dedupe, exact duplicates, import roots) | Baselines and trend charts | Re-baseline after upgrading; findings carry the evidence |
| `--apply-calibration` exits 2 and writes nothing | CI that applied calibrated weights | Set `weights` in `.slopconfig.yaml` by hand if needed |
| Unread configuration keys warn | Configs written by older `--init` runs | Remove the keys; results are the same either way |
| `--ci-mode` without `--ci-report` prints the report | Quiet CI logs | Add `--ci-report` for the gate report only |
| `--init <path>` writes into `<path>` | Anyone who relied on it writing into the cwd | Run `--init` without a path in the target directory |
| Cache `analysis-cache-v24` | First run after upgrade | It re-analyzes every file once |

### Verification

- Full suite on Python 3.8-3.12 in CI (1,154 passed per version at the
  release commit's parent).
- 9-codebase replay (`--json` and `--ci-mode hard --ci-report --json`): 18/18
  outputs byte-identical across a warm cache, another hash seed, and no Rust
  helper with another working directory; every score change of each step
  traced to its cause in the Changelog.

---

## v3.9.1 — 2026-10-03

### Summary

v3.9.1 is a checkpoint for the claim and path work done after v3.9.0 (four
code commits). It fixes how the detector decides what counts as a claim, what
counts as evidence for it, and what a file's path says about it, and it adds
one pattern. Scores move in both directions; each step was measured
separately on the same 9 codebases (1,887 files) so the movement can be
attributed. The [Regression Risk](#regression-risk) section lists what can
change for an existing user.

What the detector is: a static analyzer that reports signals of code that
looks finished but isn't, with the evidence for each signal. It does not tell
whether code was written by an AI, and structural evidence for a claim is not
proof that the claim is true.

### What Counts as a Claim

- Jargon counts only in comments and string literals. The same word in an
  import path, attribute path, or identifier is code: `import torch.distributed`,
  `nn.Embedding`, `config.distributed`, and `class Transformer` no longer count.
  Measured: jargon hits 1,332 -> 479; all 853 removed hits were in code (282
  import statements); an independent check found none inside a comment or
  string; 35 files got a lower deficit score, none higher, no status change.
- A license notice in a file's leading comments is not a claim. Leading
  comments are split into paragraphs at blank lines; a paragraph is legal when
  it has a strong legal marker (`SPDX-License-Identifier:`, `Copyright (c)`,
  `Licensed under the Apache License`, `General Public License`, and a few
  others) or directly continues one. The bare word "license" is not a marker.
  Measured: 119 hits removed, all in leading notices (110 Apache "distributed
  under the License", 9 GPL "This program is distributed"), no score change.
- Files are tokenized only once a jargon candidate is found (inflation CPU on
  1,884 parseable files: 68.4 s before, 75.5 s after; 86.9 s if every file
  were tokenized).

### What Counts as Evidence

- Jargon is justified only by structure: a justifying library counts where
  the code references a name imported from it (aliases included), plus cache
  decorators and `.vectorize`. A library named in a comment, a string, or an
  identifier no longer justifies, and `distributed` no longer justifies itself
  (it was both a jargon word and a justifier).
- Claim evidence has a state per requirement: `structural`, `weak` (only a
  keyword or a class name), `absent` (measured, not there), `unmeasured` (no
  collector at this scope). Each claim has a `support_level`; `is_justified`
  means structurally supported and never that the claim is true.
- Test evidence is measured only in test files. For a source file, unit and
  integration tests are `unmeasured` rather than missing. Complexity is never
  evidence.
- `--ci-claims-strict` treats unmeasured integration evidence as not covered.
  The gate and the Markdown report share one production-claim list. Review
  questions keep unmeasured evidence out of "lacks".
- Measured on top of the license-notice change: justified jargon hits
  134 -> 100, structurally supported claims 16 -> 9, 17 files with a changed
  deficit (15 higher, at most +11.45; 2 lower), no status change, no
  `--ci-claims-strict` verdict change.
- Found while measuring: without the license-notice change, the evidence
  change moved 4 files up a status band, all because of the Apache notice line
  that `distributed` self-justification had been hiding. Fixing one defect
  exposed the one it was masking; the two are measured as separate steps.

### What a Path Says About a File

- Test identity (test file, unit / integration / e2e), test corpus, and
  default exclusions are decided once, relative to a root
  (`slop_detector.path_facts`), and used by scan exclusion, file role,
  framework masking, claim evidence, and the Markdown/text test summary. The
  root is the scan root for a project scan and the nearest project marker for
  a single file; without one only the file name counts.
- Fixed: a project checked out under a directory such as `build` or `dist`
  was analyzed as 0 files with no error.
- `SlopDetector.analyze_file` takes an optional `root`; the analysis cache key
  includes the path facts.
- Measured in project-scan and single-file mode: no score, status, pattern,
  masking, or `--ci-claims-strict` verdict change. Report-only changes: in
  unsloth, 4 helper files under `tests/utils/` now count as unit-test evidence
  and one `test_e2e_*.py` file counts as e2e; the test summary drops 3 LMCache
  source files named `check_mode_test_*.py` and 30 unstructured files that
  only had `test_` in a directory name.

### Added

- `phantom_member` (HIGH): an import names a module or attribute that an
  installed package does not define (`from json import parse`). Imports whose
  existence cannot be shown statically are listed as `unverified_imports`
  (`evidence_state: "unknown"`, never scored). On 10 codebases (1,959 files):
  3 findings; the first version reported 26, of which 23 were namespace-package
  portions and version fallbacks, now unknown or skipped. Cost: about 6 to 8
  percent of analysis CPU time with a cold cache.

### Regression Risk

| Change | What can move | Verified by | Not verified |
|---|---|---|---|
| Jargon only in comments and strings | Lower inflation and deficit where jargon words appear in code | 9 codebases (above); independent check of removed hits | One-line docstrings are still not scanned |
| Leading license notices | Fewer jargon hits in files with a license header | 119 removed hits, all in leading notices | License text after code or in a docstring still counts |
| Structural-only justification | Higher inflation and deficit where jargon was justified only by text | 9 codebases: 17 files, no status change | — |
| Claim evidence states | JSON: `found_evidence` holds structural evidence only and `missing_evidence` absent evidence only; new `support_level`, `weak_evidence`, `unmeasured_evidence`; fewer `is_justified` claims | Failing controls first, then mutations (13 of 14 killed, 1 equivalent) | The VS Code extension was not checked against the new fields |
| `--ci-claims-strict` | No verdict change measured; unmeasured integration evidence fails | Preservation control | — |
| Path facts | Projects under `build/`, `dist/`, ... are scanned; an outer `tests/` no longer makes source files test files; `test/`, `__tests__/`, and `conftest.py` are test files for every consumer; the `it_` file-name hint is gone | No score or status change on 9 codebases, both root modes; 13 of 13 mutations killed | JS and Go analyzers keep their own path rules |
| `analyze_file(root=)` and cache key | One file analyzed under two roots is cached separately | Cache control | — |
| `phantom_member` | New HIGH findings | 10 codebases: 3 findings | Status movement was not measured as band moves |
| Analysis cache `analysis-cache-v16` | The first run after upgrading re-analyzes every file | Cache-version controls | — |
| VS Code extension | Not released; stays 3.8.9 against core 3.9.1 | — | The extension was not run against v3.9.1 output |

### Validation

- Local suite on the release tree: `825 passed, 4 skipped` (Python 3.14).
- CI on `921af85` (the last code commit) passes: Python 3.8 to 3.12, Black
  24.8.0, Ruff, MyPy, self scan, Docker build, and the quality gate. Local self
  scan: weighted deficit 5.78.
- Each step was written as failing controls first and checked against
  deliberate mutations of the implementation; the per-step 9-codebase
  measurements compare exported trees of the previous commit with the change.

### What This Release Does Not Claim

- Scores and statuses are not yet consistent across surfaces. Known and next:
  `--ci-mode` re-judges raw metrics with its own thresholds and ignores
  role-based metric skips (5 of 1,884 files on the 9 codebases are `clean` but
  fail the hard gate); any `@dataclass` in a file turns off its inflation
  score; a file that fails to parse weighs 0 in the project score; the
  `dependency_noise` status can hide a high deficit; file, project, JS, and Go
  use different status bands.
- Logic density counts docstring lines as logic.
- One-line docstrings are not scanned for claims.
- Most claim-evidence collectors still read text and therefore report `weak`
  at best; structural support is not proof that a claim is true.
- The tool does not detect whether code was written by an AI.
- It does not detect disconnected implementations (handlers or pipelines that
  are defined but never called or registered). `dead_code` covers only
  statements after `return`, `raise`, `break`, or `continue`.
- ML scoring is unchanged: an optional secondary signal, off by default.

---

## v3.9.0 — 2026-10-03

### Summary

v3.9.0 is a checkpoint. It bundles the changes accumulated since v3.8.9 (34
commits) into one version so that their regression risk is visible in one
place and can be verified before further detector work builds on it. The
[Regression Risk](#regression-risk-1) section lists, for each change, what can
move for an existing user, how it was verified, and what is not verified.

The changes close a security hole, make import evidence follow Python's own
resolution rules, and remove places where the tool, or code in this
repository, reported work it did not do. Several fixes were found by running
the detector on itself.

### Security

- A scan no longer reads a model from the working directory. Before, any scan
  without an explicit model path unpickled `models/slop_classifier.pkl` from the
  current directory, so scanning inside an untrusted repository could run code
  from that file, even with `--read-only`. Now no model is read unless a path is
  given, and only validated `.json` models are read; nothing is unpickled.

### Added

- `scan --read-only`: a scan that leaves no change in the analyzed project and
  creates or modifies none of the detector's own state (history, impact,
  telemetry, analysis cache). Write-capable options are refused.
- Import graph structure evidence (`structure_evidence`): import-resolution
  coverage, unchecked imports, circular groups, dependency hubs and load, and
  change reach, every row classified as `finding`, `context`, or `unknown`, with
  `score_effect: "none"`. See [IMPORT_GRAPH.md](IMPORT_GRAPH.md).

### Fixed

**Detection**
- `async def` stubs (`pass`, `...`, `raise NotImplementedError`, `return None`,
  `return <constant>`) get the same findings as `def` stubs, with the same
  exemptions.
- Import resolution follows CPython's rules for `src/` layouts, relative and
  dotted imports, `from pkg import name`, and namespace packages, so
  `phantom_import` stops firing on working namespace imports, and the import
  graph of a `src/`-layout project is no longer nearly empty (1 edge before, 285
  after, on this repository).
- `import_cycles` is the same under every `PYTHONHASHSEED`.

**Controls**
- `--patterns-only` and `--disable` take effect (both were parsed and ignored).
- The `slop-detector-patterns` pre-commit hook works when more than one file
  changes.

**Honest surfaces**
- `POST /webhook/github` and `GET /status/project/{project_id}` answer
  `501 Not Implemented`. The webhook used to answer "accepted" and schedule a
  task whose body was `pass`.
- The package docstring and Docker label no longer say "Production-ready"; the
  project is Beta.
- ML evaluation is split before fitting and leave-one-repository-out, and its
  report states that the figures are agreement with the detector's own
  rule-based labels.

### Behaviour Changes

- No ML model is loaded by default (`ml_scoring.status = "disabled"`); pass a
  JSON model with `SlopDetector(model_path=...)`. `.pkl` models are refused.
- Async code, `src/`-layout projects, and `--patterns-only` runs can score
  differently than with v3.8.9. See the [Changelog](../CHANGELOG.md) for the
  full list.

### Regression Risk

What can change for an existing user, how it was verified, and what was not.

| Change | What can move | Verified by | Not verified |
|---|---|---|---|
| Import resolution (`src/` layouts, namespace packages, relative and dotted imports) | New `import_cycle` / `layer_boundary_violation` findings; `sweep boundary-violations` can return `verdict: fail` on unchanged code; fewer `phantom_import` findings on namespace packages | Controls per resolution rule, written to fail first; differential checks against `networkx`; this repository's graph went from 1 edge to 285 | Imports made at run time (`importlib`, `sys.path` edits, plugins) are not modeled; undeclared monorepo roots stay `conditional` |
| No default ML model | `ml_scoring.status` becomes `disabled` and `ml_score` disappears where `models/slop_classifier.pkl` used to be picked up from the working directory; `.pkl` models are refused | A planted pickle creates no file on scan (it did before); no-model, invalid-model, and valid-model paths each tested | No user-trained JSON models exist yet; the sklearn training tool still writes `.pkl` |
| ML feature extraction unified | ML probabilities for an explicitly given model differ from the old runtime (which scaled features differently from training) | Matches the original training extractor on 103 real file results and 3,000 random cases; tracked model predictions unchanged (max difference 0.0) | The ML figures are agreement with the detector's own labels, not accuracy |
| `async def` placeholder parity | Higher `deficit_score` and new findings in async code with stub bodies | Every placeholder body tested as `def` and `async def` twins; every exemption checked against a flagged non-exempt twin; this repository gained exactly 2 findings, both real stubs | Placeholder bodies beyond the eight tested forms rely on the shared sync logic |
| `--patterns-only` / `--disable` take effect | Pipelines that pass these flags get different scores; a misspelled ID (including the three wrong IDs the README listed before this release) now exits 2 | Fixture with signal on every metric axis; cache-key test; unknown-ID test | Only `scan` takes these flags; `review`, `sweep`, and MCP use `patterns.disabled` in `.slopconfig.yaml` |
| Pre-commit hook entry `python -m slop_detector.precommit` | The patterns hook now scans each changed file (it failed with more than one); about 0.13 s per extra file (10 files: 2.46 s, one project scan of the same files: 1.12 s) | The shipped hook's exact entry and args run on two files | Not run under the `pre-commit` tool itself |
| API routes `POST /webhook/github`, `GET /status/project/{id}` | Answer `501`; `api.models.ProjectStatus` is removed | Route tests (skipped in CI, which has no FastAPI; run locally) | Clients of these routes were not surveyed |
| `import_cycles` order | Order and rotation of cycles change once (now stable) | Same output under six hash seeds; same cycle sets as the old code on four trees | — |
| Analysis cache `analysis-cache-v12` | The first run after upgrading re-analyzes every file | Cache-version test | — |
| VS Code extension | Not released; stays 3.8.9 against core 3.9.0 | — | The extension was not run against v3.9.0 output |

### Validation

- CI on the release commit (`de2384e`): Python 3.8 to 3.12 each
  `678 passed, 8 skipped`; Black 24.8.0, Ruff, MyPy (104 source files), self
  scan (weighted deficit 6.56), Docker build, and the quality gate pass.
  Coverage measured 87% (3.8) and 88% (3.9 to 3.12); publication to Codecov
  was rate-limited (HTTP 429) and is not part of this evidence.
- Each fix was written as failing controls first and checked against
  deliberate mutations of the implementation.

### What This Release Does Not Claim

- It does not yet detect invented names inside real packages
  (`from json import InventedThing`); only nonexistent top-level packages are
  reported.
- Evidence for capability claims ("scalable", "production-ready") is still
  keyword- and complexity-based and can be gamed.
- The ML figures (random holdout 0.8535, leave-one-repository-out 0.7972) are
  agreement with the detector's own `deficit_score >= 25` labels, not
  slop-detection accuracy. ML scoring is an optional secondary signal and off
  by default.
- The VS Code extension is not part of this release and stays at 3.8.9.

---

## v3.8.9 — 2026-08-22

### Summary

v3.8.9 is a trust-and-measurement release. It does not claim that the
deterministic structural-risk score is independently validated. Instead, it
makes scan scope, independent findings, unavailable capabilities, and
false-positive boundaries visible to the reviewer.

### Changed

**Report evidence**
- Project JSON, text, Markdown, and Rich reports now disclose finding totals,
  severity counts, scan coverage, and ML capability state.
- `overall_status=clean` remains a weighted deficit classification. It is not
  a claim that no independent findings were emitted or that every language was
  analyzed.
- Excluded supported files retain exact totals and reason counts; detailed path
  evidence is bounded to 200 entries. Known unsupported source types are
  disclosed separately.

**Strictness and discovery**
- `--include-tests` opts into only built-in test exclusions.
- Rust discovery emits root-relative paths and is checked against Python
  discovery before it is trusted.
- Clone and placeholder rules are constrained by a labeled strictness corpus,
  preserving true copied-code detection while avoiding covered intentional
  comparator, factory, Protocol, and context-manager patterns.

**Capability and calibration boundaries**
- Incompatible ML model artifacts now surface as `ml_scoring=unavailable` with
  schema evidence. The deterministic core continues without treating ML as an
  active capability.
- Self-calibration remains local to repository history. Its milestone-based
  update of an existing config is operational adaptation, not external
  validation or a governance-control claim.

### Validation

- AI-SLOP-Detector: `472 passed`, Black, mypy, Rust fmt/test, and output
  contract checks.
- CuraFrame dogfooding: `186 passed in 17.02s` in an isolated environment;
  target-side FastAPI deprecation warnings remain visible as target warnings.

### What This Release Does Not Claim

- No aggregate accuracy, success-rate, or external-validation claim is made
  from the CuraFrame audit subset.
- The bundled ML artifact was not retrained in this release.
- Low weighted deficit does not replace runtime tests, human review, or
  independent validation.

---

## v3.8.8 — 2026-07-10

### Summary

This release is an operational follow-through on the 3.8.7 false-positive
reduction pass. It does not change the detector's core scoring model. Instead
it tightens packaging metadata and fixes the VS Code extension's workflow so
the UI reflects the current backend contract more faithfully.

### Changed

**Packaging metadata**
- `pyproject.toml` now uses SPDX string form for the license field
- deprecated MIT license classifier was removed to align with current
  setuptools guidance

**VS Code extension workflow**
- `Refresh Issues` now performs a real workspace re-scan instead of only
  repainting the tree view
- workspace re-analysis now replaces stale in-memory file results, so removed
  or renamed files do not linger in the sidebar
- workspace issue selection now opens the exact file path rather than matching
  by basename only
- command/view activation now wakes the extension reliably from the Command
  Palette and sidebar before a supported editor is open

### Fixed

**VS Code Quick Fix application**
- `ignore` suggestions now write directly into `.slopconfig.yaml`
- `phantom_import_allowlist` suggestions now write directly into
  `.slopconfig.yaml`
- duplicate-entry protection prevents repeated writes of the same file/module

### Validation

- `python -m black --check src/ tests/`
- `python -m ruff check src/ tests/`
- `python -m mypy src`
- `npm run check` (in `vscode-extension`)
- `npm run package` (in `vscode-extension`)

---

## v3.8.7 — 2026-07-10

### Summary

This release is a focused false-positive reduction pass driven by cross-domain
dogfooding and then verified against the detector's own repository. The work
 narrows several boundary conditions where structurally valid code was being
 misread as slop: TSX render trees vs callback hell, vocabulary tables vs
 jargon inflation, runtime imports vs `TYPE_CHECKING`, monorepo package roots
 vs phantom imports, and tiny helper docstrings vs inflation.

### Changed

**Default ignore boundary**
- `.claude/**` is now ignored by default so agent worktree snapshots do not
  count as project code.

**Metric semantics**
- DDC now computes runtime usage ratio from runtime-visible imports only.
- Inflation now skips standalone quoted literals in list/table data.
- Docstring inflation ignores trivial one-line helper + one-line docstring
  pairs.
- `nested_complexity` now requires both dimensions to exceed, not merely meet,
  the configured thresholds.

**JS/TS fallback analysis**
- regex-mode callback-hell inference now counts structural control-flow and
  function blocks instead of raw braces
- AST depth ignores object / array literals when computing nesting
- React / TSX render trees no longer trip callback-hell just because they
  contain JSX or style-object braces

### Fixed

**Phantom import detection**
- first-level monorepo package roots are now scanned during local package
  discovery
- dependency/import aliases such as `grpcio -> grpc` and `pyyaml -> yaml` are
  now treated as satisfied

**Clone detection**
- clone grouping now requires a maximal mutual-similarity clique plus a
  size-ratio cap
- property accessor clusters are exempted from clone warnings

**Self-dogfood result**
- self-scan deficit files improved from `8` to `3`
- self-scan weighted deficit score improved from `9.3892` to `6.4186`
- removed hotspot set includes:
  - `analysis/cross_file.py`
  - `ml/pipeline.py`
  - `ignore_handler.py`
  - `patterns/python_clones.py`
  - `scripts/self_calibration_helper.py`

### Validation

- `python -m pytest tests/test_docstring_inflation.py tests/test_patterns/test_patterns.py tests/test_fp_reduction.py tests/test_js_analyzer.py tests/test_ddc.py tests/test_inflation.py tests/test_core.py -q`
- `python -m slop_detector.cli scan . --project --json` (this repository)
- `python -m slop_detector.cli scan <another local project> --json`

---

## v3.8.6 — 2026-06-15

### Summary

This release stabilizes the analyzer after the 3.8.5 output and workflow work.
The focus is stricter duplicate detection, tighter cleanup-family semantics,
coherent wording across code/output/docs, and reducing the `operations.py`
bottleneck by splitting it into focused helper modules.

### Added

**Stricter duplicate coverage**
- same-file exact duplicates now surface in cleanup output as
  `same_file_exact_duplicate`
- four-function near-identical clone clusters no longer evade detection due to
  the previous minimum-function mismatch

### Changed

**Cleanup semantics**
- `sweep dead-code` now requires real dead-code evidence rather than generic
  high-deficit files

**Code structure**
- `operations.py` split into:
  - `operations_payloads.py`
  - `operations_cleanup.py`
  - `operations_architecture.py`
- existing `operations_manifest.py` and `operations_render.py` remain in place
- `slop_detector.operations` remains as the compatibility façade for callers
  and tests

**Coherence cleanup**
- clone wording now matches across code, renderers, cleanup payloads, and docs
- Claude Code skill docs now reflect the canonical `scan / review / pulse /
  sweep / explain / verify-governance / mcp` workflow instead of the historical
  `/slop*` framing

### Validation

- `python -m pytest tests/test_operations_commands.py tests/test_cli.py -q -W error::ResourceWarning`
- `python -m pytest tests/test_core.py -k "exact_duplicate_pair or tiny_duplicate_wrappers or stub_density_detects_four_function_clone_cluster" -q -W error::ResourceWarning`
- `python -m pytest tests/test_fp_reduction.py -k "clone_cluster or dispatcher or abstractmethod or router" -q -W error::ResourceWarning`
- `python -m ruff check src/slop_detector/operations.py src/slop_detector/operations_architecture.py src/slop_detector/operations_cleanup.py src/slop_detector/operations_payloads.py src/slop_detector/metrics/stub_density.py tests/test_operations_commands.py tests/test_cli.py tests/test_core.py`
- `python -m black --check src/slop_detector/operations.py src/slop_detector/operations_architecture.py src/slop_detector/operations_cleanup.py src/slop_detector/operations_payloads.py src/slop_detector/metrics/stub_density.py tests/test_core.py`

---

## v3.8.2 — 2026-06-05

### Summary

This release extends AI-SLOP Detector from a stronger review surface into a
safer onboarding and adoption surface. `--init` can now run a bounded second
stage of repository signal collection, the npm wrapper graduates into a typed
and programmatic Node transport surface, and local impact plus default-off
telemetry make repeated use observable without entering the scoring path.

### Added

**Adaptive `--init`**
- `--adaptive-init` adds a second-stage repository signal scan on top of the
  baseline `.slopconfig.yaml` generator.
- `--init-preview` prints suggestions without writing config.
- `--apply-init-suggestions` opt-in merges bounded suggestions into a new or
  existing `.slopconfig.yaml`.
- adaptive signal collection now gathers:
  - manifest presence
  - language counts
  - noise directories
  - Python complexity candidates
  - architecture layout markers
  - cleanup markers

**NPM thin wrapper**
- dedicated `npm-wrapper/` package for Node-first distribution
- `bin/ai-slop-detector.js` launcher
- version-pinned TypeScript contract exports at `ai-slop-detector/types`
- package-root Node API:
  - `scanProject`
  - `reviewChanges`
  - `computeHealth`
  - `runCleanupFamily`
- agent workflow guide for JSON-first review and MCP-assisted usage

**Local impact and opt-in telemetry**
- local impact commands:
  - `slop-detector impact enable`
  - `slop-detector impact`
  - `slop-detector impact disable`
- telemetry commands:
  - `slop-detector telemetry status`
  - `slop-detector telemetry enable`
  - `slop-detector telemetry disable`
  - `slop-detector telemetry inspect --example`
- `AI_SLOP_DETECTOR_TELEMETRY=inspect` prints a real payload without queueing
  or sending it

### Changed

- adaptive suggestions stay conservative and evidence-backed
- existing-config init stays idempotent by default
- npm wrapper docs now state clearly that Node is a transport surface over the
  Python core
- impact and telemetry remain outside the deterministic scoring path

### Validation

- `python -m pytest tests/test_domain_init.py tests/test_cli.py tests/test_impact_telemetry.py -q -W error::ResourceWarning`
- `node --test npm-wrapper/tests/runtime.test.js npm-wrapper/tests/api.test.js`
- `npm pack --dry-run` in `npm-wrapper/`

---

## v3.8.1 — 2026-06-04

### Summary

This follow-through release extends the canonical CLI surface with
stronger operational semantics rather than new verbs: cleanup families now act
like ranked action plans, dependency hygiene now reads project manifests, and
boundary review can opt into layered architecture rules.

### Added

**Cleanup confidence planning**
- cleanup-family `issues[]` entries can now include:
  - `confidence`
  - `action_class`
  - `evidence`
- ranking reuses existing deficit, churn, coverage, and local cleanup evidence
  instead of inventing a detached second model.

**Manifest hygiene**
- `unused-deps` now emits project-level findings for:
  - `manifest_unused_dependency`
  - `undeclared_import`
- both `pyproject.toml` and `package.json` are now first-class cleanup inputs.

**Opt-in layered architecture review**
- `boundary-violations` remains cycle-only by default.
- `.slopconfig.yaml` can enable `architecture.preset: layered` for rule-based
  boundary checks such as allowed `api -> domain` and forbidden
  `domain -> data`.

### Validation

- `python -m pytest tests/test_operations_commands.py tests/test_cli.py -q -W error::ResourceWarning`
- `python -m black --check src/slop_detector/operations.py src/slop_detector/config.py src/slop_detector/analysis/cross_file.py src/slop_detector/cli.py tests/test_operations_commands.py`
- `python -m ruff check src/slop_detector/operations.py src/slop_detector/config.py src/slop_detector/analysis/cross_file.py src/slop_detector/cli.py tests/test_operations_commands.py`

---

## v3.8.0 — 2026-06-04

### Summary

This release normalizes the public CLI into a small canonical command surface
and fixes a dogfood crash in hotspot prioritization that affected `health` and
`audit` when coverage overlays encountered non-list AST bodies.

### Added

**Canonical CLI**
- `scan` is the stable analysis entry point.
- `review` is the stable changed-code review entry point.
- `pulse` is the stable repository-health entry point.
- `sweep <family>` is the stable cleanup-family entry point.

### Fixed

**Dogfood stability**
- `prioritization.py` now skips AST nodes whose `body` is not a list while
  estimating executable lines for coverage overlays.
- Self-analysis through `pulse` / `review` no longer crashes on lambda-based
  expression bodies.

### Validation

- `python -m pytest tests/test_cli.py tests/test_prioritization.py tests/test_operations_commands.py -q -W error::ResourceWarning`
- `python -m black --check src/slop_detector/cli.py src/slop_detector/prioritization.py tests/test_cli.py tests/test_prioritization.py`
- `python -m ruff check src/slop_detector/cli.py src/slop_detector/prioritization.py tests/test_cli.py tests/test_prioritization.py`

---

## v3.7.9 — 2026-06-04

### Summary

This release adds a fail-closed governance verification gate and moves the
mathematical model boundary into formal docs so scoring math stays separate
from enforcement policy.

### Added

**Governance verification**
- `slop-detector verify-governance` recomputes the canonical
  `.cr-ep/governance_record.json` hash and exits non-zero on tamper.
- The command also fails closed when the record violates governance policy,
  such as `halt_count > 0` or `trust_tier == "UNTRUSTED"`.

**Formal documentation**
- `docs/MATH_MODELS.md` now documents the snapshot audit boundary for the
  scoring model.
- `docs/GOVERNANCE.md` explains the record contract and the enforcement gate.

### Validation

- `python -m pytest tests/test_verify_governance.py tests/test_governance_session.py -q -W error::ResourceWarning`
- `python -m black --check src/slop_detector/cli_commands.py tests/test_verify_governance.py`
- `python -m ruff check src/slop_detector/cli_commands.py tests/test_verify_governance.py`

---

## v3.7.8 — 2026-06-04

### Summary

This release integrates the full P0-P4 sovereign upgrade path: structural
scaling, inline suppression, repeated-run caching, churn/coverage hotspot
prioritization, and an agent-native API surface. It also preserves the earlier
cross-language aggregation and ML reproducibility fixes.

### Fixed

**Project aggregation across Python + JS/TS + Go**
- `core.py`: project summaries now aggregate all supported language analyzers
  before computing totals and overall status.
- JS-only or Go-only projects no longer return the empty-project `clean` result.
- Status normalization now explicitly handles Python enum values and JS/Go string
  statuses through one helper boundary.

**Ignore matching parity**
- `core.py`: `_should_ignore()` now supports repo-relative matching when the scan
  begins from an absolute project root.
- Patterns like `tests/**`, `**/*.generated.py`, and `src/**/*.generated.py` are
  now regression-covered and consistent across Python, JS/TS, and Go project scans.

**Metric consistency**
- `core.py`: `avg_ddc` denominator corrected so Python-derived DDC averages are not
  diluted by JS/Go file counts.

**ML pipeline**
- `ml/pipeline.py`: synthetic `TrainingSample` objects retain their generated code.
- `_build_dataset()` consumes preserved sample source instead of silently generating
  fresh code at feature-extraction time.
- Training reports now reflect usable feature rows.
- One-class datasets now fail fast with a clear `ValueError`.

### Validation

- `python -m pytest tests/test_core.py -k "should_ignore or analyze_project_repo_relative_ignore_patterns or analyze_project_includes_non_python_results_in_aggregate or analyze_project_js_only_is_not_reported_as_empty_clean" -q`
- `python -m pytest tests/test_core.py tests/test_js_analyzer.py tests/test_go_analyzer.py tests/test_ml_pipeline.py -q`

**Sovereign upgrade integration**
- `core.py`: exact structural coherence now falls back to a deterministic
  approximation above the configured ceiling.
- `core.py`: inline comment suppression is parsed and recorded in a suppression
  ledger, and suppression overuse is visible in project output.
- `analysis_cache.py`: repeated Python-file analyses can be reused safely via
  a SQLite-backed cache keyed by file metadata and config fingerprint.
- `prioritization.py`: project scans now rank "fix first" hotspots by deficit,
  churn, and coverage gap.
- `api/server.py`: agent-native `/agent/schema`, `/agent/file`, and
  `/agent/project` endpoints now provide structured responses for tools.

### Tag

- Latest stable tag: `v3.8.9`
- Previous stable tag: `v3.8.8`

## v3.7.4 — 2026-05-19

### Fixed

**6 false-positive sources patched**

#### Bug 1 — `ellipsis_placeholder`: `@abstractmethod` guard missing

`EllipsisPlaceholderPattern` lacked the `_has_abstractmethod()` guard present in
`PassPlaceholderPattern` and `NotImplementedPattern`. Abstract interface stubs
(`def method(self) -> None: ...`) were incorrectly flagged.

Fix: early return when `_has_abstractmethod(node)` is true.

#### Bug 2 — `interface_only_class`: abstract methods counted as placeholders

`_count_placeholder_methods` did not exclude `@abstractmethod` decorated methods.
A pure ABC with all abstract methods would reach the 50% threshold and fire.

Fix: `if _has_abstractmethod(method): continue` added to the count loop.

#### Bug 3 — `return_none_placeholder`: Optional return type not checked

`return None` is the correct implementation when a function is annotated
`-> Optional[T]` or `-> T | None` (Null Object pattern). The pattern had no
annotation check.

Fix: `_has_optional_return()` helper added; checked before flagging. Also adds
missing `@abstractmethod` guard to this pattern.

#### Bug 4 — `function_clone_cluster`: ABC abstract stubs create spurious CRITICAL cluster

`calculate_stub_density` fed all functions (including `@abstractmethod` stubs) to
`_find_largest_clone_group`. All abstract stubs are structurally identical
(single `...` or `pass` body), so any ABC with ≥6 abstract methods produced a
`CRITICAL` clone cluster regardless of the concrete implementations.

Fix: `non_abstract = [f for f in all_funcs if not _has_abstractmethod_fn(f)]`
applied before `_find_largest_clone_group`.

#### Bug 5 — `phantom_import`: extras specifier not explicitly stripped

PEP-508 extras (`psycopg[binary]`) were split by the existing regex, but the
intent was implicit and the behavior on edge inputs was undocumented.

Fix: explicit `_EXTRAS_RE = re.compile(r"\[.*?\]")` applied in `_add_dep_names`
before the version-specifier split, with inline documentation of the invariant.

#### Bug 6 — `function_clone_cluster`: FastAPI route handlers falsely flagged

FastAPI `APIRouter` files contain multiple route handler functions that share an
identical structural pattern (try/except + HTTPException). The existing dispatcher
signals (dict dispatch table, naming prefix) did not cover this case.

Fix: Signal 3 added to `_is_dispatcher_pattern` — if the file contains a
module-level `app` or `router` assignment, the file is exempt from clone flagging.

### Impact

Before patch (example `storage.py`): deficit 48.3 | After: ~5 (clean)
Before patch (example `auth.py`): deficit 59.7 | After: ~30 (suspicious but not inflated)

### Tests

324 passing (6 new regression tests in `tests/test_fp_reduction.py`).

---

## v3.7.3 — 2026-05-04

### Fixed

**Package import stability**
- `config.py`: pydantic imports and schema class definitions moved inside
  `try/except ImportError`. When pydantic is absent `_validate_yaml_config()`
  returns immediately — package imports cleanly in stripped environments (e.g.
  bare `pip install ai-slop-detector` before deps fully resolve). Validation
  activates automatically once pydantic is present.
- `tests/test_api_models.py`: guard changed from `importorskip("pydantic")` to
  `importorskip("fastapi")`. Pydantic moved to base deps in v3.7.2, so the old
  guard no longer skipped the file — causing a collection error when `fastapi`
  (the actual `[api]` optional dep) was absent.

**CI**
- `ci.yml` (Docker job): Docker Hub login uses `continue-on-error: true`; push
  step fires only when `steps.docker_login.outcome == 'success'` — missing
  `DOCKER_USERNAME`/`DOCKER_TOKEN` secrets no longer fail the build.
- `ci-gate-fixed.yml`: install pinned to `"ai-slop-detector>=3.7.3"` to prevent
  the self-referential quality gate from resolving to the broken v3.7.2 PyPI
  package.

---

## v3.7.2 — 2026-05-04

### Added

**Core — three-layer data boundary validation**

Layer 1 — Config boundary (`config.py`):
- `_validate_yaml_config()` validates critical sections of `.slopconfig.yaml`
  before merging into `DEFAULT_CONFIG` — pydantic v2 schemas `_WeightsSchema`
  (each weight `[0.0, 1.0]`), `_DomainOverrideSchema` (string pattern, int
  thresholds `≥ 1`), `_GodFunctionSchema`. Raises `ValueError` with exact field
  path at load time — bad config (e.g. `weights.ldr: "hello"`) is caught before
  it can reach the GQG formula.
- Pydantic v2 (`>=2.5.0`) promoted to base dependency.

Layer 2 — Computed metric results (`models.py`):
- `LDRResult.__post_init__`: clamps `ldr_score` to `[0, 1]` with `WARNING` log
  — protects `log(max(1e-4, ldr))` in GQG scorer from out-of-range inputs.
- `InflationResult.__post_init__`: clamps `inflation_score` to `[0, ∞)` —
  prevents negative score artefacts from radon edge cases.
- `DDCResult.__post_init__`: clamps `usage_ratio` to `[0, 1]` with `WARNING`
  log — prevents positive GQG distortion from ratio > 1 edge cases.

Layer 3 — History DB insertion (`history.py`):
- `HistoryEntry.__post_init__` clamps all six numeric fields before SQLite
  write: `deficit_score ≥ 0`, `ldr_score / ddc_usage_ratio ∈ [0, 1]`,
  `inflation_score ≥ 0`, `n_critical_patterns / pattern_count ≥ 0`.
- `fired_rules` validated as parseable JSON at write time — malformed strings
  raised `ValueError` immediately instead of silently returning `None` on the
  next self-calibration read (which would drop all FP candidate events for
  that file).

**VS Code Extension v3.7.2**
- `schema.ts` (new, 185 L): `ISlopReport`, `ILdrResult`, `IInflationResult`,
  `IDdcResult`, `ISlopPattern` TypeScript interfaces; `ParseResult<T>`
  discriminated union (`ok / error`, never throws); `parseSlopReport(data:
  unknown)` — handwritten type predicate guards, `status` enum membership,
  `ldr.ldr_score` numeric, `pattern_issues[i]` shape. Zero new npm deps.
- `analyzer.ts`: `runSlopDetector()` return type narrowed `any →
  Promise<ISlopReport>`; `parseSlopReport()` applied after `extractJson()`;
  schema mismatch throws with exact `field / expected / got` path and
  version-hint message.

**Docs**
- `docs/SCHEMA_VALIDATION.md` (new): four-layer validation reference —
  Layer 1 config, Layer 2 metric results, Layer 3 history DB, Layer 4 VS Code
  boundary — with tables, rationale, self-calibration interaction pipeline, and extension guide.
- `docs/SELF_CALIBRATION_LEGACY_NOTES.md §5`: "Three Runtime Schema Guards" section added.
- `docs/ARCHITECTURE.md`: Data Boundary Validation section added.

---

## v3.7.1 — 2026-05-03

### Fixed

**Pattern accuracy**
- `patterns/python_lint.py` — `LintEscapePattern.check()` now skips lines
  inside string/docstring literals. `# noqa:` text embedded in docstrings was
  incorrectly flagged as a live lint suppression; fix uses
  `_string_literal_lines()` to collect `ast.Constant[str]` line ranges.

**Code quality (self-scan audit — avg_deficit 13.85 → 9.80)**
- `cli_commands.py L215`: `except OSError: pass` in `detect_domain()` replaced
  with debug-level log.
- `cli_commands.py L380`: `except Exception: pass` in
  `_check_calibration_hint()` replaced with debug-level log.
- `scripts/global_injector.py`: Patch 1 (`DEFAULT_CONFIG["weights"]` rewrite)
  removed — dogfooding values belong only in `DOMAIN_PROFILES["general"]`.

**Documentation accuracy**
- `docs/SELF_CALIBRATION_LEGACY_NOTES.md §3.1`: GQG formula updated with `max(1e-4, ...)`
  clamp guards (matching `core.py` implementation).
- `docs/SELF_CALIBRATION_LEGACY_NOTES.md §4.3`: `ddc` "Before" corrected to `0.20²` with
  footnote (pre-3.7.0 historical value was `0.30`).
- `docs/CLAUDE_CODE_SKILL.md`: loop label corrected in 4 locations; Quality
  Loop updated to 7 numbered steps.

### Changed

**`.slopconfig.yaml`** — domain_overrides expanded for justified structural
complexity in `detect_domain`, `_collect_imports`, `_analyze_regex`,
`_run_self_calibration`, `_check_calibration_hint`.

**Claude Code Skill — v3.7.1 workflow**
- 3-Phase Pipeline: Triage → Deep-Dive (Confidence Routing) → Action Plan.
- `/slop-delta` new command: before/after delta table, regression detection.

**VS Code Extension v3.7.1**
- 855-line monolith split into 8 focused modules.
- `SlopCodeActionProvider`: QuickFix for `phantom_import`, `god_function`,
  `lint_escape`; "Add to .slopconfig.yaml ignore" action.
- TreeView sidebar: 3-level hierarchy (file → 4D metrics → issues), click-to-navigate.
- `SlopCodeLensProvider`: file-level summary at line 0 + per-function hints.

---

## v3.7.0 — 2026-05-02

### Added

**Real-world Dogfooding Model**
- `scripts/retrain_model.py`: new `ThresholdClassifier` (pure-Python, no
  `sklearn`) trained on 784 samples from 7 repos; `accuracy=0.7962`,
  `precision=0.9524`, `recall=0.6742`.
- Replaced `models/training_data.json` and `models/slop_classifier.pkl` with
  live representations.

**SKILL.md — CLI surface documented**
- `--emit-calibration-yaml` / `--calibration-output` / `--calibration-profile`
- `--cross-file`, `--governance`, `--gate` vs `--ci-mode hard` distinction.

### Fixed

**SKILL.md — 10 OSOT violations (Sentinel-verified)**
- G1: `ddc` default weight corrected `0.30 → 0.20` (matches `core.py`).
- G2: `/slop-gate` split — `--gate` (SNP) vs `--ci-mode hard` (CIGate).
- G3: `DEPENDENCY_NOISE` status documented with exact trigger.
- D1: Project-level `CRITICAL_DEFICIT` threshold `weighted_deficit_score >= 50`.
- D2: CI hard gate 4 conditions documented.
- D4: `domain_overrides` YAML corrected — per-function exemption.
- D5: Self-calibration two-gate structure documented.

---

## v3.6.0 — 2026-04-27

### Added

**Claude Code Skill**
- `claude-skills/slop-detector/SKILL.md` — installable Claude Code skill with four
  slash commands: `/slop`, `/slop-file [path]`, `/slop-gate`, `/slop-spar`
- Implements `scan -> patch -> re-scan -> gate` quality loop with per-pattern fix
  guidance, delta reporting, and session-persistent review criteria
- `docs/CLAUDE_CODE_SKILL.md` — full skill documentation (install, commands,
  metric explanation, patch reference, calibration guide)
- README `Claude Code Skill` section with install instructions and loop diagram

### Fixed

**Documentation**
- `What It Detects`: "Three metric axes" corrected to "Four metric axes"; Purity
  row added (`exp(-0.5 x n_critical_patterns)`)
- Scoring Model: normalization note added — weights sum to 1.10; GQG divides by
  `total_w` (self-normalizing, matches `docs/MATH_MODELS.md`)
- Quick Start: `pip install "ai-slop-detector[go]"` extra added (was missing)
- Positioning line added: "Not a style linter. A structural-risk scanner for AI-assisted code."

### Removed

- `tests/manual_test/audit_report.md`, `audit_report_full.md`, `report.md` —
  stale artifacts from previous manual runs

### Tests

311 passed (was 308 in v3.5.0)

---

## v3.5.0 — 2026-04-13

### Added

**Domain-aware `--init` (8 profiles)**
- `DOMAIN_PROFILES` in `config.py`: `general`, `scientific/ml`, `scientific/numerical`,
  `web/api`, `library/sdk`, `cli/tool`, `bio`, `finance` — each with a tuned
  `capability_vector` (ldr/inflation/ddc/purity weights) and `pattern_config` thresholds.
- `--init` auto-detects domain from imports; `--domain` flag for explicit override.
- Generated `.slopconfig.yaml` is pre-seeded with the domain's weight profile.

**JS/TS analysis — JSAnalyzer v2.8.0 + `[js]` optional dep**
- Activates for `.js/.jsx/.ts/.tsx`; tree-sitter AST with regex fallback.
- Results in `ProjectAnalysis.js_file_results`.

**Go analysis — GoAnalyzer v1.0.0 + `[go]` optional dep**
- Regex-based detection for `.go`: empty stubs, panic-as-error, fmt debug prints,
  ignored errors, TODO/FIXME, god functions. Results in `go_file_results`.

**Self-calibration patches (P1–P5)**
- **P5** — removed dead `float("inf")` guard in `_recompute_deficit`; upstream caps at 10.0.
- **P1 — Schema v5** (`project_id TEXT`): every history record now tagged with
  `sha256[:12]` of the scan's cwd. Prevents cross-project signal pollution in the
  global `~/.slop-detector/history.db`. Auto-migrated.
- **P2 — milestone trigger** replaced `count_total_records() % 10` with
  `count_files_with_multiple_runs(project_id) % 10`. A first-time N-file scan records
  N rows but zero repeat-file pairs — the old trigger was a false milestone.
- **P3 — domain-anchored grid search**: `_grid_search(domain_anchor=...)` constrains
  each dimension's range to `[anchor ± DOMAIN_TOLERANCE(0.15)]`. Auto-calibration
  passes current config weights as anchor.
- **P4 — `CalibrationResult.warnings`**: after a confident "ok" result, any weight
  deviating > `DOMAIN_DRIFT_LIMIT(0.25)` from the reference emits a warning string.
  Printed in `--self-calibrate` output (rich yellow / plain `[!]`).

**16 new unit tests** (`tests/test_calibration_patches.py`):
P2 count logic (6), P1 project_id isolation (3), P3 grid bounds (3), P4 warnings (4).

### Fixed

- **CI jq parse error** — `_check_calibration_hint()` prints redirected to `stderr`
  to prevent calibration text from contaminating `--json` stdout.
- **`float("inf")` in JSON** — `inflation.py` returns `10.0` (not `inf`) when
  `logic_lines == 0`; `json.dumps(..., allow_nan=False)` added as a fail-fast guard.
- **`avg_inflation` filter regression** — `math.isfinite()` check replaces brittle
  `status != "error"` guard.
- **`_sanitize_for_json` tuple support** — added `tuple` alongside `list`.
- **E2E calibration assertions** — check both `stdout` and `stderr` for milestone signals.

---

## v3.2.1 — 2026-04-11

### Added

**P1 — Auto-calibration at milestone (zero-config)**
- Every 10 scans (`CALIBRATION_MILESTONE`), calibration now runs automatically and
  writes updated weights to `.slopconfig.yaml` if it exists and calibration is confident.
- Prints a per-weight diff (`ldr: 0.40 -> 0.45`) for full auditability.
- Safety gates: only applies when `status == "ok"` — `CONFIDENCE_GAP < 0.10` and
  `no_change` both suppress the write correctly.
- Closes the full self-calibration loop end-to-end: **"the more you use it, the smarter it gets"** —
  no manual `--self-calibrate` / `--apply-calibration` required.

**P2 — Git commit context as noise filter**
- `_get_git_context()` in `cli.py`: captures `git rev-parse --short HEAD` and
  `git branch --show-current` per run (3 s timeout, graceful `None` fallback).
- `history.py record()` stores `git_commit` and `git_branch` alongside each record.
- `self_calibrator.py _classify_run_pair()` uses git context:
  - Same commit + score drop → skip (measurement noise within one commit).
  - Different commit + stable file hash → skip (ambiguous signal).
  - `git_commit = NULL` → original hash heuristic unchanged (backward compatible).
- Fewer but higher-fidelity labeled events for more reliable calibration.

**P3 — Per-class minimum thresholds**
- `MIN_EVENTS = 20` replaced by `MIN_IMPROVEMENTS = 5` / `MIN_FP_CANDIDATES = 5`.
- `CALIBRATION_MILESTONE = MIN_IMPROVEMENTS + MIN_FP_CANDIDATES` (= 10).
- Each class checked independently: both must meet their floor before grid search runs.
  Prevents class-imbalanced calibration.
- 4D model's continuous tiebreak signal makes 5+5 statistically sufficient.

### Fixed

- `self_calibrator.py calibrate()`: default `min_events` was `CALIBRATION_MILESTONE` (10),
  causing `max(10, MIN_IMPROVEMENTS=5) = 10` per-class floor. Fixed to `MIN_IMPROVEMENTS` (5)
  so both classes require 5 — matching the 5+5 design intent.
- `cli.py _run_self_calibration()`: `getattr(args, "min_history", 20)` default corrected to 5.
- `--min-history` CLI default: 20 → 5 (per-class floor, not total event count).

---

## v3.2.0 — 2026-04-11

### Added

**4D calibration — purity dimension**
- `self_calibrator.py`: added purity as a 4th calibration dimension.
- `purity_score = exp(-0.5 * n_critical_patterns)` — tracks how many CRITICAL-severity
  pattern issues were detected; score = 1.0 (clean) and decays toward 0 with more criticals.
- Grid search extended to 4D simplex: `w_ldr + w_inflation + w_ddc + w_purity = 1.0`.
- `apply_to_config()` now writes all 4 weight keys to `.slopconfig.yaml`.
- Old history rows default `n_critical_patterns = 0` → backward compatible (purity_score = 1.0).

**`n_critical_patterns` history column (schema v2)**
- `history.db` gains `n_critical_patterns INTEGER NOT NULL DEFAULT 0`.
- Auto-migrated from schema v1. Records CRITICAL-severity pattern issues per run.
- Used by self-calibration purity dimension.

**`--init` bootstrap command**
- `slop-detector --init [path]` generates a fully documented `.slopconfig.yaml` in
  the target project (or `.` by default).
- Auto-detects project type (python / javascript / go).
- Automatically adds `.slopconfig.yaml` to `.gitignore` — creates `.gitignore` if missing,
  appends if present, skips if entry already exists.
- `--force-init` flag to overwrite an existing config.

**Auto-trigger calibration hints**
- After each scan, if total history records cross a 20-record milestone, prints:
  `[*] Calibration milestone: N history records. Run --self-calibrate to optimize weights.`
- Closes the full self-calibration loop: `--init` → scan (auto-log) → hint → `--self-calibrate` → `--apply-calibration`.

**`_extract_events` refactored (no behaviour change)**
- Split into `_group_runs_by_file`, `_classify_consecutive_runs`, `_classify_run_pair`.
- Reduces max nesting depth from 4 to 3, CC from 11 to 3 per function.

**`.slopconfig.yaml` self-scan config**
- `weights:` block now includes `purity: 0.10`.
- Domain overrides added for `_grid_search`, `calibrate`, `apply_to_config`.
- Self-scan: **44/44 CLEAN**.

---

## v3.1.3 — 2026-04-11

### Fixed

**`ml/self_calibrator.py` — P1: `apply_to_config` comment preservation**
- Replaced `yaml.safe_load` + `yaml.dump` full-file rewrite with targeted regex in-place
  replacement. Comments, `domain_overrides`, and all other keys are preserved.

**`ml/self_calibrator.py` — P2: FP candidate deduplication**
- `seen_fp_files` set introduced; each file contributes at most one `fp_candidate` event.
  Prevents consecutive-run bias (50 unchanged runs → 49 fp_candidates → skewed weights).

**`ml/self_calibrator.py` — P4: MIN_EVENTS raised from 10 → 20**
- Minimum labeled events required for calibration raised to 20 for statistical reliability.

**`README.md` — P3: weight drift correction**
- `ddc` weight corrected from `0.20` to `0.30` in Scoring Model section.

### Security

**`.gitignore` — P5: slop-detector runtime artifacts**
- Added `.slop-detector/` to `.gitignore`.

---

## v3.1.2 — 2026-04-11

### Fixed

**`ml/data_collector.py` — structural refactor + debug output**
- Extracted two inner counting loops in `from_analysis()` as static helpers:
  `_count_severities(issues)` and `_count_cross_lang(issues)`.
  Reduces `from_analysis` from 75 lines / depth=7 to ~30 lines / depth=3.
- `print(f"[!] Failed ...")` error handlers replaced with `logger.warning(...)`.
  Module-level `logger = logging.getLogger(__name__)` added.
  `save_dataset()` progress prints marked `# noqa: T201` (intentional CLI output).

**`.slopconfig.yaml` — domain overrides gap fill**
- Added `nested_complexity` + `god_function` overrides for functions not previously covered:
  `_analyze_function`, `_detect_unused_imports`, `_count_implementation_lines`,
  `_count_module_implementation_lines`, `analyze`, and ML pipeline methods.
- Self-scan result: **43/43 files CLEAN** (was 4 suspicious before this patch).

---

## v3.1.1 — 2026-04-08

### Fixed

**Clone Detection visibility**
- `function_clone_cluster` results were only visible in the Issues section;
  Core Metrics table showed no duplication signal.
- Fix: added **Clone Detection** row to the Core Metrics table.
  Shows CRITICAL/HIGH severity when `function_clone_cluster` fires; `PASS` otherwise.

**Table style unification (CLI UX)**
- Project-level output mixed three Rich table box styles
  (`SIMPLE`, `MINIMAL_DOUBLE_HEAD`, `ROUNDED`). All tables now use
  `box.ROUNDED` with `header_style="bold cyan"`.
- Jargon entries in File Analysis Notes column trimmed to first 3 terms + "+N more".
- File Analysis Status severity color extended to `critical_deficit` variant.

**VS Code extension (v3.1.1)**
- `extractJson()`: strips `[INFO]` log lines before `JSON.parse`.
- `recordHistory` setting now correctly passes `--no-history` to the CLI.
- Summary diagnostic message includes Clone Detection signal.
- Status bar tooltip uses null-safe metric access and shows Clone PASS/CRITICAL.
- **Workspace analysis**: scrollable QuickPick list of deficit files sorted by score.
- **History Trends**: formatted column table (Runs/Latest/Best/Worst/Trend)
  replaces raw JSON dump in Output panel.

**uv tooling**
- Added `uv.lock` and `[tool.uv]` section to `pyproject.toml`.
  `uvx ai-slop-detector` now works without a local install.

---

## v3.1.0 — 2026-04-05

### Changed — Mathematical model refinements

**Calibrator geometric mean** (`ml/self_calibrator.py`): Self-calibration engine now
uses the same weighted geometric mean (GQG) as the scorer. The previous arithmetic mean
produced a ~5-7pt gap on files with uneven dimension profiles.

**Complexity modifier baseline** (`metrics/inflation.py`): Jargon density penalty
activates from cc=1 instead of cc=3. Functions with cc=2 now receive a 1.10×
complexity premium for jargon.

**Purity weight configurable** (`core.py`): `w_pur` readable from `.slopconfig.yaml`
via `weights.purity` (default: 0.10 unchanged).

### Added — Three new adversarial patterns

| Pattern | Targets | Severity |
|---|---|---|
| `return_constant_stub` (extended) | `return {}`, `return []`, `return ()` | HIGH |
| `function_clone_cluster` | N structurally identical helpers (fragmented god function) | CRITICAL/HIGH |
| `placeholder_variable_naming` | ≥5 single-letter params; r1,r2...rN sequences | HIGH/MEDIUM |

**SPAR-Code score: 55 (FAIL) → 85 (PASS)** — all three previously-evading
adversarial cases are now detected.

#### `function_clone_cluster` — DI2/AST clone detection

A god function split into N one-liner helpers evades `god_function` and
`nested_complexity` entirely. v3.1.0 detects this at the file level:

```
For each function: compute 30-dim AST node-type histogram
Pairwise JSD between all function pairs
BFS connected components on (JSD < 0.05) graph
Largest component >= 6 -> CRITICAL
```

#### `placeholder_variable_naming`

```python
# Before v3.1.0: deficit = 0.0
def process(a, b, c, d, e, f, g):
    r1 = a + b; r2 = c - d; ...r12 = r11 + r6; return r12

# After v3.1.0: 2x HIGH (deficit = 10.0)
# "7 single-letter parameters" + "12 sequential numbered variables (r1..r12)"
```

**Scope note:** v1.0 detects naming *style*, not semantic quality. Math/science
libraries using single-letter conventions should configure `domain_overrides`.

### Added — fhval SPAR-Code

```bash
fhval spar              # full 3-layer adversarial validation
fhval spar --layer a    # ground truth anchors only
fhval spar --layer c    # existence probes only
fhval spar --json
```

---

## v3.0.2 — 2026-03-28

### Fixed

**Phantom import false-positive elimination**

Three-tier classification replacing flat CRITICAL-for-all:

| Tier | Condition | Severity |
|---|---|---|
| Internal | Module resolves to the current project | (skip) |
| Guarded | Inside `try/except ImportError` block | MEDIUM |
| Hard phantom | Unresolvable, unguarded | CRITICAL |

Project packages auto-discovered from `pyproject.toml` and `src/` layout.

**LDR no longer collapses on empty `__init__.py`**
- Empty init (`total_lines=0`) previously drove `deficit_score=100`.
- Fix: returns `ldr_score=1.0, grade="N/A", is_packaging_init=True`.

**GodFunctionPattern: long-but-simple paths demoted to LOW**
- Functions exceeding line threshold but with `cc ≤ 5` → LOW instead of HIGH.
- Eliminates false positives on constant tables, routing blocks, domain rule lists.

**Placeholder pattern precision**
- `NotImplementedPattern` skips `@abstractmethod` decorated methods.
- `EmptyExceptPattern` 3-tier: bare `except: pass` → CRITICAL; `except ImportError: pass` → LOW; typed `except X: pass` → MEDIUM.
- `InterfaceOnlyClassPattern` counts `return self`/`return cls` stubs toward threshold.

---

## v3.0.0 — 2026-03-20

### Changed — Scoring: geometric mean replaces arithmetic mean

```
purity        = exp(-0.5 * n_critical_patterns)
quality       = exp( (w_ldr*ln(ldr) + w_inf*ln(1-inf) + w_ddc*ln(ddc) + w_pur*ln(purity))
                     / (w_ldr + w_inf + w_ddc + w_pur) )
deficit_score = 100 * (1 - quality) + pattern_penalty
```

A near-zero in any single dimension pulls the result significantly lower.
Fourth dimension `purity` makes CRITICAL hits compound rather than add flat points.

### Added — AST node type distribution (DCF)

Every analyzed file carries a `dcf` field: normalized frequency of each AST node type.
Accessible via `--json` for external tooling and powers the structural coherence metric.

### Added — Project-level structural coherence

```python
project = detector.analyze_project("./src")
print(project.structural_coherence)  # 0.0 – 1.0
```

`1 - d` where `d` is the longest edge in the minimum spanning tree of pairwise
sqrt-JSD distances between file DCF distributions. Experimental — use for
longitudinal comparison within a project, not as an absolute gate.

---

## v2.9.3 — 2026-03-10

### Added — Self-Calibration

```bash
slop-detector . --self-calibrate
slop-detector . --self-calibrate --apply-calibration
slop-detector . --self-calibrate --min-history 50
```

Grid-searches 200+ weight combinations using your history database (true positives vs.
likely false positives). Writes to `.slopconfig.yaml` only when confidence gap > 0.10.

Full spec: [SELF_CALIBRATION.md](SELF_CALIBRATION.md)

---

## v2.9.1 — 2026-03-05

### Fixed — Self-inspection patch (3 deficit files → 0)

| Metric | v2.9.0 | v2.9.1 |
|:---|---:|---:|
| Deficit files | 3 | **0** |
| Avg deficit score | 11.65 | **9.57** |
| Weighted deficit score | 15.88 | **12.42** |

- `cli.py` (53.5 → 29.1): extracted 9 focused helpers from 5 oversized functions.
- `registry.py`: annotation-only imports moved under `TYPE_CHECKING`; `global` statement removed.
- `question_generator.py`: same `TYPE_CHECKING` guard; union syntax backported to Python 3.8.

---

## v2.9.0 — 2026-02-28

### Added — `phantom_import` detection (CRITICAL)

Resolution order: `sys.builtin_module_names` → `sys.stdlib_module_names` →
`importlib.metadata.packages_distributions()` → `importlib.util.find_spec`

Full spec: [PHANTOM_IMPORT.md](PHANTOM_IMPORT.md)

### Added — History auto-tracking

Every run recorded to `~/.slop-detector/history.db`.

```bash
slop-detector mycode.py --show-history
slop-detector --history-trends
slop-detector --export-history data.jsonl
slop-detector mycode.py --no-history
```

Full spec: [HISTORY_TRACKING.md](HISTORY_TRACKING.md)


---

## Release track summaries (moved from the README in 3.16.1)

- `v3.15.2`: `--ci-mode hard` judges JS/TS and Go files with the thresholds of Python files (score band, critical and high findings). Up to 3.15.1 the gate read Python files only, so a Go-only project at score 100 with three critical findings passed it. A project with JS/TS or Go files can now fail a gate it passed before. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.15.1`: every finding reaches every human report with its fix: `report.md` and `--details` list JS/TS and Go findings and the hollow candidates (they did not), and JS/TS and Go findings carry a fix in the default install. Findings and scores are unchanged. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.15.0`: the AI work order groups its items into families that share a rule, fix and evidence shape, binds each file to its scan-time SHA-256 once in a FILES table, and reads itself back before it is written: an item that is missing, doubled or shown with a field that differs from its record makes it refuse. Within a token budget, a short function whose whole body costs less than its excerpt is shown whole. The work order names its format `ai-slop-work-order/2`; the JSON Lines report, findings and scores are unchanged. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.14.2`: two JS/TS or Go findings of one rule on one line (`(a: any, b: any)`) keep two ids, so the AI report, the work order and `--report-dir` no longer refuse such a project; the VS Code extension shows the findings of JS/TS and Go files. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.14.1`: the AI report and the AI work order print on any console (they failed on a cp949 console for characters such as an em dash), a file scanned on its own is located by its name instead of `.`, and the VS Code extension shows docstring promises, copies an item as a work order for an AI agent, exports the work order and marks the lines of a file edited after its analysis. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.14.0`: new report surfaces (one-screen terminal summary, HTML report and A4 PDF, AI report and AI work order for agents, `--report-dir` bundle) and a separate, unscored hollow channel: functions that report success with no effect, inputs that reach nothing, and docstring promises the body cannot keep. Each item is bound to the SHA-256 of the bytes the scan analyzed, and Python item ids do not change when lines move. See [What You Get](GUIDE.md#what-you-get) and [CHANGELOG.md](../CHANGELOG.md).
- `v3.13.0`: null objects, base-class defaults and framework hooks are no longer reported as placeholders, and logged `NotImplementedError` stubs, constant success reports and discarded results are. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.12.0`: catches code that only looks finished: stubs hidden behind logging (`return_constant_stub`), arguments returned unchanged (`return_input_stub`), catch-all handlers that return the success result (`failure_as_success`) and parameters a function never reads (`ignored_parameter`). See [CHANGELOG.md](../CHANGELOG.md).
- `v3.11.0`: one scan engine (`ScanService`) behind the CLI, MCP and REST, with progress events, cancellation and typed errors; MCP and REST scans write nothing by default (REST history only with `"save_history": true`), the REST server binds `127.0.0.1`, and agent project responses say whether the score measured anything (`measurement_state`, `score_valid`, `reason`). Findings and scores are unchanged. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.10.1`: function length counts logical lines and `try` / `with` are not nesting levels (far fewer false `god_function` and nesting findings); UTF-8 files with a byte order mark and single JS/TS/Go files are analyzed instead of scored as parse errors; scans of git repositories under non-ASCII folder names and HTML reports of projects no longer crash; a scan that measured nothing shows `NOT EVALUATED` and never passes `--fail-threshold`; an invalid or missing config stops the run before analysis. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.10.0`: findings need evidence (declared intent, protocol methods, claim words, mutation evidence), every score discloses what it could not look at, static data modules no longer dilute the project score, and cold scans are 2.6-3x faster. See [CHANGELOG.md](../CHANGELOG.md).
- `v3.9.3` is a precision correction: an `elif` no longer counts as a level of nesting, `@overload` signatures are not placeholders, a module with no executable code is not scored as empty logic, a file that fails to analyze is listed and marks the scan incomplete (a hard gate then fails) instead of silently disappearing, `--json --js` prints one JSON document, and the JS/TS analysis mode (tree-sitter or regex fallback) is disclosed. Scores mostly go down; see [docs/RELEASE_NOTES.md](RELEASE_NOTES.md).
- `v3.9.2` makes one result mean the same thing everywhere and removes double counting: one set of score bands for files, projects, JS and Go; docstrings count like comments (logic density, god_function); a nested function's nesting is charged once; exact duplicates compare function bodies only, with one size floor for the same-file and cross-file reports; import evidence follows the scanned project's root; output is byte-identical across cache, hash seed, Rust helper, and working directory. Self-calibration is now an advisory report that writes nothing, documented configuration keys that nothing read are removed with a warning, and `--init <path>` writes into `<path>`. Scores move; see [docs/RELEASE_NOTES.md](RELEASE_NOTES.md).
- `v3.9.1` makes claim checks count only real claims and real evidence: jargon in import paths, identifiers, and license notices is not a claim; a claim is supported only by code structure (a library named in a comment no longer counts); evidence that one file cannot show, such as tests that live elsewhere, is reported as unmeasured rather than missing. It also flags names a real package does not define (`phantom_member`) and decides test files and exclusions relative to the project root, so a checkout under a `build/` directory is no longer scanned as 0 files. Scores move; see [docs/RELEASE_NOTES.md](RELEASE_NOTES.md).
- `v3.9.0` closes a security hole (no model is read from the working directory, nothing is unpickled), makes import evidence follow CPython's resolution rules, and makes `async def` stubs, `--patterns-only`, `--disable`, and the multi-file pre-commit hook work as documented. See [docs/RELEASE_NOTES.md](RELEASE_NOTES.md).

## Release highlights (one line per version)

| Version | Highlights |
|---|---|
| **v3.19.0** | agent remediation loop: `snapshot` / `prove` (receipt `REVIEWABLE` or `HOLD` with reasons, `reason_meanings`, `held_by_decision`); MCP server on the official SDK (`[mcp]`, Python 3.10+, 7 tools, the loop order on connect); `report.md` findings first; legacy `--fix` deprecated and safe; 3.18.2 frame, builtin and dotted-import edge cases fixed; work order ruleset 2.3.0 |
| **v3.18.2** | reliability patch: `ignored_parameter` reads `locals()`/`vars()` snapshots as uses; well-known import names with no identified provider are `undeclared_dependency` MEDIUM, not `phantom_import`; `explain <rule>` from the work order ruleset (2.2.0, every rule in a family); agent docs show the work order |
| **v3.18.1** | patch: VS Code extension 3.18.1 (phantom_import Quick Fix with the 3.18 message; gate, history, trends and pre-commit hook commands fixed; new icon, README screenshots); documentation corrected (import graph under the 3.18 module roots, phantom_import definition, score contract, REST, parallel claim); no change to findings or scores |
| **v3.18.0** | import evidence release: providers judged by distribution (declared `Pillow` is `PIL`), PEP 735 groups read, the project's own `.venv` read as files, `evidence` on every import finding, `phantom_import` HIGH at most, new `undeclared_dependency` and `provider_conflict`; REST answers local clients only; `slop_detector.auth` removed; scores change where import findings occur |
| **v3.17.0** | screen release: the terminal summary in one panel with a meter, `Fix first` and one `Next` step; progress in a box (ASCII where the console needs it); `--interactive` report choice; six fix texts name only changes that resolve the finding; the work order shows `cause_key`; the MCP server is no longer recommended (non-standard framing); scoring unchanged |
| **v3.16.3** | cache patch: a file with an `fp:` declaration loads from the analysis cache, so it stays in every scan after the first (it failed with exit 1, or was left out of a project scan); scoring and the scan JSON format unchanged |
| **v3.16.2** | calibration evidence: history of all four languages with unmeasured metrics stored as NULL (a checked copy kept before the one-time upgrade); `fp:` false-positive declarations; `--self-calibrate` shows each rule's evidence, reads history without writing it, and prints JSON with `--json`; scoring unchanged (a suppression comment with words after `fp:` can show findings again) |
| **v3.16.1** | Rust release: `todo!()`, `unimplemented!()`, `dbg!()` and TODO comments in `.rs` files, judged by the CI gate; Go and JS/TS regex readers ignore text in strings and comments; README rewritten |
| **v3.15.2** | gate patch: `--ci-mode hard` (and soft and quarantine) judge JS/TS and Go files by their score band and critical/high findings, like Python files; up to 3.15.1 they were not judged |
| **v3.15.1** | report patch: `report.md` and `--details` list every finding of every language and the hollow candidates, each with its fix; fix text for the JS/TS regex fallback and two Go rules; CI docs state that the gate judges Python files only |
| **v3.15.0** | work-order release: items grouped into families, one FILES table of scan-time hashes, a read-back check that refuses a lossy document, short functions drawn whole within a token budget; format `ai-slop-work-order/2` (JSON Lines, findings and scores unchanged); VS Code extension reads the new format |
| **v3.14.2** | patch: JS/TS and Go findings of one rule on one line told apart by column or order (the AI outputs refused such projects with tree-sitter installed); VS Code extension shows JS/TS and Go findings |
| **v3.14.1** | patch: AI outputs written to stdout as UTF-8 on any console code page; a file scanned alone located by its name; npm types for the 3.14 file-result fields; VS Code extension with docstring promises, work order copy and export, changed-file marking and channel states |
| **v3.14.0** | report release: one report view behind a one-screen terminal summary, Markdown, a self-contained HTML report and its A4 PDF, the AI report (`ai-slop-report/1` JSON Lines) and the AI work order (`--format ai-md`, auditor and agent modes, token budget, versioned ruleset); unscored hollow channel (`success_without_effect`, `input_never_used`, `failure_reported_as_success`, `claim_without_mechanism`); item ids bound to the scanned bytes; VS Code highlights, hover and hollow review list; cache `analysis-cache-v53` |
| **v3.13.0** | precision and detection release: declared defaults (null objects, named bases, registered hooks, declared no-ops) are no longer placeholders; logged `NotImplementedError` stubs, constant success reports and discarded results are; known limits listed in the release notes; npm wrapper with provenance |
| **v3.12.0** | detection release: stubs behind logging, unchanged-argument stubs, catch-all handlers returning the success result, ignored parameters; balanced parallel test runner for development |
| **v3.11.0** | one engine release: CLI, MCP and REST run the same `ScanService` (CLI output unchanged over 70 compared cases); MCP and REST are read-only by default, REST history is opt-in, the REST server binds `127.0.0.1`; agent responses carry `measurement_state` / `score_valid` / `reason`; findings and scores unchanged |
| **v3.10.1** | correctness release: `god_function` counts logical lines and nesting rises only for `if`/`for`/`while`/`except`; BOM files and single JS/TS/Go files analyzed; crashes fixed for git repositories under non-ASCII folders and project HTML reports; `scan_coverage.measurement_state` / `score_valid` / `reason`, `NOT EVALUATED` in human reports, `--fail-threshold` fails when every file failed; strict config validation before the run; working pre-commit hook installer; `--inspector-read-only` alias of `--read-only` |
| **v3.10.0** | scan coverage counts unanalyzed code files, custom-rule exclusions, unevaluated tests and partially measured files, and names the checks a fallback analyzer could not run; `--init` keeps default weights, never writes overrides, merges without losing comments, detects the domain from project code only; import evidence reads Poetry, setup.py, setup.cfg, Pipfile, conda and nested declarations plus script-directory packages; Calibration v2 learns only from comparable, provenance-stamped history; placeholder, clone and inflation findings need evidence (declared intent, protocol methods, claim words only); one finding per bare `except: pass`, `mutable_default_arg` CRITICAL only with mutation evidence; static data modules leave the project line weight; `analyze_code_string` reads no implicit file system context; JS callback-hell locations and declarator names; one project walk and one AST walk per module (cold scans 2.6-3x faster); cache `analysis-cache-v30`. See [CHANGELOG.md](../CHANGELOG.md) |
| **v3.9.3** | precision correction: `elif` is not nesting (`deep_nesting`, `nested_complexity`); `@overload` / `@typing.overload` are not placeholders; `no_executable_code` modules skip LDR/DDC instead of scoring 97.49; failed analyses are counted in `scan_coverage.failed` with `complete: false` and a hard gate fails closed; one JS pass and valid `--json --js` output; `scan_coverage.analysis_modes`; cache `analysis-cache-v25` |
| **v3.9.2** | consistency and correctness release: one band set (CLEAN <30 / SUSPICIOUS / INFLATED_SIGNAL / CRITICAL_DEFICIT >=70) for files, projects, JS and Go; `dependency_noise` and `parse_error` are flags; docstrings count like comments in LDR and god_function; deep_nesting under nested_complexity charged once; exact duplicates by function body with an 8-node floor, shared by same-file and cross-file; import evidence from the scan root; byte-identical output across cache, hash seed, Rust helper and cwd; advisory-only self-calibration; unread config keys removed with a warning; `--init <path>` honoured; cache `analysis-cache-v24` |
| **v3.9.1** | claim and path checkpoint: jargon counted only in comments and strings, never in import paths, identifiers, or leading license notices; claim evidence states `structural` / `weak` / `absent` / `unmeasured` with a per-claim `support_level`; justification only by structural library use; test evidence unmeasured outside test files; `--ci-claims-strict` keeps failing unmeasured integration evidence; root-relative path facts (fixes 0-file scans under a `build/` checkout); `phantom_member` pattern |
| **v3.9.0** | security and evidence release: no model is read from the working directory and nothing is unpickled; JSON ML model contract with one feature extractor for training and scoring; `scan --read-only`; import resolution that follows CPython (src layouts, namespace packages) with `structure_evidence`; `async def` placeholder findings; working `--patterns-only` / `--disable` and multi-file pre-commit hook; unimplemented API routes answer 501 |
| **v3.8.9** | trust-and-measurement release: finding/severity summaries, coverage and ML capability disclosure, explicit `--include-tests`, root-relative Rust discovery parity checks, strictness-corpus controls, and no aggregate accuracy claim from dogfooding |
| **v3.8.8** | packaging metadata cleanup plus VS Code workflow tightening: SPDX string license metadata, real workspace re-scan from `Refresh Issues`, stale sidebar results cleared on re-analysis, exact-path issue selection, and Quick Fix writes for `ignore` / `phantom_import_allowlist` with duplicate protection |
| **v3.8.7** | false-positive reduction pack: default `.claude/**` ignore, runtime-only DDC accounting, quoted vocabulary tables no longer counted as inflation, monorepo + alias-aware phantom import detection, clique+size clone grouping with property-accessor exemption, JS/TS fallback callback-hell no longer confused by JSX/object literals, tiny helper docstrings ignored, and self-dogfood weighted deficit improved from `9.3892` to `6.4186` |
| **v3.8.6** | strictness stabilization + coherence cleanup: same-file exact duplicates now surface in cleanup output, four-function clone clusters no longer evade detection, dead-code cleanup requires real dead-code evidence, `operations.py` is split into payload/cleanup/architecture helpers, and Claude skill/docs now match the canonical `scan` / `review` / `pulse` / `sweep` surface |
| **v3.8.5** | dual-audience output: human summaries hide internal algorithm names while JSON / agent / MCP output gains deterministic `next_steps` and `metric_guide`; no breaking JSON key changes |
| **v3.8.4** | plain-language documentation entry point: benefit-first README, honest “Why Not Just Use a Linter?” / “When NOT to Use This”, acronym glossary in HOW_IT_WORKS, and plain-meaning config guidance without changing code or contracts |
| **v3.8.3** | human-friendly metric output (value / healthy direction / what it means + deficit bands) and deterministic Next Steps across rich/text/markdown; VS Code webview surfaces (4D breakdown, cleanup plan, pulse, diff-aware review); fixes for dead-code semantics, adaptive-init config preservation, and `unused-deps` stdlib / dev-tool false positives |
| **v3.8.2** | adaptive `--init` adds bounded repo-signal suggestions and preview/merge flows; npm wrapper adds typed contracts, Node API, and agent workflow docs; local impact tracking and opt-in telemetry become first-class observability surfaces |
| **v3.8.1** | cleanup-family outputs become confidence-ranked action plans; `unused-deps` grows manifest hygiene for `pyproject.toml` / `package.json`; `boundary-violations` gains opt-in layered architecture review with explicit rule evidence |
| **v3.7.9** | **Governance gate**: `verify-governance` fail-closed CLI, deterministic governance-record verification, and a formal split between scoring math and enforcement |
| **v3.7.3** | **Hotfix**: pydantic import wrapped in `try/except ImportError` — package imports cleanly in stripped environments; `test_api_models.py` guard corrected to `fastapi`; CI Docker login `continue-on-error`, quality gate pinned to `>=3.7.3` |
| **v3.7.2** | **Core schema validation**: `config.py` Pydantic guards catch bad `.slopconfig.yaml` at load time (wrong weight types, `domain_overrides` non-int thresholds); `LDRResult` / `DDCResult` / `InflationResult` `__post_init__` clamps protect GQG `math.log()`; `HistoryEntry` sanitises all calibration inputs + validates `fired_rules` JSON; **VS Code**: `schema.ts` `ISlopReport` interfaces + `parseSlopReport()` handwritten discriminated-union guard — schema mismatch surfaces exact field path before silent NaN |
| **v3.7.1** | `LintEscapePattern` docstring FP fix; self-scan avg_deficit 13.85 → 9.80; `global_injector.py` Patch 1 removed; `.slopconfig.yaml` domain_overrides expanded; **Skill**: 3-Phase Pipeline (Triage → Deep-Dive → Action Plan), `/slop-delta` before/after comparison, Confidence Routing by status band, `→ Next:` guidance per command; **VS Code**: P1 monolith → 8 focused modules, P2 `SlopCodeActionProvider` (QuickFix for phantom_import/god_function/lint_escape), P3 TreeView sidebar (3-level hierarchy), P4 `SlopCodeLensProvider` (file summary + per-function hints) |
| **v3.7.0** | Dogfooding calibration + SKILL.md OSOT repair (10 violations); `cli_renderer.py` split (730 lines → 4 renderer modules); `python_advanced.py` split (1150 lines → 5 modules); BUG-1 `ddc` weight 0.30→0.20; BUG-2 findings filter threshold fix; BUG-3 AST-accurate test counts; BUG-5 block-scoped YAML rewrite in self_calibrator; 314 tests GREEN |
| **v3.6.0** | Claude Code Skill (`/slop`, `/slop-file`, `/slop-gate`, `/slop-spar`); CI gate bugfix (`--ci-mode hard` now exits non-zero without `--ci-report`); pre-commit hooks rewritten (`python -m` entry, 3 hook variants); VS Code Extension v3.6.0 VSIX; docs: Purity row, weight normalization note, `[go]` extra; 311 tests GREEN |
| **v3.5.0** | Domain-aware `--init` (8 profiles, `--domain` flag); JS/TS analysis via JSAnalyzer v2.8.0 + `[js]`; Go analysis via GoAnalyzer v1.0.0 + `[go]`; self-calibration patches: project-scoped history (`project_id`), re-scan milestone trigger, domain-anchored grid search (±0.15), `CalibrationResult.warnings` (drift > 0.25); 308 tests GREEN |
| **v3.4.1** | `FileRole.STUB` (Protocol/ABC stubs skip ldr+patterns); auto-discover `.slopconfig.yaml`; Python 3.8 CI compat; mypy `attr-defined` fix |
| **v3.4.0** | Per-rule FP rate tracking (Phase 2A); purity weight ceiling `MAX_PURITY_WEIGHT=0.25` (Phase 2B) |
| **v3.3.0** | File role classifier (SOURCE/INIT/RE_EXPORT/TEST/MODEL/CORPUS); DDC annotation-only import fix; `# noqa: F401` + `__all__` re-export recognition |
| **v3.2.1** | Auto-calibration at every 10-scan milestone (no manual cmd); P2 git noise filter; P3 per-class thresholds (5+5); `calibrate()` min_events bugfix; 11/11 e2e GREEN |
| **v3.2.0** | 4D calibration (purity dimension); `--init` bootstrap; auto-calibration hints; 44/44 self-scan CLEAN |
| **v3.1.2** | `data_collector` refactor; slopconfig gap fill; 43/43 self-scan CLEAN |
| **v3.1.1** | Clone Detection in Core Metrics table; table style unification; VS Code UX |
| **v3.1.0** | 3 new adversarial patterns (`function_clone_cluster`, `placeholder_variable_naming`, `return_constant_stub`); GQG calibrator alignment |
| **v3.0.2** | Phantom import 3-tier classification; `__init__.py` LDR fix; `god_function` LOW demotion |
| **v3.0.0** | Geometric mean scorer (GQG); `purity` dimension; DCF per-file; structural coherence |
| **v2.9.3** | Self-calibration engine; weight grid-search from usage history |
| **v2.9.0** | `phantom_import` CRITICAL detection; history auto-tracking |

[Full Release Notes →](RELEASE_NOTES.md) · [Changelog →](../CHANGELOG.md)
