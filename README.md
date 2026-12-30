<!-- MICA:INVOKE manifest="mica.yaml" -->
<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/logo-hires.png" alt="AI-SLOP Detector - Ship Code. Not Slop." width="560"/>
</p>

<h1 align="center">AI-SLOP Detector</h1>

<h3 align="center">Ship Code. Not Slop.</h3>

<p align="center">
<b>No API key. No model download. No network calls during analysis.</b>
</p>

---

<p align="center">
Finds code that looks finished but is not, hands it to you or your coding agent,<br/>
and checks that the warning was not just hidden. Python, JavaScript/TypeScript, Go and Rust.
</p>

<p align="center">
  <a href="https://pypi.org/project/ai-slop-detector/"><img src="https://img.shields.io/pypi/v/ai-slop-detector.svg?v=3.25.0" alt="PyPI version"/></a>
  <a href="https://www.npmjs.com/package/ai-slop-detector"><img src="https://img.shields.io/npm/v/ai-slop-detector.svg?v=3.25.0" alt="npm version"/></a>
  <a href="https://marketplace.visualstudio.com/items?itemName=Flamehaven.vscode-slop-detector"><img src="https://vsmarketplacebadges.dev/version-short/Flamehaven.vscode-slop-detector.svg" alt="VS Code Marketplace version"/></a>
  <a href="https://pypi.org/project/ai-slop-detector/"><img src="https://img.shields.io/pypi/pyversions/ai-slop-detector.svg" alt="Python versions"/></a>
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/PATTERNS.md"><img src="https://img.shields.io/badge/languages-Python%20%7C%20JS%2FTS%20%7C%20Go%20%7C%20Rust-informational" alt="Languages: Python, JS/TS, Go, Rust"/></a>
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="MIT License"/></a>
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/actions"><img src="https://github.com/flamehaven01/AI-SLOP-Detector/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <a href="https://codecov.io/gh/flamehaven01/AI-SLOP-Detector"><img src="https://codecov.io/gh/flamehaven01/AI-SLOP-Detector/branch/main/graph/badge.svg" alt="Source coverage"/></a>
</p>
<p align="center">
  <a href="https://marketplace.visualstudio.com/items?itemName=Flamehaven.vscode-slop-detector"><img src="https://vsmarketplacebadges.dev/installs-short/Flamehaven.vscode-slop-detector.svg?label=VS%20Code%20installs" alt="VS Code installs"/></a>
  <a href="https://www.npmjs.com/package/ai-slop-detector"><img src="https://img.shields.io/npm/dm/ai-slop-detector.svg?label=npm%20downloads" alt="npm downloads per month"/></a>
  <a href="https://pepy.tech/project/ai-slop-detector"><img src="https://static.pepy.tech/badge/ai-slop-detector/month" alt="PyPI downloads per month"/></a>
  <a href="https://pepy.tech/project/ai-slop-detector"><img src="https://static.pepy.tech/badge/ai-slop-detector" alt="PyPI downloads total"/></a>
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/stargazers"><img src="https://img.shields.io/github/stars/flamehaven01/AI-SLOP-Detector?style=flat" alt="GitHub stars"/></a>
</p>

<p align="center">
  <a href="#the-warning-is-gone-was-it-fixed">Was It Fixed?</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#what-you-get">What You Get</a> ·
  <a href="#vs-code-extension">VS Code</a> ·
  <a href="#cicd-integration">CI/CD</a> ·
  <a href="#ai-agents">AI Agents</a> ·
  <a href="#security-considerations">Security</a> ·
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md">Full Guide</a>
</p>

---

## What Is AI-SLOP Detector?

Code can look finished and still hide a stub, a swallowed error, an input
nothing reads, or a `todo!()` that panics when it is reached. Linters pass it
because it is well-formed, and AI assistants produce a lot of it. Then an agent
is asked to clean it up, and the easiest way to clear a warning is to hide it.

AI-SLOP Detector covers that whole path, in three steps:

| Step | What it does | Command |
|---|---|---|
| **1. Find** | Reads the code without running it and reports each spot with the **file, the line, the rule and a fix** | `slop-detector --project .` |
| **2. Hand over** | Writes a work order for you or your coding agent: the evidence, the question to answer, and the changes that do not count as a fix | `slop-detector --project . --format ai-md` |
| **3. Check** | Compares the code before and after, warning by warning: a candidate for a fix, or held with the reason | `slop-detector snapshot . -o before.json`, fix, `slop-detector prove . --before before.json` |

One warning, followed through all three (a recorded terminal session):

<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/find-hand-over-check.gif" alt="Recorded terminal session. Find: slop-detector reports empty_except at store.py line 23. Hand over: the same warning as an item of the AI work order, with its evidence and the code. Check: after a comment hides the warning, prove answers HOLD, suppressed; after the error is no longer swallowed, it answers REVIEWABLE, FIXED_CANDIDATE." width="820"/>
</p>

The tool never edits your code and never approves a change. **A person decides.**

- **57 rules** across Python (39), JavaScript/TypeScript (8), Go (6) and Rust (4), and a
  0-100 score per file (higher = more warning signs)
- **Hollow-code review (Python; JS/TS experimental, opt-in)**: success without effect, inputs never used,
  failure reported as success; review candidates for a person, kept out of the score
- **Deterministic**: the same input gives byte-identical JSON
- **Local only**: no API key, no model download, no network call during a scan
- **Everywhere you work**: terminal, VS Code, CI gates, pre-commit, AI agents (CLI JSON and a Claude Code skill)

It does not tell whether a person or an AI wrote the code; it reports what is in the code.

## The warning is gone. Was it fixed?

One swallowed error in [`examples/demo_project`](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/examples/demo_project/orders/store.py),
`except Exception: pass`, made to disappear four ways. Every way removes the
warning; only one of them fixes the code, and `prove` tells them apart:

| How the warning went away | `prove` receipt | exit |
|---|---|---|
| The error is no longer swallowed (the `try`/`except` is removed) | `REVIEWABLE`: `FIXED_CANDIDATE`, `finding_gone` | 0 |
| A `# slop-disable-next-line empty_except` comment hides it | `HOLD`: `suppressed` | 1 |
| The function `send` is deleted | `HOLD`: `symbol_removed` | 1 |
| The error is still dropped, in other words (`failed = None` in place of `pass`) | `HOLD`: `does_nothing` | 1 |

Run it yourself (no API key; the receipts above were measured with v3.25.0):

```bash
pip install ai-slop-detector
git clone https://github.com/flamehaven01/AI-SLOP-Detector
cd AI-SLOP-Detector/examples/demo_project
slop-detector snapshot . -o before.json
# edit send() in orders/store.py: fix it, silence its warning, or delete it
slop-detector prove . --before before.json --format md
```

**What a receipt does not say.** `REVIEWABLE` means a candidate for a person to
review, never an approval, and `prove` does not run your tests. For Python files
in git it also looks for the warning in the original file and says how many it
could confirm; `NOT_CHECKED` is not verified. A gone Rust finding is always held.
Before anything is accepted automatically, the snapshot has to agree with the
original in git, or come from a CI job the author of the fix cannot change
([how receipts work](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/AI_WORK_ORDER.md#proving-a-fix)).

## Quick Start

<a id="60-second-first-run"></a>**60-second first run** ([more in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#60-second-first-run)):

```bash
pip install ai-slop-detector
slop-detector --project .
```

No configuration is needed. Then:

| Next | Command |
|---|---|
| One file | `slop-detector path/to/file.py` |
| Every report in one folder (Markdown, HTML, PDF with an installed Chrome or Edge, AI report and work order, JSON) | `slop-detector --project . --report-dir slop-report` |
| JSON for scripts (UTF-8, safe on Windows PowerShell) | `slop-detector --project . --json --output slop.json` |
| Fail a CI build | `slop-detector --project . --ci-mode hard --ci-report` |
| No install | `uvx ai-slop-detector --project .` or `npx ai-slop-detector --project .` |
| A work order for an AI agent | `slop-detector --project . --format ai-md --ai-mode agent` |
| Before and after an agent's fix | `slop-detector snapshot . -o before.json`, then `slop-detector prove . --before before.json --format md` |
| MCP server for agents (Python 3.10+) | `pip install "ai-slop-detector[mcp]"`, then `slop-detector mcp --root .` ([AI Agents](#ai-agents)) |

Every command and option: [docs/GUIDE.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#all-commands).

## What You Get

### Find: a screen and a report

**The terminal screen** (`slop-detector --project examples/demo_project`):
the score and its band, the findings by severity, the first findings with the
rule and the reason, and what to do next.

<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/cli-summary.svg" alt="Terminal summary of examples/demo_project" width="820"/>
</p>

`--details` prints the full metric tables, `--quiet` one line.

**The HTML report** (`-o report.html`; `-o report.pdf` prints the same page):
every finding with its fix and evidence, and the review candidates apart from
the score.

<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/html-report.png" alt="HTML report of examples/demo_project" width="820"/>
</p>

### Hand over: a work order, not a list of warnings

**Outputs for AI agents**, made to be acted on, not read:

| Output | What it is |
|---|---|
| `--format ai-md` (AI work order) | Markdown for an agent: the rules it must follow, a VERIFY question per rule, every file bound to the SHA-256 of the bytes scanned, one block per item. It is read back before it is written and refuses when an item is missing or doubled. |
| `--format ai` (AI report) | One JSON object per line: each finding with its location, rule, fix and evidence. |
| `--json` | The full result, including `scan_coverage` (what was measured and how) and `next_steps`. |

**Why the AI work order is different.** A list of warnings invites an agent
to make each one disappear. The work order is a contract instead:

- **Bound to the bytes.** Every item names the SHA-256 of the file the scan
  read. If the file changed since, the item is void: the agent must hold it
  and re-scan, not repair from a stale document.
- **Fixes that only hide a finding are forbidden.** No suppression comment,
  no threshold or weight change, no deleting or renaming the function to
  make the item vanish.
- **One question per rule, and REJECT is a valid answer.** The agent checks
  the code against the rule's VERIFY question, then answers ACK and fixes,
  or REJECT with the evidence the detector could not see. That is the
  false-alarm channel.
- **Checked by `prove`, not by a vanished warning** (below).
- **One response line per item**, so a reviewer can check every claim.

An excerpt of the real work order for `examples/demo_project`
(`slop-detector --project examples/demo_project --format ai-md`; `...`
marks lines left out):

````text
# AI-SLOP WORK ORDER
target: demo_project | files 3 | score 13.5 CLEAN (pattern channel only)
items: 13 | work order 13 | backlog 0
...
## HARD-STOP [NORM]
HS-01 the file's SHA-256 differs from source_sha256 -> HOLD the item
HS-03 the fix needs a FORBID change -> stop, REPORT HOLD
HS-04 the fix changes a public signature, a return type or code outside the item's span -> stop, needs a decision (D-*)
...
## FORBID [NORM]
- a suppression comment or a noqa / pragma marker
- a threshold, weight or config change
- deleting or renaming the function to make the item vanish
...
#### W01 F7843b06ebed5 FINDING return_constant_stub high
at [FACT]: orders/pricing.py:1
bound_to [FACT]: B01 (the file is the content the scan analyzed)
evidence [FACT]: Function 'compute_discount' returns constant 0.1 - likely stub; also breaks its docstring: promises "Compute the discount for the order." (computed_result); every return is a literal (0.1)
verify [NORM]: the body needs a value computed from the inputs, or an open call that could compute it; found: every return is a literal. ACK: implement the mechanism, or change the docstring to what the function does; REJECT: name the mechanism the detector missed (file:line)
span [FACT]: orders/pricing.py:1-4 `compute_discount`
```python
1| def compute_discount(order):
2|     """Compute the discount for the order."""
3|     # TODO: use the customer's tier
4|     return 0.1
```
...
## RESPONSE-FORM [FORMAT]
`<id> ACK|REJECT|HOLD verify=PASS|FAIL fix=<one line|NOT-APPLICABLE: why> prove=PASS|FAIL|NOT-MEASURED evidence=<file:line or test name>`
````

### Check: a receipt for the fix

`snapshot` records the project before the fix; `prove` re-scans it read-only and
compares item by item. The receipt is `REVIEWABLE` or `HOLD` with the reasons: a
suppression, a deleted function, a function that now does nothing, a changed
measurement, a new finding, a changed test file and more. It does not run the
tests; the agent runs the project's tests.

Details: [docs/REPORTS.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/REPORTS.md) ·
[docs/AI_WORK_ORDER.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/AI_WORK_ORDER.md) ·
[what you get, in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#what-you-get).

## Languages

| Language | Files | Read by (base install) | Optional extra (Python 3.10+) | Rules |
|---|---|---|---|---|
| Python | `.py` | Python AST | - | 39 |
| JavaScript / TypeScript | `.js` `.jsx` `.ts` `.tsx` | regex reader (god functions, dead code and complexity are not measured) | `[js]`: tree-sitter, measures all 8 | 8 |
| Go | `.go` | regex reader, measures every Go rule by text match | `[go]`: tree-sitter, reads all 6 from the syntax tree; a file it cannot parse goes to the regex reader | 6 |
| Rust | `.rs` | token scanner, measures every Rust rule | `[rust]`: tree-sitter, same findings | 4 |

```bash
pip install "ai-slop-detector[js]"     # or [go], [rust]; on Python 3.8/3.9 the base install reads these files
```

Rule counts come from the pattern registry in [docs/PATTERNS.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/PATTERNS.md)
(57 rules), which a test keeps in line with the analyzers. A scan says which reader ran for each language
(`scan_coverage.analysis_modes`), and every report (terminal, HTML, AI work order) names the files read without
the syntax tree and why.

## What It Detects

| Language | Example | Rules (sample) |
|---|---|---|
| Python | a function that returns a constant where its docstring promises a computed result; a handler that turns a failure into success; a parameter nothing reads; an import no installed distribution, declaration or known provider supplies | `return_constant_stub`, `failure_as_success`, `ignored_parameter`, `phantom_import` |
| JavaScript / TypeScript | `any` types, empty arrow functions, `==`, leftover `console.log` | `js_any_type`, `js_empty_arrow`, `js_double_equals`, `js_console_log` |
| Go | ignored errors, `panic()` as error handling, empty functions | `go_ignored_error`, `go_panic`, `go_empty_func` |
| Rust | `todo!()` and `unimplemented!()` outside test code, leftover `dbg!()` | `rust_todo_macro`, `rust_unimplemented_macro`, `rust_dbg_macro` |

Python files also get **hollow review candidates**: functions that report
success with no effect, inputs that reach nothing, docstring promises the body
cannot keep. They are listed for review and never change the score.
JS/TS files can get them too (3.21, experimental, off by default): a `catch` or
`finally` that reports success over a failure, async work not awaited before a
success return, an ignored input with a constant result, and success without
effect. Turn them on with `advanced: {js_hollow_enabled: true}` in
`.slopconfig.yaml`; they need the `[js]` extra, and installing it alone does not
turn them on. Each check reads one file; methods and arrow functions are not
covered yet, and JS/TS scans take longer with them on.

All 57 rules: [docs/PATTERNS.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/PATTERNS.md).

## How It Works

```mermaid
flowchart TD
    subgraph FIND["1. Find"]
        A["Project or file"] --> B{"Language by file extension"}
        B -->|.py| P["Python<br/>AST, 39 rules<br/>LDR, ICR, DDC, Purity"]
        B -->|.js .jsx .ts .tsx| J["JavaScript / TypeScript<br/>tree-sitter or regex, 8 rules"]
        B -->|.go| G["Go<br/>syntax tree with [go], else regex, 6 rules"]
        B -->|.rs| R["Rust<br/>tree-sitter or token scanner, 4 rules"]
        P --> S["Findings and a 0-100 score<br/>per file and per project"]
        J --> S
        G --> S
        R --> S
        P --> H["Hollow review candidates<br/>Python; JS/TS opt-in; not scored"]
        J --> H
    end
    subgraph HAND["2. Hand over"]
        O["For people: terminal, VS Code,<br/>Markdown, HTML/PDF"]
        AI["For agents: AI work order,<br/>AI report, JSON, MCP server"]
        C["CI gate: soft, hard, quarantine"]
    end
    S --> O
    H --> O
    S --> AI
    H --> AI
    S --> C
    subgraph CHECK["3. Check"]
        N["snapshot, before any edit"] --> X["You or the agent fixes"]
        X --> V["prove: read-only re-scan,<br/>warning by warning"]
        V -->|"HOLD + reasons"| X
        V -->|REVIEWABLE| D["A person decides"]
    end
    O --> N
    AI --> N
```

The same input gives the same output: scoring is deterministic and needs no
model or network. Details: [docs/HOW_IT_WORKS.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/HOW_IT_WORKS.md).

## Scoring Model

| Score | Status |
|---|---|
| < 30 | `CLEAN` |
| 30 - 50 | `SUSPICIOUS` |
| 50 - 70 | `INFLATED_SIGNAL` |
| >= 70 | `CRITICAL_DEFICIT` |

- **Higher score = more warning signs.** Each file gets a deficit score from
  0 to 100; the project score weights files by their lines of code.
- **`CLEAN` is a score band, not "no findings".** A clean project can still
  have open findings; its next steps then say how many, and how many are
  critical or high.
- **Nothing measured is not clean.** When no file could be analyzed, reports
  read `NOT EVALUATED`, and `--fail-threshold` fails.
- **Findings are leads, not verdicts.** The tool reads code statically: it
  does not run it.

How the score is computed: [the scoring model in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#scoring-model) and
[docs/MATH_MODELS.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/MATH_MODELS.md).

## VS Code Extension

Findings where you write code, for all four languages: a tint and a severity
bar on the line, the message at the end of it, a hover with the **Fix** and a
link that copies a work order for an AI agent, the Problems panel, a sidebar
of files by score, and the file score in the status bar. It runs the same
local backend; nothing is sent anywhere.

<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/vscode-rust.png" alt="A Rust file in VS Code: severity bars and messages on the todo!(), dbg!() and TODO lines, the file score above the code, and the findings in the Problems panel" width="820"/>
</p>

[Install from the Marketplace](https://marketplace.visualstudio.com/items?itemName=Flamehaven.vscode-slop-detector) ·
[extension guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/vscode-extension/README.md)

## CI/CD Integration

```yaml
# GitHub Actions
- name: AI-SLOP Gate
  run: |
    pip install ai-slop-detector
    slop-detector --project . --ci-mode hard --ci-report
```

| Mode | What it does |
|---|---|
| `--ci-mode soft` | Reports only, never fails the build |
| `--ci-mode hard` | Fails on a deficit score >= 70, 3 or more critical patterns, inflation >= 1.5 or DDC < 0.5 (inflation and DDC are Python metrics) |
| `--ci-mode quarantine` | Escalates a file after 3 violations |

The gate judges every analyzed file: Python, JS/TS, Go and Rust. pre-commit
hooks (`slop-detector`, `slop-detector-warn`, `slop-detector-patterns`) and
more: [CI/CD in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#cicd-integration) ·
[docs/CI_CD.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/CI_CD.md).

## AI Agents

| Surface | How |
|---|---|
| **Claude Code skill** | `cp -r claude-skills/slop-detector ~/.claude/skills/`: a review loop of `review`, `pulse`, `sweep` with JSON output |
| **AI work order** | `--format ai-md`, bound to the SHA-256 of each scanned file (see [What You Get](#what-you-get)) |
| **MCP server** | `slop-detector mcp --root .` on the official MCP SDK (`[mcp]` extra, Python 3.10+): the AI report (a summary first, then one finding at a time), the work order and the snapshot / prove loop as tools; on connect it tells the agent their order; every path stays inside the root |
| **Fix loop (CLI)** | `slop-detector snapshot . -o before.json`, fix, then `slop-detector prove . --before before.json` (`--format md` for a person) |
| **REST** | A local FastAPI server (`[api]` extra) that binds `127.0.0.1` |
| **Node** | `npx ai-slop-detector` runs the same Python backend; typed results at `ai-slop-detector/types` |

**The fix loop.** The detector never edits code: the agent fixes, the
detector measures before and after, a person approves.

```mermaid
flowchart TD
    W["slop_ai_report, detail=summary, then item_id<br/>(or slop_work_order: every finding at once)"] --> V{"Agent checks each item"}
    V -->|"REJECT, with the evidence"| D["verify record<br/>ACK / REJECT / UNSURE"]
    V -->|ACK| S["slop_snapshot<br/>before.json, before any edit"]
    D --> S
    S --> F["Agent fixes the ACKed items<br/>and runs the project's tests"]
    F --> P["slop_prove<br/>read-only re-scan, item by item"]
    P -->|"HOLD + reasons"| F
    P -->|REVIEWABLE| H["A person reviews the receipt<br/>and approves or not"]
```

| Tool (MCP) | CLI | Use it for |
|---|---|---|
| `slop_work_order` | `--format ai-md` | starting a review or a fix: the work list with evidence and rules |
| `slop_ai_report` | `--format ai` | the same findings as records with their ids; over MCP `detail='summary'` lists them in short rows and `item_id` returns one with its code |
| `slop_snapshot` | `snapshot` | recording the project before any edit (`config_path` / `--config` to scan with a given config) |
| `slop_prove` | `prove` | the receipt after the fix (`output` keeps it in a file) |
| `slop_analyze_file`, `slop_analyze_project` | - | metric snapshots; no finding ids, not a work list |

**With Claude Code**, the skill turns the scanner into a review loop the
agent follows instead of a list it reacts to:

```text
generate/edit -> review -> inspect evidence -> apply bounded fixes -> pulse/sweep -> human handoff
```

`review` judges changed code (what the change introduced versus what was
already there, and whether the build should fail), `pulse` summarizes the
project's health and the order to repair in, and `sweep <family>` plans one
cleanup (dead code, duplicates, unused dependencies, stale suppressions,
boundary violations). The skill tells the agent which fixes are safe to make
on its own and when to stop and hand over to a person, so the scanner's
output is not read as permission for blind edits.

```bash
cp -r claude-skills/slop-detector ~/.claude/skills/
pip install ai-slop-detector
```

**An agent working on this repository** starts from its memory:
[`mica.yaml`](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/mica.yaml)
selects the decisions a change must not undo, each with the test or the
explicit verification procedure that holds it, and the procedure for
verifying and releasing. Load it with the context
emitter of [MICA](https://github.com/flamehaven01/Flamehaven-MICA)
(`python <MICA_ROOT>/tools/mica_runtime.py . --format context`).

Details: [Claude Code integration](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#claude-code-integration) ·
[docs/CLAUDE_CODE_SKILL.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/CLAUDE_CODE_SKILL.md) ·
[docs/API.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/API.md).

## Local Calibration

Every scan is recorded locally (`~/.slop-detector/history.db`) with what
measured it, for all four languages. `slop-detector . --self-calibrate`
reports how the weights would change from the comparable runs of one
project. It is advisory: it never writes weights; you change them in
`.slopconfig.yaml` if you agree.

The report shows what its evidence is worth, rule by rule: a warning that
went away on changed code (its correctness is not checked), a warning left
unchanged, a plain suppression, and a false positive you declared with
`# slop-disable-next-line <rule> fp: <reason>`. None of these is taken as
proof. An `ok` recommendation means the best candidate was at least 0.10
ahead of the next one on this project's own history; it is not a validated
accuracy gain.
`--self-calibrate --json` prints the same report as data and writes nothing.

`slop-detector --init` detects the project's domain and sets that domain's
pattern thresholds, printing every change.
[Local calibration in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#local-calibration) ·
[docs/SELF_CALIBRATION.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/SELF_CALIBRATION.md).

## Security Considerations

- **No network during a scan.** A test runs a full project scan with every
  socket connection refused and requires that none was attempted.
- **`--read-only`** writes nothing to the project or the home directory.
- **`history.db`** lives in your home directory, outside every repository.
- **`.slopconfig.yaml`** is meant to be committed, so CI and teammates scan
  with the same settings. It can name internal modules, paths and functions
  (ignore globs, allowlists, `domain_overrides`): review it before publishing
  a repository. `--init` does not touch `.gitignore`.
- **Reports describe your code.** Every report names file paths, function
  names and docstring text, and the AI work order (auditor mode) quotes code
  lines: share them as you would the code.

More: [security considerations in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#security-considerations) ·
[SECURITY.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/SECURITY.md).

---

## Why Not Just Use a Linter?

Linters such as ruff, pylint and ESLint, and platforms such as SonarQube, check form, style and many quality rules, and some of them flag empty or unused code too. This tool asks a narrower question: **does the code contain structural evidence for what it and its docs claim, and did a fix really change it?** Structural evidence is not proof that a claim is true; the tool does not run your code.

| What it adds | How |
|---|---|
| Structural warning signs | 57 rules in four languages, each with the file, line, rule and fix |
| Hollow-code review (Python; JS/TS experimental, opt-in) | success without effect, inputs never used, failure reported as success; unscored review candidates |
| Work orders for AI agents | each item bound to the SHA-256 of the scanned bytes; fixes that only hide a finding are forbidden |
| Agent counterarguments | ACK / REJECT / UNSURE per item in a verify record |
| A check of the fix itself | `snapshot` and `prove`: `REVIEWABLE` or `HOLD` with the reasons |
| Final approval | a person; `REVIEWABLE` is never an approval |

It does not check style or formatting. Use a linter for correctness of form and this for whether the code does what it appears to do; run both.

## When NOT to Use This

- **You want style or formatting enforcement** — use ruff / black / ESLint. This tool ignores style on purpose.
- **You need a runtime correctness guarantee** — a low score means cleaner structure, not that the code works. Keep your tests.
- **Your code isn't Python, JS/TS, Go or Rust** — other languages aren't analyzed yet.
- **You expect thresholds tuned to your repository** — weights are the defaults or the values in your `.slopconfig.yaml`; nothing tunes them automatically. Treat findings as leads, not verdicts.

## Help Improve Detection

Found a false positive, a missed pattern, or a finding that misreads your code?
Post a minimal, non-sensitive reproduction in
[Discussions](https://github.com/flamehaven01/AI-SLOP-Detector/discussions)
with the detector version, the rule ID, what you expected and what you got.
False alarms and misses both help.

## How Results Are Checked

| | |
|---|---|
| **Deterministic** | The same input gives byte-identical JSON across cache, hash seed, Rust helper and working directory; `--read-only` writes nothing to the project or the home directory. |
| **Says when it measured nothing** | Every project result carries `measurement_state` (`COMPLETE`, `PARTIAL`, `NO_MEASUREMENT`) and `score_valid`. When nothing was measured, human reports read `NOT EVALUATED` instead of a clean verdict, and a scan whose files all failed to analyze fails `--fail-threshold`. |
| **Its own tests are tested** | v3.25.0 has 5,232 tests: with the JS/TS, Go and Rust parsers on Python 3.14, 5,213 pass, 18 skip and 1 is an expected failure. CI runs them on Python 3.8 to 3.12; the 3.12 run installs the JS/TS and Go parsers and fails if a test that needs them skips, and the other versions run without them. Behavior changes are checked against deliberately broken copies of the code (mutation testing): in v3.25.0, 1,303 of 1,353 breakages of the changed core code were caught; two of the other 50 got their own tests afterwards, and we read the remaining 48 as not changing any result, which is a judgment and not a test (fixes made after that run are not in these numbers); in v3.24.2, 23 of 23 breakages of its two changes to `prove` were caught; in v3.24.1, 47 of 47 breakages of its fixes to `prove`, the metrics, the cache and the MCP answers were caught; in v3.24.0, 53 of 53 breakages of the metric, declaration and import-charge rules and of the refusal of unreadable files were caught; in v3.23.2, 33 of 33 breakages of the Go syntax-tree reader were caught, on the newest and the oldest supported tree-sitter-go; in v3.23.1, 38 of 38 breakages of the JS/TS `prove` checks were caught; in v3.14.0, 133 of 133 breakages of the item identity, binding, work-order and docstring-promise rules were caught; in v3.15.0, 24 of 24 breakages of the work-order families, file table, read-back check and budget (v3.12.0: 21 of 21). |
| **Rules state their reasons** | Each rule ships with tests that name the code shape it reports and the shapes it leaves alone; the [CHANGELOG](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/CHANGELOG.md) records every behavior change. |

---

## Release Highlights

| Version | What changed for you |
|---|---|
| **v3.25.0** | **`prove` checks its own evidence, and the score reads the code instead of its layout**: a snapshot that does not add up is refused; a gone Python finding is looked up in the original file in git (`origin: CONFIRMED` or `NOT_CHECKED`); and code that still does nothing is held (`does_nothing`), such as an empty function that only got a decorator or an error dropped in another way. LDR, Inflation and DDC read the syntax tree: "not robust" is no claim, a type written in a string is a use of its import, and a comment beside `pass` changes nothing. Every report names the files that would fail the hard CI gate. Structural coherence is in the JSON only, and `--governance` and `verify-governance` are removed (use `snapshot` and `prove`). Weights, penalties, severities and bands are unchanged; scores of Python files can move in both directions. Take a new snapshot after upgrading, and update the VS Code extension with the CLI. |
| **v3.24.2** | **`prove` is not fooled by an interface, and checks Go fixes**: adding `(ABC)` or `(Protocol)` to a class made its warnings go and `prove` called that a fix candidate; now the warnings stay, or the item is held. With the `[go]` extra, a gone Go finding can be a fix candidate when its function is found again in the same file (a method by receiver type and name, such as `Store.Close`); a deleted, renamed or moved function is held. Rust fixes stay held. Take a new snapshot after upgrading. |
| **v3.24.1** | **`prove` holds every kind of suppression**: a warning hidden by `# slop-disable` without a rule name, or by `@slop.ignore` on a method, was called a fix candidate; now it is held, as is deleting one of several definitions of a name. The project's DDC leaves out modules that only re-export, `abstractmethod` counts only in a class that can be abstract, a running MCP server reads a changed library again, and the AI report names the files that do not parse. Rules, weights and bands are unchanged. Take a new snapshot after upgrading. |
| **v3.24.0** | **Fairer core metrics and smaller MCP answers**: one forgotten import no longer makes a small file `CRITICAL_DEFICIT`; a declared package that is only missing on your machine is no longer charged, and an import problem is charged once per file and package; empty abstract methods, `Protocol` methods and `overload` signatures count as declarations, while other empty functions still count as empty; the project's LDR, inflation and DDC are weighted by what they measure, and reports name the low-density files. Over MCP an agent reads a summary and then one finding at a time, unchanged files are not analyzed again while the server runs, and every failure says what to do next. Findings, weights and bands are unchanged; many scores are lower because less is charged, not because the code is better. Take a new snapshot after upgrading (`prove` holds across versions). |
| **v3.23.2** | **Go read from the syntax tree**: with the `[go]` extra (Python 3.10+) the six Go rules read each file's tree-sitter-go syntax tree, so `struct{}` in a signature is no longer an empty function, writes to stderr or another writer are no longer reported as prints, non-call values sent to `_` are no longer ignored results, and `v, _ := f()` is now found. Rule ids, severities and scoring are unchanged. Without the extra, or for a file the parser cannot read, the regex reader runs and `fallback_reason` says why; its messages say they come from a text match. Every report (terminal, HTML, AI work order) says how many files were read without the syntax tree and why, also when they have no findings. The VS Code extension 3.23.2 runs this backend. Take a new snapshot after upgrading. |
| **v3.23.1** | **`prove` for JS/TS fixes**: a gone JS/TS finding can now be a fix candidate when its function is found again in the same file (matched by qualified name, not full symbol resolution) and, for a review candidate, when its rule judged that function again; otherwise it is held with the reason (`symbol_removed`, `symbol_ambiguous`, `symbol_unverifiable`, `rule_not_decided`). Go and Rust fixes stay held. The opt-in JS/TS check for a catch that answers `true` now also counts success objects (`{ status: "ok" }`), as in Python. A fix compared with a snapshot of another version stays held, and the receipt keeps what the comparison gives as advice (`comparison`, never a verdict). Take a new snapshot after upgrading. |
| **v3.23.0** | **Reviewed configuration proposals**: `config propose` turns `phantom_import` findings a person reviewed as false positives into a proposed `phantom_import_allowlist` entry, and shows with two scans of the same bytes everything it would remove; it writes nothing. `--init` no longer edits `.gitignore`. A catch-all handler that answers a bare `True` can now be a review candidate, so `prove` no longer calls that rewrite a fix. Take a new snapshot after upgrading (`prove` holds across versions). |
| **v3.22.1** | The AI report, the work order and `snapshot` no longer refuse a project that has dead code after `raise` / `return` in an `except` handler (it was reported twice) or two identical lines with a finding in one class, module, decorator or statement (they shared one id). |
| **v3.22.0** | **One config per MCP request**: every scanning MCP tool now reads the same config the CLI would (`SLOP_CONFIG`, then `config_path`, then the project's `.slopconfig.yaml`); before, `slop_analyze_*`, `slop_ai_report` and `slop_work_order` skipped the project file. **JS/TS results are cached** like Python results, so a repeated CLI scan skips unchanged JS/TS files with identical results (read-only scans, MCP, snapshot and prove do not use the cache). `--js` no longer breaks `--format ai` / `ai-md` stdout. Scores and findings are unchanged. |
| **v3.21.0** | **Hollow-code review for JS/TS**, experimental and off by default (`advanced: {js_hollow_enabled: true}` with `[js]`): a `catch` or `finally` that reports success over a failure, async work not awaited before a success return, an ignored input with a constant result, and success without effect, as unscored review candidates that say why when they cannot decide. Existing scores and findings are unchanged. Usefulness is not yet established, two of the checks read function declarations only, and JS/TS scans take longer with them on. |
| **v3.20.0** | **Reliability around the fix loop.** Faster analysis: each Python file is parsed once per analysis (parse calls -64.5% on a 14-repository test corpus, with identical findings at each optimization step; the detection changes below are listed in the changelog). Suppression comments after code are now found on lines with strings, and `hydra` is recognised as provided by `hydra-core`. Untested `--fix` patches are withdrawn and `--gate`, `--governance` and `--emit-calibration-yaml` are deprecated. Reports show each item's id; the prove receipt summarizes what changed; `snapshot` / `prove` take `--config`; the VS Code extension adds a read-only **Show Fix Loop** view. Independent accuracy validation is not part of this release. |
| **v3.19.0** | **The fix loop for agents.** `snapshot` before a fix and `prove` after it tell a real fix from a suppressed, deleted or unmeasured one: the receipt is `REVIEWABLE` or `HOLD` with the reasons, what each reason means and which decision holds which item. An MCP server on the official SDK (`[mcp]`, Python 3.10+) serves the work order, the AI report and the loop as tools and tells the agent their order on connect. `report.md` leads with the findings. The legacy `--fix` is deprecated and no longer damages files. Three edge cases of 3.18.2 are fixed; findings and scores change only where they occur. |
| **v3.18.2** | Fewer findings that would send an agent to change correct code: `ignored_parameter` understands `locals()` / `vars()`, a well-known import name that is only undeclared is no longer a phantom import, and `explain <rule>` says what the rule checks and when its finding does not apply. |
| **v3.18.1** | The VS Code extension follows the 3.18 backend (`phantom_import` Quick Fix, gate, history and pre-commit hook commands) and the documentation is corrected where it no longer described the code. Findings and scores do not change. |
| **v3.18.0** | Python import findings are judged by which distribution provides the import and where that evidence comes from (a declared `Pillow` is no longer a missing `PIL`); every import finding carries its evidence; `phantom_import` is HIGH at most; the REST API answers local clients only. |
| **v3.17.0** | The terminal summary fits one window (score, band, `Fix first`, one `Next` step), `--interactive` picks the reports to save, and six fix texts recommend only changes that resolve their finding. Scoring is unchanged. |
| **v3.16.3** | A file with an `fp:` declaration stays in every scan (from the second scan on it failed to load from the analysis cache). Scoring is unchanged. |
| **v3.16.2** | Self-calibration shows each rule's evidence, history covers all four languages and stores only measured values, and `--self-calibrate --json` prints the report. |
| **v3.16.1** | Rust files are analyzed and judged by the CI gate; Go and JS/TS readers no longer report text inside strings or comments; the CI report states its verdict and lists files it could not analyze. |

Every release: [docs/RELEASE_NOTES.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/RELEASE_NOTES.md#release-highlights-one-line-per-version) ·
[CHANGELOG.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/CHANGELOG.md).

## Document Map

The full guide holds everything this page leaves out:
[docs/GUIDE.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md).

| Topic | Where |
|---|---|
| Every command, the npm wrapper | [All commands](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#all-commands) · [CLI usage](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/CLI_USAGE.md) |
| Reports | [Reports](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/REPORTS.md) · [AI work order](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/AI_WORK_ORDER.md) |
| Rules and analyzers | [Patterns](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/PATTERNS.md) · [What it detects](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#what-it-detects) · [Adding a language](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/ADDING_A_LANGUAGE.md) |
| Scoring and metrics | [How it works](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/HOW_IT_WORKS.md) · [Math models](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/MATH_MODELS.md) · [Validation](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/VALIDATION.md) |
| Configuration | [Configuration guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/CONFIGURATION.md) · [Examples](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/CONFIG_EXAMPLES.md) · [History tracking](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/HISTORY_TRACKING.md) |
| Architecture | [Architecture](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/ARCHITECTURE.md) · [Agent workflow](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/AGENT_WORKFLOW.md) |
| Releases | [Release notes](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/RELEASE_NOTES.md) · [Changelog](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/CHANGELOG.md) · [Roadmap](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/ROADMAP.md) |

More sections of the guide (old links to this page land here):

- <a id="verification-path"></a>[Verification path](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#verification-path): how to check a result yourself
- <a id="scope-and-boundaries"></a>[Scope and boundaries](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#scope-and-boundaries): what it does not measure
- <a id="key-features"></a>[Key features](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#key-features): `--init`, JS/TS, source held in memory
- <a id="claude-code-integration"></a>[Claude Code integration](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#claude-code-integration): the review, pulse and sweep loop
- <a id="configuration"></a>[Configuration](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#configuration): `.slopconfig.yaml`, domains, ignores
- <a id="inline-suppression"></a>[Inline suppression](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#inline-suppression): mute a rule on a line or a block; it stays in the suppression ledger
- <a id="repeated-run-cache"></a>[Repeated-run cache](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#repeated-run-cache): an unchanged Python file reuses its earlier result
- <a id="priority-hotspots"></a>[Priority hotspots](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#priority-hotspots): which Python files to fix first (score, git churn, coverage)
- <a id="agent-surface"></a>[Agent surface](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#agent-surface): the REST routes for agents

## Development

```bash
git clone https://github.com/flamehaven01/AI-SLOP-Detector.git
cd AI-SLOP-Detector
pip install -e ".[dev]"
pytest tests/
```

[Development guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/DEVELOPMENT.md) ·
[Contributing](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/CONTRIBUTING.md) ·
[development in the guide](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/GUIDE.md#development).

## Download Stats

<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/downloads.svg" alt="PyPI weekly downloads" width="720"/>
</p>

*Chart updated weekly via [GitHub Actions](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/.github/workflows/download-chart.yml). Monthly installs: [pypistats.org](https://pypistats.org/packages/ai-slop-detector) (mirrors excluded). Total: [pepy.tech](https://pepy.tech/project/ai-slop-detector) (incl. mirrors)*

## Custom Work

Need more than the free tool does? Flamehaven Labs builds custom agent workflows and
additional features on top of AI-SLOP Detector for teams, to order.
Contact: info@flamehaven.space

## License

MIT — see [LICENSE](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/LICENSE).

---

<p align="center">
  <b>Flamehaven Labs</b> •
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/issues">Issues</a> •
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/discussions">Discussions</a> •
  <a href="https://github.com/flamehaven01/AI-SLOP-Detector/tree/main/docs">Docs</a>
</p>
