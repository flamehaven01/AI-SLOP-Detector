# Claude Code Skill — AI-SLOP Detector

This document explains how to use AI-SLOP Detector as a Claude Code skill
without drifting into an older, pre-canonical CLI model.

The skill is most useful when it is treated as a **JSON-first structural review
loop**:

`generate/edit -> review -> inspect evidence -> apply bounded fixes -> pulse/sweep -> human handoff`

---

## Why Use the Skill

Running the CLI directly gives you raw text or JSON.

The skill adds the missing workflow layer:

| Raw CLI | With Skill |
|---|---|
| Raw output | Interpreted review loop |
| Single-shot execution | Re-run discipline after each patch |
| No fix boundary | Safe vs unsafe fix guidance |
| No prioritization advice | `review`, `pulse`, and `sweep` routed by job type |
| Easy to overreach | Explicit human handoff boundary |

This is the main value: the skill keeps the agent from treating static-analysis
output as permission for blind edits.

---

## Install

Skill files:

```bash
cp -r claude-skills/slop-detector ~/.claude/skills/
```

Python core:

```bash
pip install ai-slop-detector
pip install "ai-slop-detector[js]"   # optional JS/TS tree-sitter parsing (Python 3.10+)
pip install "ai-slop-detector[go]"   # Go tree-sitter parsing (Python 3.10+); without it Go is read line by line
pip install "ai-slop-detector[rust]" # optional Rust tree-sitter parsing (Python 3.10+; .rs files are scanned without it)
```

The CLI analyzes one JS/TS, Go or Rust file directly (`slop-detector scan lib.rs`).

Optional Node-first wrapper (`ai-slop-detector` on npm, same version as the PyPI release):

```bash
npm install --save-dev ai-slop-detector
```

Verify:

```bash
slop-detector --version
npx ai-slop-detector --version   # only with the wrapper installed as above
```

---

## Canonical Command Surface

The preferred stable CLI surface is:

```bash
slop-detector scan <target>
slop-detector review <target>
slop-detector pulse <target>
slop-detector sweep <family> <target>
slop-detector explain <identifier>
slop-detector snapshot <target> -o before.json
slop-detector prove <target> --before before.json
```

Legacy forms such as `--project`, `audit`, `health`, or historical `/slop*`
framing may still appear in older docs, but they are not the preferred model for
new agent workflows.

---

## Working findings one at a time: the AI work order

To fix findings, read the work order rather than the full scan JSON: it is several
times smaller and binds every item to its file's SHA-256.

```bash
slop-detector scan . --format ai-md --ai-mode auditor -o work-order.md  # read-only: verify each item
slop-detector scan . --format ai -o report.jsonl                         # the same items as JSON Lines
slop-detector explain <rule>                                             # what the rule asks, when to ACK or REJECT
```

For each item, answer the rule's VERIFY question, then ACK (fix) or REJECT it with
the reason; a REJECT with evidence is a result, not a failure. A finding that
disappears is not proof of a fix: a suppression comment, an `fp:` declaration, a
disabled rule, an ignored file or a file that no longer parses removes it too.
Take a snapshot before the fix and let `prove` compare after it:

```bash
slop-detector snapshot . -o before.json                 # before the fix
slop-detector prove . --before before.json --format md  # after it: REVIEWABLE or HOLD, with the reasons
```

`REVIEWABLE` means a candidate for a person to review; `prove` never runs the tests
and never approves a fix. Report the receipt's `origins` with it: a fix candidate
counted under `NOT_CHECKED` was not looked up in the original file, so it is not
verified: name it and leave it to a person. `HOLD` is a result, not a tool error. Never install or declare a package because of an import
finding alone. Details: [AI_WORK_ORDER.md](AI_WORK_ORDER.md).

---

## Recommended Agent Loop

### 1. Start with `review` for changed-code work

```bash
slop-detector review . --format json
```

Inspect first:
- `verdict`
- `should_fail_build`
- `attribution`
- `targets`
- `actions`
- `findings`

For a baseline `scan`, also inspect `finding_summary`, `scan_coverage`, and
`ml_scoring`. A `clean` weighted score is not a claim that no independent
pattern findings exist or that all files were analyzed.

Use this when the task is:
- PR review
- patch validation
- “did my change make things worse?”

### 2. Use `pulse` for prioritization

```bash
slop-detector pulse . --format json
```

Inspect first:
- `summary`
- `targets`
- `signals`

Use this when the task is:
- backlog prioritization
- hotspot targeting
- deciding what to fix next

### 3. Use `sweep` for bounded cleanup planning

```bash
slop-detector sweep dead-code . --format json
slop-detector sweep dupes . --format json
slop-detector sweep unused-deps . --format json
slop-detector sweep stale-suppressions . --format json
slop-detector sweep boundary-violations . --format json
```

Inspect:
- `issues`
- `confidence`
- `action_class`
- `evidence`

Use this when the task is:
- staged cleanup
- dependency hygiene
- duplicate reduction
- boundary review

### 4. Use `scan` only when you need the full baseline

```bash
slop-detector scan . --format json
```

Use this when the task is:
- first-pass baseline analysis
- single-file investigation
- “show me everything” debugging

### 5. Re-run after changes

Never claim improvement without a second run, and never claim a fix without
`prove` against the snapshot taken before the edit (a finding count that dropped
is not proof of a fix):

```bash
slop-detector review . --format json
slop-detector pulse . --format json
```

The skill should treat the second run as required evidence, not optional polish.

---

## Safe vs Unsafe Fix Boundaries

Safe agent targets:
- remove unused imports
- reduce obvious duplicate functions
- simplify placeholder-only branches
- remove stale suppressions

Unsafe without human confirmation:
- deleting `needs_review` cleanup findings automatically
- rewriting architectural boundaries
- removing files based only on low coverage or low churn
- interpreting `clean` as “works correctly”
- treating an unavailable ML capability as a passing ML signal

The product is deterministic in its core scoring path, but the skill must still
respect the difference between:
- **measurement**
- **action planning**
- **enforcement**

Those are separate layers by design.

Use `--include-tests` only when test-file findings are in scope. It includes
the built-in test-file exclusions only; configured ignores and artifact
exclusions remain in force.

---

## Node Surfaces

Node wrapper (installed from the repository's `npm-wrapper/`, see above):

```bash
npx ai-slop-detector review . --format json
npx ai-slop-detector pulse . --format json
npx ai-slop-detector sweep dead-code . --format json
```

Programmatic Node API:

```ts
import {
  reviewChanges,
  computeHealth,
  runCleanupFamily,
  scanProject,
} from "ai-slop-detector";
```

Typed contracts:

```ts
import type {
  ReviewOutput,
  HealthOutput,
  CleanupOutput,
  ScanOutput,
} from "ai-slop-detector/types";
```

MCP: `slop-detector mcp` (or `slop-mcp`) is an MCP stdio server on the official MCP SDK.
It needs the `[mcp]` extra on Python 3.10+ (`pip install 'ai-slop-detector[mcp]'`);
without it the command exits with an error. Every path a tool reads or writes
stays inside `--root` (default: the working directory), and so does the config
a scan reads, `SLOP_CONFIG` included. Tools: `slop_ai_report`,
`slop_work_order`, `slop_snapshot` and `slop_prove` (the fix loop), plus
`slop_analyze_file`, `slop_analyze_project` and `slop_schema`. On connect the
server tells the agent the order: the AI report's summary, one finding at a
time, snapshot, fix, prove (the work order is every finding at once). Every
scanning tool reads one config, in the CLI's order: `SLOP_CONFIG`, else
`config_path`, else the project's `.slopconfig.yaml` (since 3.22; on an older
server the work order reads a config only from `config_path`, so pass the same
one to the work order, snapshot and prove).

---

## Enforcement

A build verdict is a separate surface:

```bash
slop-detector scan . --ci-mode hard
```

The skill should never treat review or cleanup scores as a build verdict or an
approval by themselves.

---

## Legacy Note

Older versions of this skill documented:
- `/slop`
- `/slop-file`
- `/slop-gate`
- `/slop-delta`
- `/slop-spar`

That older framing mixed current product behavior with historical workflow
aliases. The modern recommendation is simpler:

- `review` for changed-code evidence
- `pulse` for prioritization
- `sweep` for cleanup planning
- `scan` for full baseline analysis
- `snapshot` and `prove` for checking a fix

If you still expose custom slash commands in a host tool, map them to those
canonical commands rather than documenting a separate behavior model.
