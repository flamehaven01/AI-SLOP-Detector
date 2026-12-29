<p align="center">
  <img src="https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/logo-hires.png" alt="AI-SLOP Detector - Ship Code. Not Slop." width="480"/>
</p>

# AI SLOP Detector for VS Code

Finds code that looks finished but is not: stubs, swallowed failures,
inputs a function never uses, success reported without an effect. It hands
them to you or your coding agent, and after the fix it checks that the
warning was not just hidden. The
results show up where you write code: on the line, in a hover, in Problems
and in a sidebar, and you can export them as an HTML, PDF, Markdown or AI
report without leaving the editor.

Everything runs locally through the `ai-slop-detector` Python backend.
Nothing is sent anywhere.

---

## What you see in the editor

![A Rust file in VS Code: findings at the end of their lines, the file score above the code, and the same items in Problems](https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/vscode-rust.png)

| Where | What |
|---|---|
| **Flagged lines** | A tint and a coloured bar by severity (critical red, high orange, medium yellow, low grey; review candidates purple, dashed) and a mark in the scroll bar |
| **End of the line** | `■ MEDIUM empty_except: Empty handler for 'Exception' ...`, with `(+N)` when the line has more |
| **The line under the cursor** | A stronger tint, a frame and the full text in bold; the status bar names the item (`SLOP MEDIUM empty_except`) |
| **Hover** | For every item on the line: a severity badge, the rule, what was found, the docstring promise it breaks (if any), the **Fix**, and three links: **Fix with Agent — Copy task**, **Copy for review** and **Open report** (none of them edits code); at the bottom, the file score and what each channel measured (`pattern COMPLETE · hollow MEASURED · promises MEASURED`) |
| **Problems** (`Ctrl+Shift+M`) | One short line per item, the rule as the code (filter by `god_function`, `empty_except`, ...) |
| **Issues view** (SLOP icon in the Activity Bar) | Files by score, each with its findings and review candidates; click to jump |
| **Status bar** | The file's score and review candidates: `Good (12.5) · 2 review`, `Warning (34.1)`, `Error (67.8)`; the tooltip lists what each channel measured |
| **CodeLens** | The file's score at the top, a hint above flagged functions |

A file is analyzed when you open it or bring it to the front (once, until
you save it again), on every save, and optionally while you type.

**After you edit a file** (backend 3.14+): the analysis is bound to the
SHA-256 of the bytes it read. Once the file differs from them (unsaved
edits, or a change on disk), its highlights turn faint and dotted, the end
of the line says `(file changed - analyze again)`, the hover offers
**Analyze again**, and the status bar and the Issues view say `changed`,
so a line that may have moved is never shown as exact.

### Review candidates

With the backend 3.14 or newer, the detector also reports two kinds of
review candidate:

- **Hollow code**: it follows calls inside a module and reports functions
  whose result does not depend on what they do, for example a
  `save_record()` that returns `True` while every call it makes has no
  effect, or a catch-all handler that turns a failure into success.
- **Docstring promises** (`claim_without_mechanism`): the first sentence of a
  docstring says the function does something (`"Sum the values in
  parallel."`) and the body cannot do it (no concurrent call, no await). The
  hover shows the promise, what the body would need and what was found. A
  promise broken by code that already has a finding (a constant answer under
  `"Compute the discount"`) is shown on that finding instead.

They are **review candidates, not findings**: they never change the score,
they appear at the Information level and in purple, and the hover says so.
Decide whether the effect or the mechanism is expected there; if it is,
implement it or change the docstring. When a call goes to another module or
a value chosen at run time, the detector cannot decide and says nothing.
Turn them off with `slopDetector.showHollowCandidates`.

---

## Reports from the extension

**SLOP Detector: Export Report** (also the export icon in the Issues view)
writes a report of the workspace, or of the open file when no folder is open:

| Format | For |
|---|---|
| HTML | One self-contained page: summary cards, the top items, every finding, review candidates, score details, coverage and the file list. Severity filters on screen; prints to A4 |
| PDF (A4) | The same page printed. Needs Chrome, Edge or Chromium installed; without one the export says so and offers HTML instead |
| Markdown | A PR, an issue or a wiki page |
| AI work order (Markdown) | A document for an AI agent: the rules it must follow, a VERIFY question per rule, one block per item bound to its file's SHA-256, and a response form. **Auditor** (code excerpts, read-only; optional token budget) or **Agent** (no code copied; holds until operator approval, matching hashes and a test profile are confirmed) |
| AI report (JSON Lines) | `ai-slop-report/1`: a header with the rules every item shares, then one line per item |
| All reports | `report.md`, `report.html`, `report.pdf`, `ai-report.jsonl`, `ai-report.md` and `scan.json` in one folder |

When it is written, an **Open** button opens it: HTML in a VS Code tab or
your browser, Markdown with its preview, PDF in your PDF viewer.

![The HTML report: summary cards, the top items, every finding with its severity, review candidates and score details](https://raw.githubusercontent.com/flamehaven01/AI-SLOP-Detector/main/docs/assets/html-report.png)

**SLOP Detector: Open Report in VS Code** (the preview icon in the Issues
view, or the hover link) builds the HTML report and shows it beside the
editor.

**Copy for review** (in the hover) copies that one item as the backend
writes it in the work order: the contract (hard stops, the fixes that are not
allowed, invariants), the VERIFY question of its rule, its block (location,
SHA-256 of the file, evidence, the code) and the response form. The mode
follows `slopDetector.workOrderMode` (`auditor` by default). Save the file
first: the work order is bound to the bytes on disk. More on the format:
[docs/AI_WORK_ORDER.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/AI_WORK_ORDER.md).

## Fixing with an AI agent (backend 3.19)

The extension does not fix code and does not run an agent. It hands a finding
to the agent you use and offers the backend's fix loop to it; the backend
measures before and after; you decide.

```text
hover: Fix with Agent (copies the task) -> your agent (Copilot, Claude Code)
  -> slop_snapshot (before any edit) -> verify.json (ACK / REJECT / UNSURE)
  -> fix -> slop_prove with the decisions
  -> receipt REVIEWABLE or HOLD -> you review it
```

- **Fix with Agent — Copy task** copies the item (agent mode) and the loop:
  find the item in the project's work order (`slop_work_order`, mode
  `agent`), `slop_snapshot` before any edit, write the decision to
  `verify.json`, fix, then `slop_prove` with those decisions
  (`--decisions verify.json`), so an UNSURE or REJECTed item holds the
  receipt. VERIFY takes the ids of the project snapshot: the copied item
  comes from a scan of its file alone, so its id differs. The project's tests
  run only under an approved test profile; otherwise they are NOT_MEASURED.
  Paste the task into your agent's chat.
- **MCP server for agents in VS Code**: on VS Code 1.101 or newer the extension
  offers the backend's MCP server (one per workspace folder, confined to it,
  with that folder's `slopDetector.pythonPath`)
  to agents in the editor; VS Code asks you before it starts the server. It
  runs `slopDetector.pythonPath -m slop_detector.cli mcp` and needs
  `pip install "ai-slop-detector[mcp]"` (Python 3.10+). Older VS Code
  versions keep every other feature.
- **Claude Code** reads `.mcp.json`: **Set Up MCP for Claude Code (.mcp.json)**
  adds the server to the folder's `.mcp.json` when you run it; other servers
  stay, an existing `ai-slop-detector` entry is never replaced, and the file
  is left alone if it changed while you decided or links outside the folder.
- With a 3.20 or newer backend the copied task tells the agent to pass one
  config (`slopDetector.configPath`, else the project's `.slopconfig.yaml`) as
  `config_path` to the work order, snapshot and prove, so all three measure
  alike. With an older backend `slop_snapshot` and `slop_prove` read the
  project's own `.slopconfig.yaml`, so their findings can differ from a
  `slopDetector.configPath` scan; the copied task says so.
- With a 3.23.1 or newer backend, `prove` can name a JS/TS fix a fix
  candidate: it finds the finding's function again in the same file (by
  qualified name such as `Orders.save`, not full symbol resolution) and, for
  a review candidate, checks that its rule judged that function again.
  Otherwise the item is held with the reason (`symbol_removed`,
  `symbol_ambiguous`, `symbol_unverifiable`, `rule_not_decided`); Show Fix
  Loop lists what each reason means. With a 3.24.2 or newer backend and its
  `[go]` extra, a Go fix is checked by function too (`Store.Close`). Rust fixes
  stay held.
- With a 3.25 backend, `prove` also holds a finding that went away while the
  code still does nothing (`does_nothing`: an empty function that got a
  decorator, an error dropped in another way), and looks a gone Python finding
  up in the original file in git. This extension reads the snapshots of 3.25;
  3.24.2 and older versions of it do not. Update both together.
- `REVIEWABLE` is a candidate for you to review, not an approval.
- **Show Fix Loop** (3.20) shows a prove receipt you pick, read-only: whether
  the snapshot and verify record you pick declare its snapshot digest (a
  reference match, not a check that the files are authentic), what the
  receipt holds by decision or rejects, how many fix candidates were confirmed in
  the original file and how many were not checked (not verified), the new findings, any measurement
  change (with a 3.23.1 backend, what each item held by it would compare to,
  listed as advice, not a verdict), the changed items, all items and the receipt's limits. Files whose
  real path is outside the workspace are refused; nothing is edited or approved.

The reports need the backend 3.14 or newer; an older backend gets a message
saying so.

---

## Commands (`Ctrl+Shift+P`, then "SLOP")

| Command | What it does |
|---|---|
| Analyze Current File | Analyze the active file |
| Analyze Workspace | Analyze every supported file; pick a file to open |
| Export Report (HTML / PDF / Markdown / AI work order / AI JSON Lines) | Write a report (see above) |
| Open Report in VS Code | Show the HTML report in a tab |
| Show 4D Breakdown (why not 0.0) | Penalty attribution: why the score is not 0 |
| Show Cleanup Plan | Confidence-ranked cleanup families (dead code, duplicates, unused dependencies, ...) |
| Show Pulse Dashboard (health + hotspots) | Project health and priority hotspots |
| Show Changed-Code Review (diff-aware) | Findings in changed code only |
| Auto-Fix Detected Issues (deprecated, unverified edits) | Line edits nothing verifies (or a dry-run preview); use Fix with Agent for a checked fix |
| Show Gate Decision | The verdict of the gate CI uses (`--ci-mode hard`) on the active file: PASS, WARN or FAIL, with the score |
| Run Cross-File Analysis | Import cycles, duplicates, hotspots |
| Show File History / Show History Trends | Scores over time, as a table in the Output panel |
| Export History to JSONL | Every recorded run, one line each |
| Bootstrap .slopconfig.yaml | Write a config for the project |
| Run Self-Calibration | Suggest weights from your history |
| Install Git Pre-Commit Hook | Scan the staged `.py` files with `--ci-mode hard` before each commit; a hook another tool installed is left as is, and a hooks directory outside the workspace folder (`core.hooksPath`, a worktree) is used only after you confirm |
| Add Module to phantom_import_allowlist | The Quick Fix of a `phantom_import` finding: hides it, not a fix |
| Add File to .slopconfig.yaml Ignore | The Quick Fix that leaves a file out of every scan: hides its findings, not a fix |
| Copy Work Order Item for an AI Agent | The hover links Fix with Agent and Copy for review (see above) |
| Set Up MCP for Claude Code (.mcp.json) | Add the backend's MCP server to a folder's `.mcp.json` (see above) |
| Show SLOP Output Panel | The log of every backend call |
| Refresh Issues | Analyze the workspace again |

---

## Installation

Search **AI SLOP Detector** in the Extensions view, or:

```
ext install Flamehaven.vscode-slop-detector
```

From a `.vsix` file:

```bash
code --install-extension ai-slop-detector-<version>.vsix
```

## Requirements

- **Python 3.8+** with `ai-slop-detector` installed in the interpreter VS Code uses:

```bash
pip install ai-slop-detector          # core
pip install "ai-slop-detector[js]"    # + JS/TS tree-sitter patterns (Python 3.10+)
pip install "ai-slop-detector[go]"    # + Go syntax tree (Python 3.10+); without it Go is read by regex
pip install "ai-slop-detector[rust]"  # + Rust tree-sitter parsing (Python 3.10+)
pip install "ai-slop-detector[full]"  # JS/TS extra + REST API dependencies (Python 3.10+)
```

- Set `slopDetector.pythonPath` when that interpreter is not `python` on `PATH`.
- The MCP server for agents needs `pip install "ai-slop-detector[mcp]"` (Python 3.10+) and VS Code 1.101+ (Claude Code: any version, through `.mcp.json`).
- Review candidates, the reports, the work order and the changed-file
  marking need the backend 3.14 or newer; with an older backend the
  extension shows the pattern findings only.
- PDF reports need Chrome, Edge or Chromium installed.

The extension talks to the backend through the bundled `ai-slop-detector`
npm package; it does not reimplement the analysis.

---

## Settings

Open Settings (`Ctrl+,`) and search **SLOP Detector**, or edit `settings.json`:

```jsonc
{
  "slopDetector.enable": true,
  "slopDetector.analyzeOnOpen": true,          // analyze a file when it is opened
  "slopDetector.lintOnSave": true,
  "slopDetector.lintOnType": false,            // 1.5 s after you stop typing
  "slopDetector.highlightLines": true,         // tint flagged lines, frame the cursor line
  "slopDetector.showInlineWarnings": true,     // the finding at the end of its line
  "slopDetector.showHollowCandidates": true,   // review candidates: hollow code, docstring promises (backend 3.14+)
  "slopDetector.workOrderMode": "auditor",     // the copied work order: "auditor" or "agent"
  "slopDetector.enableCodeLens": true,
  "slopDetector.failThreshold": 50.0,          // score >= 50: the file summary is an Error
  "slopDetector.warnThreshold": 30.0,          // score >= 30: a Warning
  "slopDetector.pythonPath": "python",
  "slopDetector.configPath": "",               // a .slopconfig.yaml (optional)
  "slopDetector.recordHistory": true,          // keep scores in ~/.slop-detector/history.db
  "slopDetector.domain": "",                   // domain profile for --init
  "slopDetector.phantomImportAllowlist": []    // module names phantom_import skips
}
```

### Score bands

| Status | Score |
|---|---|
| CLEAN | < 30 |
| SUSPICIOUS | 30 - 49 |
| INFLATED_SIGNAL | 50 - 69 |
| CRITICAL_DEFICIT | >= 70 |

A band measures the score. A file can be CLEAN and still have findings; the
editor shows them either way.

### `phantom_import` and your own modules

Sibling `.py` files of a script outside a package, which import each other
without a `pyproject.toml` or an `__init__.py`, are found automatically.
Inside a regular package (a directory with `__init__.py`), `import name` is
an absolute import: a sibling `name.py` does not answer it (backend 3.18),
so write `from . import name` for the sibling. If a module of yours is still
reported, use the Quick Fix **Allowlist '<module>'** in Problems, or add it to
`.slopconfig.yaml`:

```yaml
phantom_import_allowlist:
  - my_local_module
```

---

## Pattern reference

The maintained catalog, with each rule's severity, is
[docs/PATTERNS.md](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/docs/PATTERNS.md) (57 rules). Use the `pattern_id`
as the Problems filter.

**Placeholder / stub** (Python): `pass_placeholder`, `ellipsis_placeholder`,
`not_implemented`, `return_none_placeholder`, `return_constant_stub`,
`return_input_stub`, `interface_only_class`, `empty_except`, `todo_comment`,
`fixme_comment`, `hack_comment`, `xxx_comment`

**Structural and complexity** (Python): `bare_except`, `mutable_default_arg`,
`star_import`, `global_statement`, `ignored_parameter`, `failure_as_success`,
`god_function` (over 50 logical lines or cyclomatic complexity over 10),
`dead_code`, `deep_nesting`, `nested_complexity`, `placeholder_variable_naming`,
`lint_escape` (`# noqa`, `# type: ignore`, `# pylint: disable`)

**Imports** (Python; backend 3.18 judges an import by the distribution that
provides it): `phantom_import` (no installed distribution, declaration or known
provider supplies the name; HIGH at most), `undeclared_dependency`,
`undeclared_optional_dependency`, `runtime_unavailable_dependency`,
`declared_outside_primary_metadata`, `provider_conflict`, `phantom_member`

**Clones** (Python): `exact_duplicate_pair`, `function_clone_cluster`

**Other languages' idioms in Python**: `js_push`, `java_equals`, `ruby_each`,
`csharp_length`, `go_println`, `php_strlen`

**JS/TS**: `js_var_usage`, `js_console_log`, `js_any_type`, `js_empty_arrow`,
`js_double_equals`, `js_god_function`, `js_dead_code`, `js_callback_hell`

**Go** (`.go`, any install; with a 3.23.2 or newer backend `ai-slop-detector[go]` reads
the syntax tree): `go_empty_func`, `go_panic`, `go_fmt_print`,
`go_ignored_error`, `go_todo_comment`, `go_god_function`

**Rust** (`.rs`, any install; `ai-slop-detector[rust]` adds tree-sitter): `rust_todo_macro`,
`rust_unimplemented_macro`, `rust_dbg_macro`, `rust_todo_comment`

**Hollow review candidates** (backend 3.14+, not scored):
`success_without_effect`, `input_never_used`, `effect_never_runs`,
`failure_reported_as_success`, `success_ignores_outcome`,
`finally_return_hides_failure`, and `claim_without_mechanism` (a docstring
promise the body cannot keep)

---

## Development

```bash
cd vscode-extension
npm ci
npm run check      # type check
npm run bundle     # out/extension.js
```

Package the vsix with the links of this README resolved against this folder
(vsce's default base is the repository root):

```bash
BASE="$(node -p "require('./package.json').repository.url")/blob/main/$(basename "$PWD")"
npx vsce package --baseContentUrl "$BASE" --baseImagesUrl "$BASE"
```

Press **F5** for an Extension Development Host. A development build says so
in the status bar (`SLOP: Ready (dev build)`) and in the **SLOP Detector**
output channel, which logs every backend call.

---

## Changes

See the [CHANGELOG](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/CHANGELOG.md).

## License

MIT, see [LICENSE](https://github.com/flamehaven01/AI-SLOP-Detector/blob/main/vscode-extension/LICENSE)
