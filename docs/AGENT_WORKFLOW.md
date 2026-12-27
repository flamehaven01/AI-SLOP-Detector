# Agent Workflow

AI-SLOP-DETECTOR is most useful to agents when it is treated as a structured
review loop, not as a last-minute lint step.

The goal is simple:

1. generate or edit code
2. run a structured review
3. inspect evidence and action classes
4. apply safe changes
5. hand the result to a human reviewer with better context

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
verified: name it and leave it to a person. `HOLD` is a result, not a tool error. Scan the work order, the snapshot and `prove` with the
same config: `snapshot` and `prove` take `--config` (3.20), `SLOP_CONFIG` wins
over it, and a different config makes the receipt `HOLD` with
`measurement_changed`. Never install or declare a package because of an import
finding alone. Details: [AI_WORK_ORDER.md](AI_WORK_ORDER.md).

---

## Recommended Loop

### 1. Generate or edit code

An agent writes or modifies code in the target repository.

### 2. Run a project review in JSON

Use the canonical review surface:

```bash
slop-detector review . --format json
```

Node-first workflows can use the npm wrapper (`ai-slop-detector` on npm, same version as the PyPI release):

```bash
npx ai-slop-detector review . --format json
```

Or the programmatic API:

```ts
import { reviewChanges } from "ai-slop-detector";

const review = await reviewChanges(process.cwd());
```

### 3. Inspect the returned evidence

For changed-code review, agents should prioritize:

- `verdict`
- `attribution.introduced_files`
- `targets`
- `actions`
- `findings`

For a baseline `scan`, inspect the report boundary before acting:

- `finding_summary` for aggregate finding counts and severities
- `scan_coverage` for analyzed, excluded, and unsupported files
- `ml_scoring` for the optional ML capability state

For cleanup workflows, inspect:

- `issues`
- `confidence`
- `action_class`
- `evidence`

### 4. Apply only bounded fixes

Safe examples:

- remove unused imports
- reduce obvious duplication
- simplify placeholder branches
- remove stale suppressions

Unsafe examples:

- changing architectural boundaries without context
- deleting high-churn files solely from low-coverage heuristics
- treating `needs_review` findings as auto-fixable

### 5. Re-run health or cleanup

After a patch, the agent should confirm the effect:

```bash
slop-detector pulse . --format json
slop-detector sweep dead-code . --format json
```

Programmatic API:

```ts
import { computeHealth, runCleanupFamily } from "ai-slop-detector";

const health = await computeHealth(process.cwd());
const deadCode = await runCleanupFamily("dead-code", process.cwd());
```

### 6. Escalate with evidence

The final handoff to a human reviewer should include:

- what changed
- what command was run
- what verdict or score changed
- which findings remain
- which findings were intentionally not auto-fixed

---

## Command Selection

Use the smallest surface that matches the job:

- `scan`
  - full file/project analysis
  - use when the agent needs the complete core report
- `review`
  - changed-code review
  - use for PR-oriented workflows
- `pulse`
  - health and next-action targeting
  - use when the agent asks “what should I fix first?”
- `sweep <family>`
  - cleanup-family focused action planning
  - use for dead code, duplication, dependency hygiene, or boundaries
- `explain`
  - mitigation text
  - use when the agent needs human-readable remediation guidance
- `mcp`
  - use when the host tool speaks MCP: `slop-detector mcp` (or `slop-mcp`) is an MCP stdio server on the official MCP SDK; it needs the `[mcp]` extra on Python 3.10+ (`pip install 'ai-slop-detector[mcp]'`) and exits with an error without it. Every path a tool reads or writes stays inside `--root` (default: the working directory); the tools give the AI report, the work order and the snapshot / prove loop. Since 3.22 every scanning tool reads one config per request: `SLOP_CONFIG`, then `config_path`, then the project's `.slopconfig.yaml`.

---

## Recommended JSON-First Paths

### Review path

```bash
slop-detector review . --format json
```

Best when:

- patch review
- CI evidence
- agent-generated code validation

### Health path

```bash
slop-detector pulse . --format json
```

Best when:

- backlog prioritization
- hotspot targeting
- deciding next repair order

### Cleanup path

```bash
slop-detector sweep dead-code . --format json
slop-detector sweep dupes . --format json
slop-detector sweep unused-deps . --format json
```

Best when:

- planned cleanup passes
- staged refactors
- repository hygiene maintenance

---

## Agent Rules

- Prefer `--format json` or `--json` for machine consumption.
- Treat `confidence` as prioritization guidance, not permission for blind
  deletion.
- A score is not a verdict: use `--ci-mode` for a gate and `prove` for a fix.
- Re-run after modifications instead of assuming the first diagnosis remains
  correct.
- Do not infer that `clean` means “complete” or “safe”; it only means the
  measured structural signals are currently acceptable.
- Use `--include-tests` only when test-file findings are relevant; it does not
  override user ignores or build-artifact exclusions.

---

## Minimal Example

```ts
import {
  reviewChanges,
  computeHealth,
  runCleanupFamily,
} from "ai-slop-detector";

const review = await reviewChanges(process.cwd());
if (review.verdict !== "pass") {
  const cleanup = await runCleanupFamily("dead-code", process.cwd());
  const health = await computeHealth(process.cwd());
  console.log({
    reviewVerdict: review.verdict,
    cleanupIssues: cleanup.summary.issue_count,
    nextTargets: health.targets.slice(0, 3),
  });
}
```
