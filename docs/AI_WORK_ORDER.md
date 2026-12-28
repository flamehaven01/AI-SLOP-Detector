# AI work order (`--format ai-md`)

The AI work order is a Markdown document written for an AI agent or reviewer,
not for a person skimming a report. It holds everything an agent needs to
verify each item, fix or reject it, prove the fix and report back, and it
states what the agent may and may not do. It is built from the same records as
the AI report (`--format ai`, JSON Lines), so both have the same items, ids and
bindings.

| Output | Reader | Use it for |
|---|---|---|
| terminal, `report.md`, `report.html`, `report.pdf` | a person | what matters in one screen; see [REPORTS.md](REPORTS.md) |
| `--format ai` (`ai-report.jsonl`) | a program | one validated JSON record per item |
| `--format ai-md` (`ai-report.md`) | an agent | a work order: rules, evidence and a response form in one document |
| `--json` (`scan.json`) | a program | the full result |

## Producing it

```bash
# auditor work order (the default mode): evidence excerpts, read-only
slop-detector --project . --format ai-md -o ai-report.md

# agent work order: no code copied, holds until its preconditions pass
slop-detector --project . --format ai-md --ai-mode agent -o ai-work.md

# auditor work order within an estimated token budget
slop-detector --project . --format ai-md --ai-token-budget 32000 -o ai-report.md

# every output at once; the bundle writes the auditor work order
slop-detector --project . --report-dir slop-report
```

The work order for `examples/demo_project` is reproduced in part below.

## Two modes from the same records

| | auditor (default) | agent |
|---|---|---|
| purpose | evaluate the evidence of each item | verify, fix or reject, prove and report each item |
| authority | read-only: no file of the target is changed, no code or test from it is run | none granted by the document: changes need the operator's approval for this work order |
| code | the analyzed code of each item's span, with line numbers | none copied; each item names the span to open and the check to make first |
| preconditions | none | P1-P4 (below), each starting `NOT-MEASURED` |
| allowed | read, judge each item TP / FP / UNSURE | after P1-P3 pass: edit inside the item's span, add a test that proves the fix (run the target's tests only after P4 passes), reword a docstring for `claim_without_mechanism`; splitting across files or changing dependencies needs a decision first |

Agent preconditions:

```
P1 the target repository is readable at the paths of this document NOT-MEASURED
P2 sha256 of the file of every worked item equals its bound_to NOT-MEASURED
P3 the operator approved changes to the target for this work order NOT-MEASURED
P4 an approved test profile exists (needed only to run the target's tests) NOT-MEASURED
rule: each precondition starts NOT-MEASURED; P1-P3 FAIL or NOT-MEASURED -> HOLD every item, do not partially proceed; P4 FAIL or NOT-MEASURED -> run no test of the target (tests stay NOT-MEASURED); editing, snapshot and prove are still allowed
```

The detector does not measure P1-P4; the agent or its operator does. Both
modes print the same items, ids, bindings, score, measurement table, rules,
backlog and response form.

## Layout

| Section | Tag | Content |
|---|---|---|
| header | | the format (`ai-slop-work-order/2`, items from `ai-slop-report/1` records), tool and engine version, target, score, item counts, the ruleset id and digest, the mode |
| CONTRACT | `[FORMAT]` | precedence, tag meanings, empty values, the per-item loop, how an item is invalidated, how a fix is proved |
| AUTHORITY, PRECONDITIONS | `[NORM]` | what the mode allows; the agent's P1-P4 |
| HARD-STOP, FORBID, INVARIANTS, ALLOWED | `[NORM]` | when to stop, what never to do (suppression comments, threshold or config changes, deleting a function to make its item vanish), what always holds |
| LIMITS | `[FACT]` | what the document cannot show |
| MEASUREMENT | `[FACT]` | per channel: state and denominator (files, functions, docstring promises); per JS/TS, Go or Rust language a `reader:` row: the mode and the files read with and without the syntax tree, with the reasons (3.23.2) |
| RULES | `[NORM]` | one VERIFY question per rule present in the work order |
| FILES | `[FACT]` | every file of the work order once: `B01`, its scan-time SHA-256 and its binding; items point to their file's row |
| WORK-ORDER | | families in order (critical, high, review candidates, medium, low); in each family, one block per item |
| BACKLOG | | items beyond `--ai-limit` or below the token budget, one index line each |
| RESPONSE-FORM | `[FORMAT]` | one line per item worked, then a summary line |

Tags: `[FACT]` is measured by the detector; `[DERIVED]` is the detector's fix
direction (advisory); `[NORM]` is a rule for the agent; `[NULL]` is measured as
nothing. An empty value is never left blank: it reads `NOT-MEASURED`,
`NOT-APPLICABLE: <why>` or `MISSING`.

## One item

```
## FILES [FACT]
- B01 binding:MATCH sha256:df9a47d1...de64b48a file:orders/pricing.py

## WORK-ORDER
### G03 REVIEW_CANDIDATE claim_without_mechanism review | items 1
family [FACT]: same kind, rule, severity, fix, channel and evidence shape: total_parallel: promises <n> (parallel); no call that could run concurrently
channel [FACT]: MEASURED
fix [DERIVED]: implement the mechanism, or change the docstring to what the function does

#### W03 C56ca6a2c17eb REVIEW_CANDIDATE claim_without_mechanism review
at [FACT]: orders/pricing.py:7
locator [FACT]: (the symbol itself) semantic_key=8ba21dc309b8b5f1
bound_to [FACT]: B01 (the file is the content the scan analyzed)
evidence [FACT]: total_parallel: promises "Sum the order values in parallel." (parallel); no call that could run concurrently
promise [FACT]: "Sum the order values in parallel." (docstring line 8, parallel; basis no_concurrent_call)
verify [NORM]: the body needs a concurrent call (pool, thread, process, task) or an await; found: no call that could run concurrently. ACK: implement the mechanism, or change the docstring to what the function does; REJECT: name the mechanism the detector missed (file:line)
span [FACT]: orders/pricing.py:7-12 `total_parallel`
 7| def total_parallel(values):
 8|     """Sum the order values in parallel."""
 ...
```

(The SHA-256 is shortened here; the document prints all 64 characters. A
path comes last on a FILES row and an index line, since it may hold spaces.)

- **id**: `F` for a pattern finding, `C` for a review candidate, then 12 hex
  characters of the SHA-256 of the semantic key and the locator.
- **semantic_key**: what the item is: kind, rule, file path, enclosing symbol,
  subject (the parameter, module, member or clone group it names) and the text
  of its line. It has no line number, so blank lines and comments added
  elsewhere keep the id.
- **locator**: which copy, in this snapshot: the statement path inside the
  symbol (`body[0]/handlers[0]`). A comment is addressed by the statement after
  it (`body[1]~before0`) or before it (`~after<k>`), and a decorator line by
  the definition and its place among the decorators
  (`body[1]/decorator_list[0]`). Two identical blocks in one function get
  different locators. Lines with the same text inside one statement or
  decorator whose items would share an id add their order (`body[1]#2`).
  JS/TS, Go and Rust items use the line, so a
  line shift moves them; two findings of one rule on one line add the column
  (JS/TS and Rust, `L38C12`) or their order on the line (Go, `L7#2`).
- **cause_key** (in the JSON Lines record): kind, rule, path, symbol and
  subject without the line's text; a reworded TODO keeps it.
- Any other two items with the same id (for example two findings of one rule
  on one line) are a defect: the report fails closed instead of numbering
  them.

## Families

Items are grouped for display: a family holds the items that share kind,
rule, severity, fix, channel state and evidence shape (the evidence sentence
with quoted names and numbers replaced, so `returns constant 0.1` and
`returns constant 0.3` share a shape and `returns constant 'x'` does not).
Severity stands in for a fix-risk tier, which the detector does not compute
yet. The family header states the shared fix and channel once; every item
keeps its own block (id, location, locator, binding, evidence, promise,
code), its own verdict and its own response line. One component differing
makes another family.

The work order is lossless, and the renderer checks it before writing:
reading the document back, every item appears exactly once and every field
it shows equals its record: in an item block the kind, rule and severity,
the file and line, the locator and semantic key, the evidence and the
promise; on an index line the severity, rule, file and line. Each is bound to
its file's scan-time hash through FILES, under a family whose fix and channel
are its own, and the family counts add up. A document that fails any of these is refused (`the work
order is not lossless`), and nothing is written.

## Bound to the scanned bytes

Each file's SHA-256 is taken from the bytes the scan analyzed, at scan time
(`source_sha256`, with `content_origin` `file_bytes` or `string_utf8`). The
work order never reads the file again to fill it in.

| binding | meaning | the item |
|---|---|---|
| `MATCH` | the file on disk still has the scanned content | shown with its code (auditor) |
| `VOID HOLD` | the file changed after the scan | no code shown; HOLD it, re-scan |
| `MISSING HOLD` | the result has no scan-time hash (an older cached result) | no code shown; HOLD it, re-scan |

A cache hit is used only when its stored hash equals the file's current hash.

## Proving a fix

A finding that disappeared is not proof of a fix. Take a snapshot before the
fix and let `prove` compare after it:

```bash
slop-detector snapshot . -o before.json
# ... fix the code ...
slop-detector prove . --before before.json --format md   # or --format json -o receipt.json
slop-detector prove . --before before.json --decisions verify.json   # with the ACK / REJECT record
```

Both commands are read-only: they write no cache or history and run nothing in
the project; the only file they write is the `-o` output, and an existing file
there is replaced only when it is a snapshot or a receipt, and never the one
given to `--before`. `prove` exits 0 when
the receipt is `REVIEWABLE`, 1 when it is `HOLD`, and 2 when it refuses an input
(a snapshot that is malformed, truncated, edited without its digest, of a
version before 3.25.0, or of a project with no file in common, or whose scores
do not follow from its own findings and values; a verify record for another snapshot; an `-o`
path that is an existing file of another kind); then no receipt is written.
Over MCP the same loop is `slop_snapshot` and `slop_prove`; `slop_prove` keeps
the receipt in a file only when it is given `output` (same overwrite rule).
Both read the project's `.slopconfig.yaml`; `--config FILE` (MCP: `config_path`)
scans with that file instead, and `SLOP_CONFIG` still wins over both (see
docs/CONFIGURATION.md). Pass the same config to snapshot and prove: a different
one makes the receipt `HOLD` with `measurement_changed`. Over MCP every
scanning tool (`slop_work_order`, `slop_ai_report`, `slop_analyze_*`,
`slop_snapshot`, `slop_prove`) reads the same config in that order (since 3.22;
on an older server the work order, AI report and analyze tools read a config
only from `config_path`, so pass the same one to all of them). Over MCP the
config a scan reads, `SLOP_CONFIG` and a discovered `.slopconfig.yaml`
included, must be inside the server's root, links resolved.

Before it compares anything, `prove` checks the snapshot itself (since 3.25.0).
The snapshot keeps the score of each Python file, the values it came from and
the weights; `prove` computes the score again and refuses a snapshot
that does not add up, such as one where a finding was added by hand and the
score was not. This shows that the numbers agree with each other, not that the scan
found everything. JS/TS, Go and Rust files have no such check yet.

Reading the receipt:

- `acceptance`: `REVIEWABLE` when at least one item is `FIXED_CANDIDATE` and
  nothing is held; a candidate for a person to review, never an approval. Any
  reason below makes it `HOLD`.
- `items`: each item of the snapshot with its `state` and `reason`:

  | state | reason | meaning |
  |---|---|---|
  | `FIXED_CANDIDATE` | `finding_gone` | the finding is gone from code that changed, measured the same way |
  | `PERSISTS` | `same_id` / `moved` | the finding is still there |
  | `HOLD` | `suppressed` | a new suppression comment, with or without a rule name, or `@slop.ignore` covers it, or its function still suppresses the same rule (a suppression moved inside the function cannot be told from a kept one, so a real fix next to one is held too); since 3.24.2 also a Python finding whose function or class was newly made an interface (`ABC`, `Protocol`, `@abstractmethod`, a subclass in the file that overrides it), because the rules exempt an interface (a real fix made in the same change is held too) |
  | `HOLD` | `fp_declared_pending_review` | a new `fp:` declaration covers it; a person decides |
  | `HOLD` | `symbol_removed` | its function or class was deleted or renamed (for JS/TS since 3.23.1: also moved into another function, class or object, or rewritten as another kind of function, such as a declaration as an arrow function; JS/TS names are qualified, such as `Orders.save` or `api.save`; for Go since 3.24.2: also moved to another file or another receiver type; since 3.25.0 a JS/TS function in parentheses or a type assertion keeps its name, one passed to another call, such as `memo(...)`, does not; a method is named by its receiver type and name, such as `Store.Close`, without the pointer and the type parameters) |
  | `HOLD` | `not_measured` | the file no longer parses, or a rule or channel failed on it; for a JS/TS review candidate, also when its hollow checks did not run on the file now (turned off, no parser, a parse error) |
  | `HOLD` | `not_in_original` | since 3.25.0: the finding is gone, but the original file, read from git by its SHA-256, gives other values than the snapshot, or (Python, scanned again) never had it. For JS/TS and Go only the functions around the findings are compared |
  | `HOLD` | `does_nothing` | since 3.25.0, Python, JS/TS and Go: the finding is gone, but its function still does nothing, or the error is still dropped (a decorator, a docstring, `if True: pass`, `x = None` or `contextlib.suppress` in place of the empty code; `r = None` or an empty `catch` in place of an answer of success). A function meant to be empty is held too: a person confirms it |
  | `HOLD` | `file_unchanged` | the finding is gone but its file did not change |
  | `HOLD` | `measurement_changed` | the configuration, the analyzed files or the environment changed (since 3.23.1 the item keeps `comparison`, see below) |
  | `HOLD` | `reworded` / `ambiguous` | the same violation is still there, or which copy went is unknown |
  | `HOLD` | `symbol_ambiguous` | a finding is gone, but its function is one of several with the same name (Python since 3.24.1: and fewer of them are left, such as a deleted property setter; JS/TS and Go: before or after the change, such as two `init` functions in a Go file, or the snapshot cannot tell which function holds its line) |
  | `HOLD` | `symbol_unverifiable` | a finding is gone, but whether its function still exists, or still does nothing, cannot be checked: always for Rust; for JS/TS and Go when the parser is not installed, the file does not parse cleanly (also for a finding outside any function), the finding sits in an anonymous function (in Go: a function literal outside any function) or in a method of an unnamed object, a function of the file hangs on a statement of a kind the check does not know (since 3.25.0), or the snapshot has no names (JS/TS: 3.23.0 or earlier; Go: 3.24.1 or earlier) |
  | `HOLD` | `rule_not_decided` | a JS/TS review candidate is gone, but its rule no longer applies to its function (for example, its `try` was removed, or a declaration became an arrow function that the rule does not read) or could not decide it now |

- `origin` (since 3.25.0), on a `FIXED_CANDIDATE`: `CONFIRMED` when the original
  file, read from git, has the finding; `NOT_CHECKED` when git does not have
  that file, for a language other than Python, or for a rule that also reads
  other files or the installed packages. **`NOT_CHECKED` is not verified**: it
  holds nothing, but nobody looked whether the original file had the finding.
- `origins` (since 3.25.0): how many `FIXED_CANDIDATE` items are `CONFIRMED` and
  how many `NOT_CHECKED`. `--format md` and the VS Code view show it at the top.
  Say the `NOT_CHECKED` number and name those items when you report a receipt, and
  do not close the work on them without a person; to lower the number for Python,
  commit the files before you take the snapshot.
- `reasons`: why the work is held: `no_fix`, the item reasons above,
  `regression` (new findings; `new_items` counts them per finding, so the same
  problem once more counts), `measurement_changed`, `not_measured` (a file
  measured before, a new one, or a changed one could not be fully measured now:
  what changed there was not looked at; an unmeasured file that did not change
  holds nothing), `tests_changed` (a test file changed:
  a person checks it; a weakened assertion is not judged). With `--decisions`:
  `rejected_but_changed` (the file of a REJECTed item changed; checked per
  file, so a fix elsewhere in that file holds it too),
  `unverified_change` (changed without a decision),
  `unrelated_change` (a file with no ACKed item changed), `unsure`.
- `generations` (since 3.24): the digest and number of the files `before` (the
  snapshot) and `after` (this scan), so a receipt says which bytes it compared.
- `comparison` (since 3.23.1): on an item held only by `measurement_changed`
  (a snapshot of another detector version or configuration), what its
  comparison gives when the two measurements are read as equal, such as
  `{"state": "FIXED_CANDIDATE", "reason": "finding_gone", "authority":
  "ADVISORY_ONLY", "measurement_comparable": false}`. It is advice for a
  person: the item stays `HOLD`, the receipt stays `HOLD`, the exit code stays
  1, and `changed` counts the item as `HOLD`. An item held for another reason
  (a JS/TS item of a 3.23.0 snapshot, or a Go item of a 3.24.1 one, is
  `symbol_unverifiable`) has none.
  `--format md` lists these under "advisory comparison".
- `reason_meanings`: the meaning of each reason this receipt uses, so an agent
  reading only the receipt does not have to guess.
- `rejected`: items REJECTed and left unchanged: a review result, not a failure.
- `held_by_decision`: with `--decisions`, what each decision reason holds: the
  item ids, or the files for `unrelated_change`.
- `changed`: what the fix changed, read off the receipt's own items: `counts`
  by state, the `ids` of the items that changed (every item but `PERSISTS`
  `same_id`, in item order; a finding that `moved` is listed) and
  `new_findings` (the sum of the `new_items` counts). A summary to find them by;
  `items` stays complete, and `--format md` shows these items and any
  `measurement_changes` first, then all of them.
- What `does_nothing` cannot see: whether a call has an effect (`str(x)`), an empty
  body replaced by `raise`, `return None` or `continue` in an `except` (read as a
  decision), and code moved into a file that is not scanned. A `TODO` written in
  other words and `console['log'](x)` for `console.log(x)` pass as well: those rules
  read the spelling.
- `does_nothing` reads each function by itself and is not a full data-flow analysis.
  A kind of statement it does not know is held (`symbol_unverifiable`), for every finding
  of that file. Other things it is not sure of count as doing something, so these pass: a
  call of a function that does nothing, a returned `false`, `0`, `""` or `{}` in JS/TS, the
  same dropped error inside a Go function literal that was rewritten, a change to a field
  of an object only the function has, code that cannot run for a reason other than a
  constant condition or a `return` before it, a variable that is set more than once and
  ends as nothing, and an empty Go value (`T{}`). A Go conversion to a generic type
  (`_ = List[int](x)`) is read as a call. tree-sitter-javascript 0.23.0 cannot read `using`,
  so a `.js` file with it is `symbol_unverifiable`; a newer parser reads it.
- A snapshot is refused (exit 2) when a file with findings gives only a part of what
  `prove` asks about its functions, or no longer names the function a finding is in.
  `self_digest` shows a file that was damaged or edited by hand; it is no signature.
  Only the original file, read from git, shows that a snapshot was made up with care:
  for Python its findings, its values and its functions are compared, for JS/TS and Go
  its functions only. Without the original (`NOT_CHECKED`), a snapshot changed so that
  all its parts agree passes, in every language. `REVIEWABLE` is then a candidate for a
  person only. Before anything is accepted automatically, the snapshot has to agree with
  the original in git, or a CI job that the author of the fix cannot change has to take it
  before the change and keep it.
- `tests: NOT_MEASURED`: `prove` does not run tests. Run them under an approved
  test profile (precondition P4) before accepting a fix.

The verify record is optional JSON:
`{"schema": "ai-slop-verify-record/1", "before_snapshot_sha256": "<self_digest of the snapshot>", "decisions": [{"id": "<item id>", "decision": "ACK", "reason": "..."}]}`.

For each item, `prove_state` compares the item before and after:

- `HOLD` when the item's symbol is gone, the match is ambiguous, or its
  `cause_key` is still there as often as before (the violation was reworded).
  Copies of one line told apart only by their order (a locator ending in
  `#2`) are numbered again when one goes, so while copies are left, which one
  went is not known and a missing copy is `HOLD`.
- `PERSISTS` when its id is still there, or its `semantic_key` appears under
  another id as often as before (the code moved; a locator is an address in
  one snapshot).
- `FIXED_CANDIDATE` only when its `semantic_key` and its `cause_key` both
  appear fewer times and every other item sharing them kept its id, or none is
  left. `prove` then holds it for the reasons above; a fix still needs the
  project's tests to pass.

## Proposing a configuration change

When review finds that `phantom_import` or `phantom_member` findings are wrong
(the module does exist where the code runs), `config propose` turns those
decisions into a `phantom_import_allowlist` entry and checks what that entry
would change. It writes nothing; you apply the diff yourself.

```bash
slop-detector snapshot . -o before.json
# review the items; record the decisions in verify.json
slop-detector config propose . --before before.json --decisions verify.json --format md
```

A decision is evidence only when it is a `REJECT` with a text `reason`,
`"classification": "FALSE_POSITIVE"` and `decided_by`:

```json
{"id": "<item id>", "decision": "REJECT", "reason": "installed by the deploy image", "classification": "FALSE_POSITIVE", "decided_by": "human"}
```

`classification` is one of `FALSE_POSITIVE`, `ACCEPTED_RISK`,
`NOT_ACTIONABLE`, `DEFERRED`; `decided_by` is `human`, `agent_dev` or
`synthetic`. `prove` ignores both keys. `decided_by` is what the record says,
not a checked identity; a decision marked `agent_dev` or `synthetic` counts as
a control, never as review.

For each top-level module name of those findings, the command scans the project
with the current configuration and with a candidate (the current one plus that
name in the allowlist) and compares the two scans:

- `REVIEWABLE`: the only findings that go away are rejected false positives
  under the added name, and the project and the measurement are the same in
  both scans. A candidate for a person to review, never an approval.
- `CONTROL_ONLY`: the same, but some of that evidence is `agent_dev` or
  `synthetic`.
- `HOLD`, with the reasons: for example `unreviewed_removed` (the name also
  removes findings nobody decided), `ack_removed` (it removes a finding someone
  accepted as real), `undecided_import_lost`, `no_effect`, or a project or
  measurement that changed between the scans.

A name is not proposed when one of its findings was accepted as real or
rejected for another reason (`conflicting_decision`), or when it is not a plain
module name (`not_top_level`). With no qualifying decision the result is
`ABSTAIN` with `no_reviewed_false_positive`.

The output (`ai-slop-config-proposal/1`) names the snapshot, the verify record
and the current configuration by sha256, and gives for each name the evidence
ids, the gates, the findings it removes per rule, and a unified diff between the
normalized current and candidate YAML (the comments and layout of your file are
not shown). It exits 0 when every proposal is `REVIEWABLE` or nothing is
proposed, 1 when a proposal is `HOLD` or `CONTROL_ONLY`, and 2 when it refuses
an input (`SLOP_CONFIG` set, a verify record for another snapshot, an unusable
configuration, a target that is not a directory, an `-o` file of another kind).
It reads the project's `.slopconfig.yaml` unless `--config` names another file.
It does not run tests and does not measure detection accuracy.

## The ruleset

Every rule text of the work order (contract, hard stops, forbid list,
invariants, VERIFY questions, the two modes) comes from
`slop_detector/config/work_order_rules.json` (schema
`ai-slop-work-order-rules/2`). The header prints its id and a SHA-256 of its
canonical JSON, so a rule change changes the digest and a reformat does not.
The schema is strict (unknown keys, empty text, a rule in two families and a
missing mode are rejected). A missing or invalid ruleset fails every AI report
closed; there is no built-in fallback text.

## Token budget (auditor)

`--ai-token-budget N` fits the auditor work order in N estimated tokens.
Tokens are estimated as characters / 4; this is not a tokenizer count, and the
header says so.

| tier | an item is drawn as |
|---|---|
| T1 | the whole function (its AST span) |
| T2 | the signature, the evidence lines and the range to read |
| T3 | one index line: id, severity, rule, its FILES row (SHA-256 and binding), channel, location |

Every item gets at least its index line; none is left out. Items are
allocated in priority order, breadth first: every item gets its evidence form
before any item gets more, and both passes stop at the first item that does
not fit. An item's evidence form is the cheaper of T2 and T1: for a short
function the whole body costs less than the excerpt with its range to read,
and it carries the same evidence, so such an item is drawn whole wherever it
stands. The second pass upgrades the remaining T2 items to T1. The rendered
document is then checked against the budget; when it is over, the last T1
whose excerpt is cheaper gives way to T2 before any item loses its evidence. A budget smaller than the index of every item is
refused with `BUDGET_UNSATISFIABLE` and the least budget that would hold, and
nothing is written:

```
[!] BUDGET_UNSATISFIABLE: the index of every item needs at least 2264 estimated tokens; the budget is 1500; nothing was written
```

`--ai-limit N` (N full blocks, the rest as backlog lines) and
`--ai-token-budget` bound the document in two different ways; giving both is
refused. Without either, the work order holds every item in full.

## Repository text

Text that comes from the analyzed repository (evidence, fix, promise, file
path, target name) is printed on one line; a line break in it is shown as a
visible `\n`, so repository text cannot open a section of the work order. Code
excerpts cannot close their fence either, because every excerpt line starts
with its line number.

## Limits

- A review candidate (`REVIEW_CANDIDATE`) is evidence for a review, not a
  defect, and never moves the score.
- An excerpt may not show the whole span; a "not shown" line names the range
  to read.
- JS/TS, Go and Rust locators are lines.
- The token estimate is characters / 4.
- The detector does not check the agent's preconditions or its response; the
  response form only makes the answer comparable.
