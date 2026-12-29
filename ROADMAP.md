# AI-SLOP Detector Roadmap

> Last updated: 2026-12-29 (v3.25.0)

## North Star

**Finding slop, and helping fix it.**

When AI-SLOP Detector says code is hollow, a developer or a coding agent can
check the evidence, fix the code, and prove that the problem, not just the
warning, is gone. How often that verdict is right is measured on code the tool
was not built on, against labels written by people.

| Value | What it means |
|---|---|
| Detect | Find code that looks finished but does not do what it says: stubs, ignored inputs, failures reported as success, promises the body cannot keep |
| Explain | Show the source, the rule, what was measured and what was not |
| Fix | Hand a developer or an agent a concrete, bounded work item |
| Verify | Re-measure after the change and tell a real fix from a suppressed, deleted or unmeasured one |

Independent validation underpins all four.

A change is worth making when it does one of these:

1. catches a real hollow case the shipped detector misses;
2. removes a documented false accusation without hiding real hollow code;
3. makes a fix verifiable that was not before;
4. enables a bounded behavior check that does one of the above.

Count verified true findings and false alarms separately, and never optimize a
score without reading the changed source cases.

**Not the goal:** more rules for their own sake, or replacing ESLint, go vet,
Staticcheck, Clippy or Semgrep. Those tools check style, types and known bug
patterns; this one checks whether an implementation does what it claims, and
works alongside them.

---

## Where it stands (v3.25.0)

How deeply each language is read today:

| Level | Meaning |
|---|---|
| L0 lexical | text, regular expressions, tokens |
| L1 syntactic | a parse tree: functions, declarations, scopes |
| L2 semantic | symbols, imports and calls resolved, types where available |
| L3 behavioral | control and data flow, effects across functions |

| Language | Default reader | With the extra | Level |
|---|---|---|---|
| Python | `ast` | — | L1, with bounded L2/L3: hollow review channel (effects within a module), call resolution, import provider resolution |
| JavaScript / TypeScript | regex | `[js]`: tree-sitter, all 8 rules; an experimental hollow review, off by default (3.21); `prove` checks the function of a fixed finding (3.23.1) | L0 / L1, with an opt-in bounded L2/L3 |
| Go | regex | `[go]`: tree-sitter, all 6 rules from the syntax tree; a file it cannot parse goes to the regex reader (3.23.2); `prove` checks the function of a fixed finding (3.24.2) | L0 / L1 |
| Rust | token scanner (measures every Rust rule) | `[rust]`: tree-sitter, same results | L0 / L1 |

The remediation loop exists: the AI work order, source binding by SHA-256,
`snapshot` before a fix and `prove` after it (a receipt that is `REVIEWABLE`
or `HOLD` with its reasons), and an MCP server on the official SDK that serves
them as tools, each scan reading one configuration (3.22). Since 3.23,
`config propose` turns findings a person reviewed as false positives into a
proposed allowlist entry, checked by two scans of the same bytes. Since 3.24 an
agent can read an MCP report as a summary and then one finding at a time, and
the core metrics of a project are weighted by what they measure. Since 3.25
`prove` checks the snapshot itself, looks a gone Python finding up in the
original file in git, and holds code that still does nothing; LDR, Inflation and
DDC read the syntax tree instead of the layout of the text. What is not
published yet is how often the loop's verdict is right on code it was not
built on (see Independent validation).

---

## Released: v3.19 — Agent remediation loop

The goal is an agent that can take a finding, fix it, and get an independent
answer to "is it fixed?". MCP is the delivery channel; the value is the
contract behind it, shared by the CLI, JSON, the work order and VS Code.

- **MCP server on the official SDK** as an optional extra; the base install
  and its Python range stay as they are. A missing SDK or Python version is an
  explicit error, not a silently empty server. Tested with a real client over
  stdio.
- **Before/after verification** built on the existing work order and
  `prove_state`, not a parallel engine. A disappeared finding is not proof.
  The receipt separates a fix from:
  - a suppression added (config, inline comment, `fp:` without approval);
  - the code removed or the function deleted;
  - a smaller scan (excluded paths, fewer files, a narrower include);
  - a file that no longer parses or could not be measured;
  - a new finding introduced by the change.
- **Evidence completeness per finding**: what was measured, what was not, and
  what stayed unknown, using the existing measurement states.
- **Adversarial checks**: deliberate fake fixes (weakened assertions, deleted
  paths, renamed functions, catch-all success, disabled rules) must not come
  back as fixed.
- The tool never edits code or opens pull requests; the agent patches, a
  person approves.

**Acceptance:** the loop runs end to end on real repositories with the
resolution rate measured, every planted fake fix is caught, and CLI and JSON
output stay compatible.

**Status (3.19.0):** the loop ran end to end on real repositories before the
release and every planted fake fix came back `HOLD`; CLI and JSON output stay
compatible. The resolution rate is published with the first independent
validation results.

---

## Released: v3.20 — Reliability, shared core and independent validation

Before another analyzer is added, make the one that exists cheaper, more
reliable and measured on code it was not built on.

- **Independent validation, first results**: the public benchmark for the
  Python rules and the private holdout (below), labels by at least two people,
  measured against the released 3.19.0 detector and published with their
  limits. With fewer labelers the scope shrinks; other models do not replace
  people.
- **Shared analysis**: facts every rule needs (the walk of each function, the
  parsed module) computed once and read by all, extending the existing AST
  index. A change that only saves work changes no finding.
- **Detection reliability**: observed defects fixed with tests that fail first
  (a suppression comment on a line that also holds a string literal is missed;
  an import whose name differs from its distribution's name can be reported as
  phantom).
- **Older surfaces**: options that predate the fix loop or work around it get a
  deprecation notice; `--fix` patches that only turn one finding into another
  are withdrawn.
- **People and agents**: finding ids in the human reports, and the VS Code
  extension shows the snapshot, the decisions and the receipt the loop already
  writes, without judging anything itself.

**Status (3.20.0):** shared analysis, detection reliability, older surfaces and
people and agents are done; optimization and detection changes were checked
on the replay corpus (see the [Changelog](CHANGELOG.md)). Independent
validation is not in 3.20.0: its first results come with a later release,
once labels by at least two people exist.

**Acceptance:** optimization commits change no finding on the replay corpus
and report time and memory before and after under the same conditions (cold
and warm cache, same files); detection commits change only the intended
findings, each read in its source; validation results are published with how
they were made.

---

## Released: v3.21 — JS/TS hollow analysis

Bring the Python hollow review concepts (success without effect, input never
used, failure reported as success, promises the body cannot keep) to JS/TS on
the existing tree-sitter path, with JS/TS semantics rather than translated
Python rules. Regex stays as the fallback for files that do not parse, and the
report keeps saying which reader ran.

**Acceptance:** replay on real JS/TS repositories, every changed finding read
in its source, genuine implementations not flagged, and the regex-era false
alarms not replaced by new ones.

**Status (3.21.0):** shipped as an experimental opt-in, off by default
(`advanced.js_hollow_enabled`): failure reported as success, success before
completion, an input ignored with a constant result, and success without
effect, unscored. Docstring promises are not part of it. Two of the checks
read function declarations only (no methods or arrow functions), each check
reads one file, and a file that does not parse is not judged. On the replay
corpus no existing finding changed; the new checks raised one candidate on
real code and it was a false alarm, so usefulness is not established yet.
Wider coverage (arrow functions, methods) and the scan cost come next.

---

## Released: v3.22 — Semantic utility and contract integrity

Make the JS/TS checks useful on real code, and the agent surfaces consistent,
before another language is added. Evidence comes first: defects fixed in real
code are collected and checked against each check's contract before a check is
widened.

- **One configuration across the MCP tools**: every scanning tool resolves the
  same effective configuration for the same target, with the existing
  precedence (`SLOP_CONFIG`, then an explicit `config_path`, then the
  project's own file) and the server's root boundary. Before 3.22 the analysis,
  report and work-order tools read a configuration only when one is passed,
  while snapshot and prove also read the project's file.
- **Real cases before rules**: defects fixed in real JS/TS code, with the code
  before and after the fix, checked against the check contracts; correct
  implementations that look similar, as controls; cases used during
  development kept apart from the cases used for the release decision.
- **Wider function coverage where the cases support it**: arrow functions
  bound to a stable local name first; function expressions and methods only
  when measured cases show they matter. Cross-file resolution and a type
  checker stay out.
- **Cost**: facts extracted only for code a check reads, JS/TS results reused
  from the analysis cache when nothing that affects them changed, and lower
  peak memory, with identical results.

**Acceptance:** every supported form has tests that fail first; coverage is
published per function form (judged, excluded, undecided); real defects found
are counted apart from false alarms, each read in its source; cold and warm
scans give identical results, with time and memory compared under the same
conditions; the MCP tools agree on the configuration they used; no existing
finding or score changes. Turning the JS/TS checks on by default is a separate
decision made on that evidence.

**Status (3.22.0):** shipped the one configuration across the MCP tools and the
JS/TS analysis cache (identical results cold and warm). Real cases collected so
far did not show a defect that a wider function coverage would find, so arrow
functions, function expressions and methods stay out until cases do. Extracting
facts only for the code a check reads and lowering peak memory are deferred.
The JS/TS checks stay opt-in.

---

## Released: v3.23 — Reviewed configuration proposals

Turn findings a person has reviewed into a proposed `.slopconfig.yaml` change,
and show what that change would do before anyone applies it. A finding someone
rejected is not automatically a false alarm, and a change that removes warnings
is not automatically a better configuration, so a proposal is made only from
findings explicitly classified as false positives, and only when it removes
nothing else.

- **Reviewed evidence**: a review record bound to a snapshot classifies each
  rejected finding (false positive, accepted risk, deferred, ...); only false
  positives can support a proposal. Who reviewed is recorded, not
  authenticated.
- **`config propose`**: compares the current configuration with a candidate on
  the same source bytes and reports every finding the candidate removes,
  changes or adds. It holds the proposal when a confirmed finding disappears or
  weakens, when an unreviewed finding disappears, or when anything is no longer
  measured. It writes nothing; the person applies the change.
- **First proposal kind**: `phantom_import_allowlist` for a package reviewed as
  provided at runtime, shown at the package scope it actually affects.
  Complexity thresholds only if the collected cases support them; disabling a
  whole rule is not proposed.
- The advisory weight report (`--self-calibrate`) stays advisory: weights are
  never written.

**Acceptance:** each proposal cites the reviewed findings behind it and passes
on the same bytes with no confirmed finding lost or weakened, no unreviewed
finding lost and no measurement lost; without such evidence the command
proposes nothing; the proposal mechanism changes no scan, score or `prove`
result. (The plan said "scans, scores and `prove` do not change". The same
release carries a separately approved detection fix that can add review
candidates, and a new analysis engine version that `prove` does not compare
across; see Status.)

**Status (3.23.0):** proposals are limited to top-level
`phantom_import_allowlist` entries backed by explicit false-positive decisions;
the comparison holds a proposal that would lose a confirmed finding, an
unreviewed finding or a measurement. Applying a configuration, complexity
threshold proposals, disabling rules and learning weights stay deferred. The
mechanism was exercised with synthetic controls and on real repositories with
decisions made by an agent; no review labels written by people exist yet, so
its real-world usefulness is not established. Separately, the Python
`failure_reported_as_success` review rule closes a way to hide a swallowed
failure (a catch-all handler that answers a bare `True`); review candidates
stay unscored. The analysis cache key is `analysis-cache-v60`, so `prove`
against a snapshot taken with 3.22.1 holds with `measurement_changed`; take a
new snapshot after upgrading. On a locked corpus of 14 real Python
repositories (8,771 items), every finding, id and score is the same as in
3.22.1; only the analysis engine version and the measurement fingerprint
differ.

---

## Next

Each step moves on when its acceptance check passes, not on a date. The
planned order is the fix loop with real agents, then what is open for Go, then
Rust, one language at a time; version numbers follow the work. A defect found in any language along the way (a wrong
result, a crash, a bottleneck) is fixed in the next release, not deferred.

### The fix loop, measured with real agents

The loop is delivered: work order, `snapshot`, `prove`, MCP. How well it works
when an agent does the fixing has not been measured. This step runs it from
start to end on real repositories and counts what comes out.

- Count real fixes, warnings that only went away, and failures separately, with
  behavior tests the agent does not see as the answer.
- Record what `prove` held and why, and which holds an agent can resolve itself
  and which need a person.
- Make the loop easier to run around an agent's work, with the existing
  `snapshot` and `prove` and no second judge.

**Acceptance:** attempts, `REVIEWABLE` and `HOLD` results with their reasons are
recorded on real repositories, and a warning that only went away and was called a
fix candidate is treated as a defect. A result nobody could check is reported as
such.

### JS/TS review rules completed

The opt-in JS/TS hollow review (3.21) gets the boundaries the Python rules
already have, and `prove` can tell a JS/TS fix from a deleted function.

**Done in 3.23.1:** `failure_reported_as_success` counts a success object
(`{ status: "ok" }`) on another path as a success claim, as the Python rule
does. `prove` takes a gone JS/TS finding as a fix candidate only when its
function is found again in the same file, once and of the same kind (matched
by qualified name, not full symbol resolution), and, for a review candidate,
when its rule judged that function again; anything it cannot show stays held.
Go and Rust findings stayed held (Go until 3.24.2).

Still open:

- `input_ignored_with_constant_result` and `success_without_effect` read only
  `function` declarations, because they need to find the calls to a function.
  Reading functions bound once to a `const` (arrow functions and function
  expressions) waits until it is shown to find real cases. For
  `input_ignored_with_constant_result`, code measured so far had none, even
  before call evidence; `success_without_effect` has not been measured. Methods
  stay out while a call such as `obj.save()` cannot be tied to one function
  from the file alone.

**Acceptance:** each change has a predicate or negative control and a `prove`
regression; every test passes on Python 3.8 and 3.14; on the locked corpus
only the intended findings change, each read in its source. Out of scope:
type-aware and cross-file analysis, and turning the review on by default,
which needs the usefulness evidence from independent validation.

### Go structural analysis (L0 to L1)

Connect tree-sitter-go, which the `[go]` extra already installs, and move the
applicable Go rules from text to structure (ignored errors, empty functions,
panics). Syntax alone does not prove what a type implements or whether an
error is handled elsewhere: such cases stay unknown or unscored candidates.
Type information (go/types) is prepared as a later, optional mode.

**Acceptance:** the parser path is used for real files, every existing Go
contract is preserved, the regex reader stays as the fallback and the report
says which reader was used, and false alarms are compared against the regex
reader on real Go repositories.

**Done in 3.23.2:** with `[go]` all six Go rules read the syntax tree; a file
the parser cannot read goes to the regex reader, and the result says which
reader ran and why (`fallback_reason`). Rule ids, severities and scoring are
unchanged. What each rule reads and what syntax cannot establish is in
[PATTERNS.md](docs/PATTERNS.md#go). Every report (terminal, HTML, AI work
order) says how many files of each language were read without the syntax tree
and why, also when they have no findings. The VS Code extension is 3.23.2.

**Done in 3.24.2:** `prove` takes a gone Go finding as a fix candidate only when
its function is found again in the same file, once, by receiver type and name
(`Store.Close`). A method moved to another file or a renamed type is held, and
so is everything in a file the syntax tree does not read.

Still open, each with the point where it is taken up again:

- A `panic`'s severity depends on the panics before it in the file (critical
  from the third): reviewed before Go is closed.
- Names are checked per function, not per block or position, and package-level
  declarations are not resolved (`panic`, `fmt`, `os`): reviewed with Go L2.
- Call-shaped conversions (`io.Writer(nil)`) need types to tell from calls:
  Go L2.
- Syntax the parser does not support yet (Go 1.26 `new(expr)`) sends the file to
  the regex reader: resolved when tree-sitter-go supports it. tree-sitter-go
  0.23.0 also does not read generic type aliases (Go 1.24), which 0.25.0 reads:
  raising the `[go]` minimum is reviewed with the next Go step.
- Each `fmt`, `os` or `panic` use walks its enclosing function again: optimized
  if a measurement shows it is a bottleneck.

### Rust structural analysis

The `[rust]` reader parses with tree-sitter today but hands the result to the
token rules, so it reports what the token scanner reports. Use the parse tree
itself (functions, `impl` blocks, `match`, returns) and add bounded evidence
about `Result` and `Option` handling where it measurably improves findings.
Toolchains, dependency downloads and build-time code (build scripts, proc
macros) stay outside the default analysis.

**Acceptance:** the token scanner stays as the fallback, every existing Rust
contract is preserved, and changes are compared against it on real Rust
repositories.

### v4.0 — Evidence-driven remediation

Declared when, and only when, all of these hold: meaning-level analysis in
Python and at least two more languages (a parser alone does not count), the
remediation loop validated on real repositories, and independent evaluation
results published. Not a rule count.

---

## Independent validation (first results pending, then every release)

A separate track, not tied to a version. Evaluation data is prepared before
the analyzers it will judge, so it cannot be chosen to suit them. The protocol,
labeling guide, data split and scripts can be prepared before the labelers are
in place; results are published only from labels written by people.

- **Public benchmark**: publication-safe code (permissively licensed public
  repositories chosen for this purpose, and synthetic cases), labels written
  and reviewed by people, the method and scripts, and per-rule results anyone
  can rerun.
- **Private holdout**: kept unpublished to prevent tuning to it; only
  aggregate results are reported.

What is measured, starting from a baseline rather than a target picked in
advance:

| Area | Measure |
|---|---|
| Detection | precision, recall, F1 per rule |
| Coverage | share of code the tool could judge; share left unknown |
| Remediation | verified fixes / fix attempts; fake fixes caught; new findings introduced |
| Evidence | findings bound to source and scan state |
| Reproducibility | identical results under fixed conditions |
| Cost | time, memory, install size |
| Usefulness | fixes developers accept |

---

## Earlier plans

The 3.13 to 3.18 plans are done: the hollow review channel and docstring
promises (3.14), report identity and source binding (3.14 to 3.15), Go, JS/TS
and Rust in the CI gate (3.15 to 3.16), the developer screen (3.17), import
provider resolution (3.18). The CHANGELOG records what each release changed.
Two older ideas remain open, behind the work above:

- **Evidence-gated work protocol** (after the 3.19 loop exists and is
  measured): each work item asks the agent to verify the finding with a
  citation and predict the outcome before patching, then explain any
  disagreement with the tool's before/after receipt; the receipt, not the
  agent's account, decides the state. An external harness would measure
  wrong-patch rejection and false acceptance. It enters the product only if it
  lowers false acceptance without adding a bottleneck.
- **Native acceleration** on measured hot paths only, with Python keeping
  semantic authority.

---

## Guardrails

These rules stay fixed while the roadmap evolves.

- Extend existing contracts (JSON, CLI, work order, measurement states) before
  inventing new ones; keep one engine behind every interface.
- The default analyzer stays light and offline; deeper analysis is opt-in.
- Absence that was observed and evidence that is missing are different
  results; an unverified candidate is never promoted to a scored finding.
- Keep the math model and enforcement policy separate.
- Preserve canonical CLI simplicity: `scan`, `review`, `pulse`, `sweep`.
- People decide on source changes and releases; the tool measures.
- Never install or declare a package an agent suggests without a person
  confirming which package was meant.
- Treat self-dogfood regressions as product regressions.
- Use native acceleration only for measured hot paths.
