# Changelog

All notable changes to AI-SLOP Detector will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [3.25.0] - 2026-12-29

The values that go into the score are read from the code, not from its layout, and
`prove` checks the snapshot itself before it judges from it. The score formula, the
weights, the penalties, the severities and the status bands do not change.

### Added: `prove` checks its own evidence

- **A snapshot has to add up.** It keeps the score of each Python file, the values the
  score came from and the weights. `prove` computes the score again and refuses a
  snapshot that does not agree with itself (exit 2), such as one where a finding was
  added by hand, or where a part that `prove` needs, such as the name of the function a
  finding is in, was taken out. `snapshot` runs the same
  check before it writes the file.
- **A gone finding is looked up in the original file** (Python): the file is read from
  git by its SHA-256 and scanned again. A finding it never had is `HOLD` with
  `not_in_original`, and so is one whose file gives other values than the snapshot. A
  `FIXED_CANDIDATE` says `origin: CONFIRMED` or `NOT_CHECKED`.
  The receipt counts both at the top (`origins`), also in Markdown and in the VS Code
  view. `NOT_CHECKED` is not verified.
- JS/TS and Go files have no score to compute again. In git only the functions around
  their findings are compared, so they stay `NOT_CHECKED`. Rust has neither.
- **Code that still does nothing is no fix** (Python, JS/TS, Go). A finding that goes
  away because an empty function got a decorator, a docstring or `if True: pass`, or
  because an error is dropped in another way (`contextlib.suppress`, `_ = err`), is
  `HOLD` with `does_nothing`. A function that is meant to be empty is held too; a person
  confirms it. So is an error that was answered as a success and is still dropped:
  `return True` in an `except` replaced by `r = None`, or a `catch` that is now empty.
  Where that cannot be read, such as a kind of statement the check does not know, the
  finding is `HOLD` with `symbol_unverifiable`.
- JS/TS: a function put in parentheses or a type assertion (`const save = ((x) => {...})`,
  `(...) as any`) keeps its name. `prove` held such a fix as `symbol_removed`.

### Added: what fails CI, in every report

- **`CI blockers`.** The reports said "Start with" the file with the most severe
  findings, while `--ci-mode hard` could fail another file for its score. When the hard
  gate would fail, the next steps now also name each file it fails and the limit the
  file is over, in the terminal, Markdown, HTML, PDF, JSON and the AI work order.
  `--ci-report` gives the same reason per file (`fail_reasons` in its JSON) in place of
  "Exceeds critical thresholds". What the gate passes and fails does not change.
- The AI work order (rules 2.4.0) says what to do with a `FIXED_CANDIDATE` that is
  `NOT_CHECKED`: name it (`not_checked=` in the summary line), never report it as
  verified, and leave it to the operator.
  `HOLD` is a result, not a tool error.
- A short HTML or PDF report lists each item once and no longer leaves the first page
  half empty.

### Fixed: LDR (empty code)

- `pass` or `...` inside a multi-line string, and a line of a string that starts with
  `#`, are code. A comment beside `pass`, `...` or `raise NotImplementedError` does not
  change the count.
- `raise builtins.NotImplementedError` and a name the file gives that error are read like
  `raise NotImplementedError`.
- `raise NotImplementedError` is empty, on all its lines, when it is all a function or
  module does. One that refuses a single case of a working function is code.
- A function that only sets a name to `None` and returns it is empty. So is a line of
  nothing but placeholders (`pass; pass`).
- `abstractproperty` and the other old marks of `abc`, `from abc import *`,
  `from typing import *` and `@six.add_metaclass(ABCMeta)` declare an interface like
  `abstractmethod` and `ABC`.
- A file of `ABC` or `Protocol` classes is excused only when each class that has methods
  declares at least one of them.
- LDR warnings follow the configured thresholds. They were fixed at 0.60 and 0.30.

### Fixed: Inflation (claims in prose)

- A denied word is not a claim: "not robust", "no robust way", also over a line break
  (before a capital letter only after `not`, `a`, `an` or `the`).
  "Not only robust" still claims.
- Nor is a name: a string without a space, a value (`mode='optimized'`), code in
  backticks, a URL, a file path, an option name (`--fault-tolerant`), or an
  entry of a dict, list, tuple or set literal.
- A `\n` or `\t` written in a string is no letter: "Header\nRobust" claims,
  "It is\nnot robust", "not\trobust" and "run optimized/build.py\n" do not.
- A docstring on one line counts like a longer one, and so does a message wrapped over
  two lines.
- `asyncio`, `lru_cache` and the like support only `scalable`, `performant` and
  `optimized`, no longer "mission-critical".

### Fixed: DDC (used imports)

- These are uses now: a default value, a name in a string annotation or in a string that
  `typing` takes as a type (`TypeVar`, `cast`, `NewType`, `TypedDict`, `NamedTuple`,
  `ParamSpec`, `TypeAliasType` and others, by position or keyword), the bound or default of
  a type parameter (Python 3.12 and 3.13), `__all__` with an annotation or `+=`,
  `import x as x`, and an import whose fallback is a function or class in the other branch.
- These are not: a parameter, type parameter or local variable with the name of
  the import, a name a `match` captures, a name a class body has bound, and an
  import of the same name inside a function.
- Where a `try` or an `if` lets two libraries supply one name, both are counted. The
  first one was left out.
- `typing.TYPE_CHECKING` and its `else` branch are read. `# noqa: F401` applies on any
  line of its import statement, and `# noqa` without a code works too.
- A star import is listed as `module.*`.
- A module with a class that has methods is not a re-export: its unused imports count.

### Fixed: rules and reports

- **Scanning a folder without a project file** (`pyproject.toml`, `requirements.txt`,
  `.git`): the folder itself is the project now. Its own packages were reported as
  `phantom_import`.
- **Scanning a folder inside a project** (`--project src/mypkg`): a package that stands
  outside the scanned folder is listed as not verified. It was reported as
  `phantom_import`, the package's own name included.
- `config propose` no longer holds every proposal with a finding inside a function as
  `changed_since_review`.
- One comment that silences two tools (`# type: ignore  # noqa`) no longer stops the
  report and the snapshot of the whole project.
- A comment inside a call or a condition no longer changes what a rule reads
  (`fmt.Fprintln(/* out */ os.Stdout, "x")`, `if (/* off */ false)`).
- Go: a variable named `panic` declared by a `range`, a type switch or a `select` case
  is not the built-in.
- **Naming `ABC` as a base is not enough to be an interface.** A class with no abstract
  method is read like any other class; the advice asks for `@abstractmethod`.
- `@overload` signatures, also written `t.overload`, are not placeholders.
- **Only a comment suppresses.** `# slop-disable` quoted in a string or docstring is text.
- Line numbers agree with Python, Go, JS/TS and Rust in a file with a form feed or
  another unusual separator. They were off after it, and so were suppressions.
- Two equal findings on one line (two `TODO` comments) no longer end `snapshot` in a
  traceback.
- `slop-detector --help` starts with `usage: slop-detector`. On Python 3.14 it showed the
  path of the interpreter and of the script.
- A NaN weight or threshold, and four weights of 0, are config errors. NaN made every
  score `null`, and a `null` score passed the CI gate.

### Changed

- **Structural coherence left the text, Markdown and terminal reports.** One small file
  can halve it while the score stays the same. The JSON, the API, the settings and the
  `--topology` options keep it.
- **One Python score.** `languages.get_analyzer_for_file("x.py")` gave a second scorer
  of its own, whose score, grade and unused imports were not those of the detector. It
  gives the detector's `FileAnalysis` now. The CLI, the API, MCP and VS Code never used
  the second one.
- VS Code: **Show Gate Decision** shows the gate CI uses (`--ci-mode hard`): PASS, WARN
  or FAIL with the score. The fix loop view shows `origin`.

### Removed

- `--governance` and `verify-governance`. `snapshot` and `prove` do their work and can
  be checked again. Calling either prints where it went and exits 2
  ([GOVERNANCE.md](docs/GOVERNANCE.md)).
- `LanguageAnalyzer` and `AnalysisResult` in `slop_detector.languages`: only the second
  Python scorer used them. Code that imports them, or reads its result, has to change.
- The setting `exceptions.type_stubs`, which nothing read. A config that has it still
  loads, gives the same results and prints a warning.

### Changes you see when upgrading

- Take a new snapshot before `prove`: one of an earlier version is refused. Update the
  VS Code extension with the CLI: 3.24.2 and older do not read the new snapshot.
- Scores of Python files can move in both directions, and a finding that a quoted
  `# slop-disable` or a bare `ABC` base hid can appear.
- `--claims-strict` also sees docstrings written on one line.

### Known limits

- A bare `optimized/tools` in a sentence reads like "fast/optimized" and counts.
- A real claim kept in a table (`{"summary": "a scalable service"}`) is not counted.
- An empty method beside code in a class that names `ABC` is not reported.
- `prove` does not follow a call: a function that only calls one that does nothing counts
  as doing something. The other limits of `does_nothing` are in
  [AI_WORK_ORDER.md](docs/AI_WORK_ORDER.md).

---

## [3.24.2] - 2026-12-24

`prove` could still call one more hidden warning a fix, and it could not check a Go fix
at all. No rule, weight, severity or status band changes.

### Fixed: calling a class an interface hid its findings

- **Adding `(ABC)` or `(Protocol)` to a class is not a fix.** When every top-level class
  of a file named such a base and the file had no top-level function, no pattern rule ran
  on it: a swallowed error went from the report and `prove` said `REVIEWABLE` for code
  that had not changed. The rules, the review candidates and the docstring promises now
  read these files. They know a declaration, so a file of declarations only stays clean.
  Earlier versions have this defect too.
- **A finding that goes because its function or class was newly made an interface is
  `HOLD` with `suppressed`** (Python: an `ABC` or `Protocol` base, `metaclass=ABCMeta`,
  `@abstractmethod`, `@overload`, or a subclass in the file that overrides the method).
  The rules rightly exempt an empty method of an interface, so whether it is one is for
  a person to say. A real fix made together with that change is held too; make the two
  changes one after the other, with a new snapshot in between.

### Added: `prove` for Go fixes

- **A gone Go finding can be a fix candidate** when its function is found again, once, in
  the same file (needs the `[go]` extra, before and after). A method is named by its
  receiver type and name (`Store.Close`), without the pointer and the type parameters;
  a finding in a function literal belongs to the function around it.
- Deleted, renamed, or moved to another file or receiver type: `symbol_removed`. One of
  several functions of the same name in a file (`init`, `_`): `symbol_ambiguous`. No
  parser, a syntax error, or a function literal outside any function:
  `symbol_unverifiable`, as before. A bare method name is never enough.
- Gone Rust findings stay held.

### Changes you see when upgrading

- Take a new snapshot before `prove`: one of an earlier version holds with
  `measurement_changed`, its Go items with `symbol_unverifiable`.
- A Python file whose classes all name `ABC` or `Protocol` can show findings, and a
  score, it did not show before. `skipped_metrics` of such a file no longer lists
  `patterns`, and its hollow-code and promise coverage is measured instead of `SKIPPED`.

### Known limits

- LDR is still skipped for such a file, so empty ordinary methods in it do not count in its
  score.
- That a function is found again does not say its behavior is right: run the tests.

---

## [3.24.1] - 2026-12-23

A review of 3.24.0 found that `prove` could call a hidden warning a fix, and that
some of the new metric rules read more than they should. No rule, weight, severity
or status band changes.

### Fixed: `prove`

- **A suppression without a rule name is not a fix.** `# slop-disable`,
  `# slop-disable all` and the same `disable-next-line` forms hid a finding and the
  receipt said `REVIEWABLE`. It is `HOLD` with `suppressed`, as it was for a
  comment that names the rule. Earlier versions have this defect too.
- **`@slop.ignore` on a method or a nested function** is not a fix either, nor is a
  suppression inside a property getter that also has a setter: both are `HOLD` with
  `suppressed`.
- **Deleting one of several definitions of a name** (a property setter, one branch of
  an `if`/`else`, a `singledispatch` handler) is `HOLD` with `symbol_ambiguous`,
  and a function replaced by a class of its name with `symbol_removed`.
- A Python file with a byte order mark can be proved: its fixes were always held
  with `symbol_removed`.
- The receipt is not written over the snapshot it is made from (`-o` and MCP
  `output`).

### Changes you see when upgrading

Some scores and project values change; the findings do not. Take a new snapshot before
`prove`: one of an earlier version holds with `measurement_changed`.

- **Project DDC leaves out the files whose own score leaves DDC out:** modules that
  only re-export, and `__init__.py`. Weighting by imports in 3.24.0 let one such
  file decide the value: a project of 50 clean modules and one file that re-exports
  them went from 0.98 to 0.44, and `--gate` said `HALT`.
- **`abstractmethod` counts only where it can have an effect.** A class whose bases
  are builtins, `Generic` or ordinary classes of the same file is not abstract: its
  empty methods run, so they are empty again. A base imported from another module is
  taken to be abstract.
- **`abstractmethod`, `Protocol` and `overload` are followed by binding.** A name
  redefined in the module, or imported only inside another function, exempts nothing.
- When one import problem is reported with two severities, the higher one is charged,
  whatever the order. No measured project had such a case.

### Fixed: reports and MCP

- **A running MCP server reads a library again when its files change** (an editable
  install, a reinstall of the same version). In 3.24.0 it kept the old
  `phantom_member` answer until the analyzed file changed; the CLI cache did so too.
- **Evidence in MCP answers has a `context`:** a digest of the dependency
  declarations, the module structure and the installed names. A changed
  `pyproject.toml` can change the findings while the files and the measurement
  fingerprint stay the same.
- **Files that do not parse are named** in the AI report header (`not_parsed`) and
  in the work order. Nothing in them is checked, and only the count told.
- An `output` whose folder does not exist and a folder given as `file_path` are the
  caller's to correct (`output_refused`, `invalid_argument`), not `internal`. The
  hint of `input_refused` no longer suggests a new snapshot, which after the fix
  would replace the baseline. `unsupported_language` names its `target` again.
- Single-file reports say what the score used when it is not the measured DDC:
  `0.00% (scored as 50.00%)`.
- A file with another extension is read as Python when its first line runs it with
  Python (`#!/usr/bin/env python3` in `deploy.cgi`); 3.24.0 refused it.

### Known limits

- A file in which every top-level class inherits from a class named `ABC` or
  `Protocol`, with no top-level function, is still treated as an interface file: LDR
  and the pattern rules skip it, also when such a class has empty ordinary methods or
  when `Protocol` is another library's. The 3.24.0 entry below says an abstract class
  no longer excuses other empty functions; in such a file it still does.
- The machine that scans also decides `declared_outside_primary_metadata` and
  `phantom_member`, besides the two rules named in 3.24.0: they need or lose their
  evidence with the packages installed there.
- Below a namespace such as `google`, `from google.cloud import a` and
  `from google.cloud import b` are charged as one package.
- For JS/TS, Go and Rust the lines that weight the project LDR include comments and
  blank lines.
- The deprecated `--gate` reads the scored DDC for one file and the measured usage
  for a project, so one file with one unused import passes alone and halts as a
  project.

---

## [3.24.0] - 2026-12-23

Three core metrics (LDR, DDC, and the project values of LDR, inflation and DDC)
read what they claim to measure, import findings are charged by cause, and the
MCP server answers in parts. Findings, weights, severity penalties and status
bands are unchanged; many scores are lower because less is charged, not because
the code is better.

### Changes you see when upgrading

- **DDC in the score.** When none of a file's n runtime imports is used, the
  score, `--ci-mode` and `--gate` read `1/(n+1)` instead of 0. One unused import
  alone scored 84.2 (`CRITICAL_DEFICIT`), the same as ten; it now scores 12.9,
  and ten score 38.1. `usage_ratio` is still the measured value; new keys
  `scored_usage_ratio` and `runtime_import_count`. Any other ratio is scored as
  before.
- **LDR and abstract methods.** An empty abstract method (`abstractmethod` from
  `abc`, in a class with a base or a metaclass) is a declaration and counts as
  logic. This is decided per method: an abstract class no longer excuses other
  empty functions of its file. `exceptions.abc_interface.penalty_reduction`
  applies to declaration lines only and defaults to 1.0 (was 0.5); new key
  `declaration_lines`. `metaclass=ABCMeta` is recognized too.
- **LDR and typing.** An empty method of a `Protocol` and an `overload` signature
  are declarations too.
- **A package missing on your machine is not charged.**
  `runtime_unavailable_dependency` (declared, but not installed where the scan
  runs) is still reported and adds nothing to the score unless it was seen in
  the project's own environment. Until now each import cost 2 points, so a
  project scored differently on a machine with its dependencies installed.
- **An import problem is charged once per file and package.** `phantom_import`,
  `undeclared_dependency`, `undeclared_optional_dependency`,
  `runtime_unavailable_dependency` and `declared_outside_primary_metadata` are
  reported on every line and add once: three imports from one unidentified
  package cost 5 points, not 15. Score contract `3.24`.
- **Project LDR** (`avg_ldr`) is the line-weighted mean instead of
  `0.6 * min + 0.4 * mean`, which one file of a few lines could decide. New keys
  `ldr_low_density_share` and `ldr_low_density_files` name the files below
  `thresholds.ldr.acceptable`; the full terminal, text, Markdown and HTML reports
  show them.
- **Project inflation** is line-weighted, and **project DDC** is the used share
  of all runtime imports; both were plain means over files.
- **Gates.** The deprecated project `--gate` reads these project values, so its
  verdict can change without a code change; so can `--ci-mode`, which reads file
  scores.
- **Scores across versions:** a snapshot of an earlier version holds with
  `measurement_changed` in `prove`; take a new snapshot after upgrading.

### Added

- **MCP answers in parts.** `slop_ai_report` takes `detail='summary'`,
  `detail='items'` with `offset` and `limit`, or `item_id` (one finding with its
  code); `slop_analyze_project` takes `detail='summary'`. Without them the
  answers keep their content. On connect the server recommends the summary
  first.
- **MCP reuse.** While it runs, a server reuses the results of unchanged Python
  and JS/TS files, except those whose import evidence names a neighbouring file.
  They are kept in memory; nothing is written.
- **Evidence in MCP answers.** Every answer built from a scan names the digest
  of the analyzed files, the versions and the measurement fingerprint in
  `_meta`; a `prove` receipt names the files before and after (`generations`).
- **MCP tool contract.** Output schemas (except for the work order, which is
  text), read and write annotations, and a digest of the tool list.

### Changed: MCP failures

- Every failure is `isError` with `{error, message, hint, retryable}`, including
  rejected arguments and unknown tools. The codes `missing_<argument>` are now
  `invalid_argument`. A configuration error now reaches the client with its
  message. The codes are listed in [GUIDE.md](docs/GUIDE.md#mcp-answers-and-failures).

### Fixed

- **A file no reader reads is refused instead of scored.** `slop-detector
  notes.txt` read the text as Python: it scored 0.0 `CLEAN`, or 100.0
  `CRITICAL_DEFICIT` for a README, with exit code 0. The command now names the
  languages it reads and exits 1; `analyze_file` raises
  `UnsupportedLanguageError`, and the MCP tool answers `unsupported_language`.
  A file without an extension is still read as Python.
- The CLI disk cache could serve the old `sha256` of a same-named sibling file
  in import evidence after that sibling was edited. Findings and scores were not
  affected.

### Known limits

- An empty default hook in an ordinary class still counts as empty.
- `phantom_import` and `undeclared_dependency` still depend on what is installed
  where the scan runs: an installed distribution can identify a provider.
- The low-density share is where to look first, not the share of empty code.
- On Windows, cutting the terminal report short (`slop-detector ... | head`) ends
  in a traceback after the lines already shown, as in earlier versions; the
  whole output and `-o` are not affected.
- `--self-calibrate` recomputes past scores from the measured `usage_ratio`, so
  a file with no import used is weighed there as before 3.24.0.
- `structural_coherence` is set by the single most unusual file, often a very
  small one, and is sampled above `exact_topology_ceiling`; it does not feed the
  score.

---

## [3.23.2] - 2026-12-21

Go files are read from the syntax tree when the `[go]` extra is installed. The
six Go rules keep their ids, severities and scoring; what they read changes.

### Changed

- **Go syntax tree reader.** With `[go]` (tree-sitter-go, Python 3.10+) the Go
  analyzer reads each file from its syntax tree (`ast_mode` true). Without it,
  or for a file the parser reports a syntax error in, the regex reader of
  3.23.1 reads it and the result says why: `fallback_reason`
  `parser_unavailable` or `syntax_error` (new key). `scan_coverage.analysis_modes.go`
  says `tree_sitter_ast`, `regex` or `mixed`. An error inside the syntax tree
  reader is raised, not hidden behind the regex reader.
- **What the rules read (syntax tree):**
  - `go_empty_func`: a function or method declaration with a body and no
    statements, comments allowed. `struct{}` or `interface{}` in a signature is
    no longer read as an empty body; declarations without a body and function
    literals are not reported.
  - `go_ignored_error`: a call whose result goes to the blank identifier,
    including `v, _ := f()`, which the regex reader missed. Non-call values
    (`_ = x`, `v, _ = m[k]`, `x.(T)`, `<-ch`, `(T)(x)`) and typed `var _ T = ...`
    are not reported. The message no longer says the value is an error: syntax
    does not establish that.
  - `go_fmt_print`: `fmt.Print`/`Println`/`Printf` through the file's `fmt`
    import (an alias too), and `fmt.Fprint*(os.Stdout, ...)`; writes to another
    writer or to stderr are not reported. The message no longer calls the
    output debug output.
  - `go_panic`: a call to `panic(...)` unless the enclosing function declares
    its own `panic`; panic text in strings and comments is not read.
  - `go_god_function`: a declaration's span from its first line to its closing
    brace, also for signatures over several lines and generic functions.
- **Regex reader messages** say that a finding comes from a text match and what
  it does not establish; its detection is unchanged.
- **Scores across versions:** a snapshot taken with 3.23.1 holds with
  `measurement_changed` in `prove`; take a new snapshot after upgrading.
- **Every report says which reader ran.** `scan_coverage.analysis_modes` now
  counts the files per reader (`files`: `syntax_tree`, `fallback`) and why each
  file was read without the syntax tree (`fallback_reasons`, e.g.
  `syntax_error 1`). The terminal screen, HTML, markdown and text reports print
  a line such as `go: mixed; 1 of 2 files read without the syntax tree
  (syntax_error 1); every check still runs`, also when those files have no
  findings, with an install hint when the parser is missing. The AI report
  header carries `analysis_modes` and the work order a `reader:` row per
  language. A Rust file the parser rejects says `syntax_error` too
  (`rust_file_results[].fallback_reason`, new key), and the Rust install hint
  names `ai-slop-detector[rust]`. On Python 3.8/3.9, where the extras install
  no parser, these lines say syntax-tree analysis needs Python 3.10+ instead of an
  install hint. New keys only; existing keys are unchanged.
- **VS Code extension 3.23.2**: it runs the 3.23.2 backend when none is
  installed, and its README describes the Go syntax tree.

### Known limits

Names (`panic`, `fmt`, `os`) are checked against declarations in the enclosing
function, not per block or position, and package-level declarations are not
resolved. Call-shaped conversions (`io.Writer(nil)`) need types. Syntax the
parser does not support yet (Go 1.26 `new(expr)`) sends the file to the regex
reader; on tree-sitter-go 0.23.0 that also includes generic type aliases
(`type A[T any] = B[T]`, Go 1.24), so an older tree-sitter-go can send more
files to the regex reader than 0.25.0. `prove` still holds gone Go findings.

### CI

The Python 3.12 job installs the JS/TS and Go parsers, checks that they read
files, and fails if a parser test is skipped; the Go job also runs against the
oldest tree-sitter-go the `[go]` extra allows (0.23.0).

---

## [3.23.1] - 2026-12-14

`prove` can now name a JS/TS fix a fix candidate: it checks that the function a
gone finding sat in is still there, and, for a review candidate, that its rule
judged that function again. The opt-in JS/TS rule `failure_reported_as_success`
gets the success-object boundary the Python rule got in 3.23.0.

### Changed

- **`prove` on JS/TS findings.** Until now a JS/TS, Go or Rust finding that was
  gone was always held (`symbol_unverifiable`). A snapshot now records, for each
  JS/TS file with findings, the function and class names holding a finding's
  line (every definition of each such name, so duplicates and functions on the
  same lines stay visible) with their lines and node kind, read by the same
  parser from the bytes whose sha256 it records.
  Names are qualified by the functions, classes and object literals that hold
  them (`Orders.save`, `api.save`). This is name matching within one file, not
  full symbol resolution. A gone finding is compared like a Python finding
  only when its function is found once again, of the same kind; otherwise it
  is held:
  - `symbol_removed`: the function was deleted, renamed, moved into another
    function, class or object, or rewritten as another kind of function (a
    declaration as an arrow function);
  - `symbol_ambiguous` (new): two functions have that name, before or after the
    change, or another function shares its lines;
  - `symbol_unverifiable`: no parser, a file that does not parse cleanly (also
    for a finding outside any function), a finding in an anonymous function or
    in a method of an unnamed object, or a snapshot taken by 3.23.0 or earlier.
- **A JS/TS review candidate also needs its rule's judgment.** The hollow
  channel records, per candidate kind, the functions each rule decided (JSON:
  `semantic_coverage.decided`); `prove` reads it from its own re-scan, so the
  snapshot does not store it. A gone review
  candidate whose rule no longer applies to its function (its `try` removed, a
  declaration turned into a form the rule does not read), could not decide it,
  or skipped the construct it judges (a catch `return` moved into a block or
  an `if`, a final `return` wrapped in a block) is held as `rule_not_decided`
  (new), not taken as fixed. This record changes no finding and no coverage
  count.
- **A fix measured another way keeps its comparison as advice.** An item held
  only by `measurement_changed` (for example a snapshot taken with 3.23.0)
  stays `HOLD`, and so do the receipt and the exit code; the receipt now keeps,
  under `comparison`, what its comparison gives when the two measurements are
  read as equal (`"authority": "ADVISORY_ONLY"`, `"measurement_comparable":
  false`). Nothing counts it as a fix. An item held for another reason has
  none: a JS/TS item of a 3.23.0 snapshot stays `symbol_unverifiable`.
  `--format md` and the VS Code Show Fix Loop list it as advice.
- `prove` reads the names of each changed JS/TS file once and no longer builds
  names for the whole re-scan; `config propose` builds none.
- Go and Rust findings that are gone stay `symbol_unverifiable`; Python
  behavior is unchanged.
- The JS/TS analysis cache key is `js-cache-v3`.
- VS Code extension 3.23.1: its README describes the JS/TS check above; Show
  Fix Loop lists the new reasons from the receipt's own meanings (tested on a
  3.23.1 JS/TS receipt) and the advisory comparison as advice. The `.vsix` install example names the file
  `ai-slop-detector-<version>.vsix`, as the packaged files are named.
- README: "What Is AI-SLOP Detector?" comes before the `prove` demo.
- The work order's PROVE rule (ruleset text) names the 3.23.1 holds: a JS/TS
  item whose function is not found exactly once again or whose review rule did
  not judge it again, Go and Rust items, and the advisory comparison under a
  changed measurement.
- Docs no longer present a lower score or finding count as a fix: the Claude
  Code skill and its guide send the agent to `prove`; REPORTS.md describes the
  loop's PROVE step as the `prove` receipt. The VS Code command "Show Gate
  Decision" is marked deprecated, as the backend's `--gate` has been since
  3.20, and the extension's Marketplace description no longer calls it an
  analysis of AI-generated code. The README test count is the measured one.

### Fixed

- JS/TS `failure_reported_as_success` (opt-in review): a catch that answers
  `true` is a review candidate when every other value the function returns is
  a success claim, now including success objects (`{ status: "ok" }`, also
  beside data), as in the Python rule. Before, changing the catch's
  `return { status: "ok" }` to `return true` made the candidate disappear. A
  predicate whose other path returns a computed value or `false` is not
  reported. Review candidates are not scored.

---

## [3.23.0] - 2026-12-11

Reviewed configuration proposals: `config propose` turns review decisions that
a phantom import is a false positive into one allowlist entry per module name,
checks each entry with two scans, and writes nothing. `--init` no longer edits
`.gitignore`. A catch-all handler that answers a bare `True` can now be a review
candidate (see Fixed); review candidates are not scored, and findings the fix
does not touch keep their ids.

### Added

- `slop-detector config propose [PATH] --before SNAPSHOT --decisions RECORD
  [--config FILE] [--format json|md] [-o FILE]`. A decision in the verify
  record is review evidence when it is a `REJECT` with a text reason,
  `"classification": "FALSE_POSITIVE"` and `"decided_by": "human"`; decisions
  marked `agent_dev` or `synthetic` are kept apart as controls. `decided_by` is
  what the record says, not a checked identity, and `prove` ignores both keys.
- For each top-level module name of the rejected `phantom_import` /
  `phantom_member` findings, the command scans the project with the current
  configuration and with that name added to `phantom_import_allowlist`, and
  compares the two scans: `REVIEWABLE` (only rejected false positives under
  that name go away, measured the same way), `CONTROL_ONLY` (the same, but on
  control evidence), or `HOLD` with the reasons, for example
  `unreviewed_removed` (the name would also hide findings nobody decided) or
  `ack_removed`. A name with a finding judged real is not proposed
  (`conflicting_decision`).
- The receipt `ai-slop-config-proposal/1` names the snapshot, the verify record
  and the current configuration by sha256 and carries the diff between the
  normalized current and candidate YAML. Exit 0 when every proposal is
  `REVIEWABLE` or nothing is proposed, 1 when one is `HOLD` or `CONTROL_ONLY`,
  2 when an input is refused. The project, its configuration, history and cache
  are not written; you apply the diff. A directory named `config` is still
  scanned as before: only `config propose` is the command.
- `--help` examples show `snapshot`, `prove` and `config propose`.

### Changed

- **Behavior change:** `--init` no longer adds `.slopconfig.yaml` to
  `.gitignore`: an ignored config makes CI, teammates and other checkouts scan
  with defaults. An existing `.gitignore` is kept byte for byte; when it already
  ignores the config, `--init` says so in one line. If an earlier `--init`
  added that line and CI should use your settings, remove it. The generated
  header and the docs now say to commit the file and that it can name internal
  modules, paths and functions.
- The deprecated injection YAML options are now `--emit-calibration-yaml`,
  `--calibration-output` (default `reports/calibration_injection.yaml`) and
  `--calibration-profile`; the 3.22 spellings still work and are hidden from
  `--help`. The payload's `source.analyzer` is `self-calibration`. The module
  is `slop_detector.calibration_injection` (`build_calibration_injection`,
  `write_calibration_injection`, `redact_calibration_injection`); code that
  imported the 3.22 module must follow the new names.
- The analysis cache key is `analysis-cache-v60`: results cached by 3.22.1
  are analyzed again, not reused, so the bare `True` fix below is not hidden
  by an old entry. Existing cache files are kept; old entries are not read.
- `scripts/global_injector.py` and `scripts/retrain_model.py` require
  `--extra-repos`: without it they stop with a usage error instead of reading
  a fixed local directory.

### Fixed

- `failure_reported_as_success` (Python): a catch-all handler around work that
  answers a bare `True` is a success claim when every other value the function
  returns is a success claim too (`True`, `{"status": "ok"}`,
  `SendResult(ok=True)`). Up to 3.22 a bare `True` was always left out, so
  changing `return {"status": "ok"}` to `return True` in the handler made the
  review candidate disappear and `prove` named it a fix candidate while the
  failure was still swallowed. A predicate whose other path answers a computed
  boolean or `False` keeps `True` as a default answer and is not reported.
  Review candidates are not scored. On 14 real repositories (2,125 non-test
  Python files, 1,176 catch-all handlers around work) no handler answers a bare
  `True`, and their findings and scores are unchanged.

### Documentation

- AI_WORK_ORDER: "Proposing a configuration change" (decision keys, gates,
  receipt, exit codes); pointers from CLI_USAGE, PHANTOM_IMPORT and
  SELF_CALIBRATION (weights stay advisory).
- README, GUIDE, CONFIGURATION: what `.slopconfig.yaml` can reveal, and that
  `--init` leaves `.gitignore` alone.

### VS Code extension 3.23.0

- Version only: the extension's behavior is the same as 3.20.0, and it bundles
  the 3.23.0 npm wrapper. `config propose` is a CLI command; the extension
  adds no command for it.

## [3.22.1] - 2026-12-07

Fixes for projects the AI report, the work order and `snapshot` refused with
"the AI report has two items with one id". All three defects date from 3.14.0.

### Fixed

- `dead_code`: a statement after `raise` or `return` inside an `except`
  handler was reported twice, so its penalty counted twice and the two
  findings shared one id. It is now one finding. The score of a file with
  such a statement goes down where the pattern penalty is not already at its
  cap.
- Finding ids on decorator lines: two findings on decorator lines with the
  same text in one class or module (for example `@property  # type: ignore`
  on two methods) got the same id. A decorator line is now addressed by the
  definition it decorates and its place among that definition's decorators.
- Finding ids on equal lines inside one statement or decorator: two findings
  of one rule on lines with the same text inside one call or decorator (an
  argument list that repeats `"x",  # type: ignore`) got the same id. They now
  carry their order inside it (`#1`, `#2`). A finding that shares its id with
  no other keeps it; two findings on one line are still refused as a
  duplicate. When one of several such copies goes and others are left, the
  rest are numbered again, so `prove` holds the missing one (`HOLD`) instead
  of naming it a fix; when every copy is gone each is a fix candidate.
- For both id fixes: findings, severities and scores do not change. The id of
  an affected finding changes once; `prove` against a 3.22.0 snapshot reports
  `measurement_changed` and never reads the changed id as a fix.

### Changed

- The analysis cache key is `analysis-cache-v59`: results cached by 3.22.0
  are analyzed again, not reused.

## [3.22.0] - 2026-12-06

One config per MCP request, a cache for JS/TS results, and a clean structured
stdout with `--js`. Scores, findings and finding ids do not change. The JS/TS
hollow review stays experimental, unscored and off by default.

### Changed: the config an MCP tool reads

- Every MCP tool that scans (`slop_analyze_file`, `slop_analyze_project`,
  `slop_ai_report`, `slop_work_order`, `slop_snapshot`, `slop_prove`) settles one
  config per request, in the order the CLI uses: `SLOP_CONFIG`, then
  `config_path`, then the project's `.slopconfig.yaml` (in the scanned folder, or
  next to the scanned file), then the defaults. The scan reads exactly that file.
- **Behavior change:** before 3.22, `slop_analyze_*`, `slop_ai_report` and
  `slop_work_order` did not read the project's `.slopconfig.yaml` (only
  `config_path`), while `slop_snapshot` / `slop_prove` did, so two tools could
  scan one project with different settings. Now all six read it. To scan with
  another config, pass `config_path`.
- A config that is invalid, missing (including a `SLOP_CONFIG` that names no
  file) or outside the server root is an error on every tool, never a silent
  fallback to the defaults.

### Added: JS/TS results are cached across scans

- A CLI scan stores each JS/TS file's result in the analysis cache that already
  holds Python results (`~/.slop-detector/analysis_cache.db`, or
  `advanced.analysis_cache_db`) and reuses it while the file's bytes and path,
  the scan root, the config and the options the analyzer runs with, the parser
  and grammar versions and the detector version are the same. A repeated scan
  of an unchanged project skips the analysis of its JS/TS files; a reused result
  is the result a fresh analysis gives.
- `--read-only` scans, MCP, `snapshot` and `prove` neither read nor write the
  cache, as before. `advanced.analysis_cache_enabled: false` turns it off.
- Limits: the first scan, with an empty cache, does some extra work per JS/TS
  file (hashing, lookup, storing). There is one entry per file path, so
  alternating between two configs analyzes again. A result whose JS/TS hollow
  coverage is `UNMEASURED` is not stored. Each stored result carries a checksum;
  an entry that no longer matches it is analyzed again. This catches accidental
  damage; it is not protection against someone who can write the cache file.

### Fixed

- `--js` with `--format ai` or `--format ai-md` printed a text summary after
  the report, so stdout was no longer valid JSON Lines or a single work order.
  It is now left out, as it already was with `--json`.

---

## [3.21.0] - 2026-12-04

Hollow-code review for JavaScript and TypeScript, experimental and off by
default. Turned on with `advanced: {js_hollow_enabled: true}` and the `[js]`
extra (tree-sitter), JS/TS files get unscored review candidates of the kind
Python already has: code that reports success it may not have earned. Scores
and the findings of the existing rules do not change, on or off. Independent
accuracy validation (labelled precision and recall) is not part of this
release.

### JS/TS hollow review candidates (experimental, opt-in)

- Off by default: with `js_hollow_enabled` unset or `false`, JS/TS file results
  carry `semantic_findings` and `semantic_coverage` empty and the reports show
  no JS/TS hollow state, as in 3.20, whether or not `[js]` is installed. Installing `[js]` provides the parser; it does
  not turn the checks on. The setting is a boolean validated with the rest of
  the config and read from the config a scan loads (project or single file,
  CLI or MCP, snapshot / prove). Over MCP, as for every setting,
  `slop_analyze_*`, `slop_ai_report` and `slop_work_order` load a config only
  from `config_path`, while `slop_snapshot` / `slop_prove` also read the
  project's `.slopconfig.yaml`. The setting is part of the measurement
  fingerprint, so `prove` reports a change of it as `measurement_changed`. Turned on, the checks add
  analysis time to JS/TS scans.
- Five candidate kinds, each an observation for a person to review, never
  part of the score:
  - `finally_return_hides_failure`: a return in `finally` replaces an error
    thrown in the same `try`.
  - `failure_reported_as_success`: a `catch` that throws nothing returns
    `true` (when the function's other answers are `true` too) or a
    status-only success object such as `{ ok: true }`.
  - `success_before_completion`: a call to an async function declared in the
    same file stands as a statement (the Promise is not awaited) and a success
    return follows in the same block.
  - `input_ignored_with_constant_result`: a function declaration never reads
    a parameter, returns the same constant on every path, and a call in the
    file passes a value at that position.
  - `success_without_effect`: a function declaration returns success on every
    path, and every call it makes resolves to same-file functions whose source
    shows no effect. "No effect" is positive evidence (only constructs known to
    run no code the file does not show), not an effect that was not found; the
    work call must run on every path to the return, and a reachable call cycle
    is not judged.
- When a check cannot decide, it says why instead of guessing: undecided
  functions are counted per rule and reason in `semantic_coverage`
  (for example `effect_contract:open_call` for a call into code the file does
  not show, `input_contract:exported_api` for an exported function whose
  callers are elsewhere).
- Each check reads one file at a time. `input_ignored_with_constant_result`
  and `success_without_effect` cover function declarations only; methods,
  arrow functions, function expressions and callers in other files are not
  covered. A file that does not parse fully is not judged (`UNMEASURED`,
  `parse_error`); test, mock and fixture files and generated files are not
  applicable (`NOT_APPLICABLE`); benchmark files are measured and marked.
  Turned on without the `[js]` extra the checks cannot run (`UNMEASURED`,
  `no_parser`).
- Turned on, `semantic_findings` and `semantic_coverage` of each JS/TS file are filled.
  The AI report header adds `hollow_by_language`, and `report.md` /
  `report.html` add a "By language" line; the existing totals are unchanged.
  The work order groups the new kinds with the hollow and input families.
- `snapshot` / `prove`: a JS/TS candidate that is gone after a change is held
  (`HOLD`, `symbol_unverifiable`), because the function's continuity is not
  checked; one whose file is no longer measured is held (`not_measured`). A
  candidate is never certified fixed by its absence.

### Findings

- `lint_escape` reads suppression comments as the tools do: a `noqa` not
  followed by a colon is bare also with text after it (flake8 and ruff
  suppress the whole line), and `type: ignore` counts only when the comment
  starts with it as a whole word (as mypy reads it).

---

## [3.20.0] - 2026-12-02

Reliability and the people around the fix loop. The same findings come out
faster, two detection defects are fixed, untested automatic edits are
withdrawn, and a person can follow a fix from the report to the receipt by
one id. Independent accuracy validation (labelled precision and recall) is
not part of this release.

### Faster analysis, same findings

- A Python file is parsed once per analysis, and its module, function and
  class walks are shared by the analyses that read them. On a 14-repository
  test corpus, parse calls fell from 5,766 to 2,049 (-64.5%) and AST child
  visits by 46.8% against 3.19.0; a read-only scan of two of the larger
  projects took 15-20% less time (one run each). Findings, coverage
  and scores were identical to 3.19.0 after each step (strict JSON replay).
- Scan coverage checks ignore patterns only for files it reports.

### Findings

- `lint_escape` reads comment tokens: a suppression comment after code on the
  same line (`x = f()  # noqa`, `# type: ignore`, `# pylint: disable=`) is
  now found on lines that contain a string too. A file that cannot be tokenized
  falls back to the 3.19 rule.
- `hydra` is provided by `hydra-core` (provider mapping). An import whose
  provider is not identified now says so ("Provider not identified ...")
  instead of reading as absent, and names the declared distributions whose
  import names are unknown (`evidence.unresolved_declarations`).

### Fix loop: people and agents

- `report.md` and `report.html` show each item's id, the same id the AI
  report, the work order, the verify record and the receipt use (a project
  scan names files from the project root, a single-file scan from that file's
  folder, so their ids differ).
- The prove receipt adds `changed`: counts by state, the ids of the items
  that changed (every item but `PERSISTS` `same_id`; a finding that moved is
  listed) and `new_findings` (the sum of the new occurrences). `prove
  --format md` shows the changed items and any measurement change first, then
  all items.
- `snapshot` and `prove` take `--config` (MCP `slop_snapshot` / `slop_prove`:
  `config_path`). `SLOP_CONFIG` still wins over it, and it wins over the
  project's `.slopconfig.yaml`. A config the scan refuses exits 2. Over MCP,
  the config a scan reads, `SLOP_CONFIG` included, must be inside the
  server's root.

### VS Code extension 3.20.0

- **Show Fix Loop** shows a prove receipt you pick, read-only: whether the
  snapshot and verify record you pick declare its snapshot digest (a
  reference match, not a check that the files are authentic), what the
  receipt holds by decision or rejects, the new findings, any measurement
  change, the changed items, all items and the receipt's limits. A file whose
  real path is outside the workspace is refused. Nothing is edited or
  approved; `REVIEWABLE` is shown as a candidate for review.
- **Fix with Agent** with a 3.20 backend tells the agent to pass one config,
  as an absolute path, to the work order, snapshot and prove, and to check
  `config_path` and `SLOP_CONFIG` on another MCP backend. With an older
  backend the task keeps the 3.19 note.

### Legacy

- `--fix` no longer offers the `pass` / `...` placeholder patches or the
  mutable default argument patch: they changed behaviour without a test that
  the change was right. `--fix` stays deprecated.
- `--gate` (use `--ci-mode`), `--governance` and `--emit-calibration-yaml` are
  deprecated and print a notice to stderr; their output is unchanged.

### Verification

- Full test suites on the candidate source before the version change (the
  release differs in version strings and documentation only): Python 3.14
  2,622 passed, Python 3.8 2,556 passed.
- 14-repository corpus against 3.19.0: all 86 pattern-finding changes are the
  intended ones (74 `lint_escape` added; 6 `hydra` imports move from
  `phantom_import` HIGH to `runtime_unavailable_dependency` MEDIUM), 339
  messages are reworded, and no semantic, claim or scan-coverage difference
  was observed.
- Targeted mutation tests of the new receipt, config and Fix Loop checks:
  every tested mutant was caught by a test.
- Linux CI (Python 3.8 to 3.12, with the MCP and REST tests that must not
  skip) and the wheel and sdist installed in clean Python 3.8 and Python
  3.14 `[mcp]` environments: the CLI, the loop with `--config` and the MCP
  server with the official client.

---

## [3.19.0] - 2026-11-29

The agent remediation loop. An agent can take a finding, fix it and get an
answer to "is it fixed?" that is not its own: `snapshot` before the fix,
`prove` after it. The detector still never edits code; the agent fixes and a
person approves.

### Fix loop

- `slop-detector snapshot <project> -o before.json` records the project
  (`ai-slop-proof-snapshot/1`). `slop-detector prove <project> --before
  before.json` re-scans it read-only and compares it item by item
  (`ai-slop-prove-receipt/1`; `--format md` for a person, `-o` for a file).
  Exit codes: 0 `REVIEWABLE`, 1 `HOLD`, 2 an input it refuses.
- Each item is `FIXED_CANDIDATE`, `PERSISTS` or `HOLD` with its reason. A
  finding that is gone counts only when its code changed and was measured the
  same way; a new suppression or `fp:` declaration, a deleted or renamed
  function, a file that no longer parses, a changed configuration or file set,
  and a new finding hold it. A changed test file is held for a person.
- `REVIEWABLE` is a candidate for a person to review, never an approval. Tests
  are not run (`tests: NOT_MEASURED`); the receipt lists what it does not
  check (`limits`).
- `--decisions verify.json` (`ai-slop-verify-record/1`: ACK, REJECT or UNSURE
  per item) holds a change to a REJECTed item's file (checked per file), a
  change without a decision, a changed file with no ACKed item, and every
  UNSURE item. `held_by_decision` names the items or files each reason holds;
  `reason_meanings` explains every reason code the receipt uses.
- `-o` never overwrites a file that is not a snapshot or receipt.
- Work order ruleset `2.3.0`: editing needs P1-P3; the approved test profile
  (P4) is needed only to run the target's tests. The PROVE suggestion names
  the snapshot and prove commands and their MCP tools.

### MCP server

- `slop-detector mcp` / `slop-mcp` run on the official MCP SDK (`[mcp]`
  extra, Python 3.10+; the base install keeps Python 3.8+). Without the SDK
  the command exits 2 and names the extra; before 3.19 the server framed
  messages with `Content-Length` and a client following the specification got
  no reply.
- Seven tools: `slop_work_order`, `slop_ai_report`, `slop_snapshot`,
  `slop_prove` (with `output` to keep the receipt), `slop_analyze_file`,
  `slop_analyze_project`, `slop_schema`. Every path a tool reads or writes
  stays inside `--root` (default: the working directory).
- On connect the server tells the agent the order (work order, snapshot, fix,
  prove); `slop_schema` carries the same text.
- `slop_work_order` answers with the document as text only: a client that
  shows `structuredContent` instead of the text showed no work order.

### Reports

- `report.md` leads with the result: summary, findings, hollow candidates,
  coverage and next steps, in the order of docs/REPORTS.md; the earlier
  diagnostics follow after a rule. It no longer parses test files again while
  rendering (the test function count column is gone; an unreadable file
  counted 0).

### Legacy `--fix`

- Deprecated: its line edits are never verified, and it says so ("Proposed /
  Applied N unverified edits", with a note pointing to snapshot / prove).
- The `bare_except` patch is removed: on a one-line `except: pass` it dropped
  the handler body and left a file that does not parse.
- An edit set that does not parse, or a file that is not UTF-8, is refused
  and the file is left as it was; an edit keeps the line ending of its line
  (on Windows a write turned an LF file into CRLF).

### Findings

Three edge cases of the 3.18.2 changes:

- A `locals()` / `vars()` snapshot inside a generator expression reads the
  generator's own frame; inside a list, set or dict comprehension it reads its
  own frame on Python 3.8-3.11 and the function's on 3.12+ (PEP 709), using
  the Python version of the project's own `.venv`; when that is unknown the
  snapshot is read as carrying the parameters.
- `dict(locals())` is a copy only when `dict` is the builtin; a rebound name is
  an unknown call that receives the snapshot.
- A well-known top-level name says nothing about a dotted submodule: under a
  namespace marked in `known_deps.yaml` `import_metadata` (`google`, `azure`) a
  missing submodule is `phantom_import` HIGH again; other dotted imports stay
  `undeclared_dependency` MEDIUM, worded for the top-level name, with
  `known_name_scope` and `member_resolution` in the evidence.
- Measured on the frozen 14-repository corpus against 3.18.2: no pattern
  finding added or removed and scores equal; 43 dotted-import findings are
  reworded.
- Analysis cache `analysis-cache-v57`.

### Corrections

- 3.18.2 said a snapshot that reaches the result "carries every parameter";
  it counts as a use of every parameter. The 3.18.2 entry below and its
  GitHub release text (on 2026-11-27) are corrected.

---

## [3.18.2] - 2026-11-26

A reliability patch for agents. Running the tool as the agent documents say
showed findings that would make an agent change code that is already right,
a rule explanation that said nothing, and agent documents that did not mention
the work order. Findings change in two places; scores change where they occur.

### Findings

- `ignored_parameter` treats a `locals()` / `vars()` snapshot as the semantic
  channel does: a snapshot that reaches the result, a call or a stored value
  counts as a use of every parameter (a function that builds its options with
  `{k: v for k, v in locals().items() ...}` no longer has every option
  reported); a snapshot that is dropped (a bare statement, or assigned to a
  name nothing reads) is still no use; a shadowed `locals` is not a snapshot;
  `eval` / `exec` leave every input undecided, so the function is not
  reported. The frame-reader names are defined once and shared with the
  semantic channel. The suggestion no longer says "or remove it": removing a
  parameter changes the signature, so it is dropped only together with every
  caller that passes it.
- An import whose provider was not identified, but whose name is a well-known
  import name listed in `config/known_deps.yaml` (`numpy`, `pandas`,
  `requests`, ...), is `undeclared_dependency` (MEDIUM, `evidence.known_name:
  true`) instead of `phantom_import` (HIGH). The import is still reported; the
  name is real, and which distribution to declare still needs a person. A name
  known nowhere stays `phantom_import` HIGH; its message now reads "Provider
  not found: ..." and its suggestion no longer suggests an invented name.
- Measured on the frozen 14-repository corpus against 3.18.1: 291
  `phantom_import` findings became `undeclared_dependency` at the same
  location (10 distinct names), 8 `ignored_parameter` findings were removed
  (one function), no other finding changed.
- Analysis cache `analysis-cache-v56`.

### Agents

- `explain <rule>` answers with the rule's own VERIFY question (what to check,
  when to ACK and when to REJECT), what a finding does not prove and what a fix
  may not do, from the work order ruleset; Python rules add their default
  severity and description. It answered every rule with the same placeholder
  sentence. An unknown id exits 2.
- Work order ruleset `2.2.0`: every documented rule (57) belongs to a family
  with its own VERIFY question; JS/TS, Go and Rust rules and 11 Python rules
  had only the generic one. The PROVE line states that no command computes the
  comparison yet and that a suppression, `fp:` declaration, configuration
  change, excluded file or unparsable file also removes a finding.
- AGENT_WORKFLOW.md, the Claude Code skill and CLAUDE_CODE_SKILL.md show the
  work order and the AI report as the path for fixing findings, and say that a
  finding that disappears is not proof of a fix.

---

## [3.18.1] - 2026-11-25

A patch release: the VS Code extension is brought up to the 3.18 backend
(and four of its commands that never worked are fixed), and the documentation
is corrected where it no longer described the code. Analysis, findings and
scores do not change; on the detector's own source a scan gives the same
findings, evidence, metrics and project score as 3.18.0.

### VS Code extension 3.18.1

- The `phantom_import` Quick Fix **Allowlist '<module>'** is offered again
  with a 3.18 backend. It read the module name from the finding's message,
  which 3.18.0 reworded (`... known provider supplies 'x'`); both wordings are
  read now.
- **Show Gate Decision** works: the decision is the text block `--gate` prints
  after the analysis (there is no JSON field for it); the command expected one
  and failed (checked with the 3.17.0 and 3.18.0 backends). Output without a
  readable decision is reported as UNVERIFIED, never as PASS or HALT.
- **Show File History** and **Show History Trends** show the backend's tables
  in the Output panel; they asked for JSON the backend does not print and
  failed.
- **Install Git Pre-Commit Hook** installs the backend's hook
  (`GitIntegration.install_pre_commit_hook`: staged `.py` files,
  `--ci-mode hard`, a hook another tool installed is left as is); it called a
  CLI option that does not exist. Where git keeps hooks outside the workspace
  folder (`core.hooksPath`, a worktree, a linked hooks directory) it asks
  first, and it does nothing in an untrusted workspace; the extension declares
  that it does not run in Restricted Mode.
- New icon; the README has the logo, two screenshots, the 57 rule ids of
  PATTERNS.md (it named four that do not exist: `go_print_format`,
  `ruby_array_each`, `noqa_overuse`, `type_ignore_overuse`), the 3.18 import
  rules, and every command.
- Tests without VS Code: the Quick Fix from real 3.17.0 and 3.18.0 backend
  output, and the gate block from real backend output.

### Documentation corrections

- 3.18.0 note, added: the module-root and scan-boundary changes of 3.18.0 apply
  to the import graph too (import cycles, layer boundaries, `--cross-file`).
  `import fhir` inside a regular package that holds `fhir/` was
  `conditional_internal` and is `external`; an import only a link out of the
  scan root could supply was a resolved edge and is `external`. Relative
  imports, `pkg.fhir`, declared roots and `backend/app`-style roots resolve as
  before. Controls in `tests/test_import_graph_resolution_318.py`;
  [IMPORT_GRAPH.md](docs/IMPORT_GRAPH.md) describes it.
- [PATTERNS.md](docs/PATTERNS.md): `phantom_import` was still described as
  CRITICAL and "a direct signal of AI-hallucinated code"; it now gives the 3.18
  definition and links to [PHANTOM_IMPORT.md](docs/PHANTOM_IMPORT.md).
- [MATH_MODELS.md](docs/MATH_MODELS.md): the pattern penalty lists every
  finding that is reported but does not add (score contract `3.18`).
- [HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) drew LDR, inflation and DDC as
  computed in parallel; they are computed in order on one parsed tree.
- [ARCHITECTURE.md](docs/ARCHITECTURE.md) still said the REST API allows every
  origin; [DEVELOPMENT.md](docs/DEVELOPMENT.md) still listed the removed
  `auth/` package; [GUIDE.md](docs/GUIDE.md) called phantom imports
  "hallucinated packages"; the 3.10.0 entry below said only the order of the
  bounded excluded-file sample changed, while which files it lists changed too.
- Source comments and docstrings no longer name private codebases; one
  docstring no longer calls the project scan "parallel-ready" (files are
  analyzed one after another).

---

## [3.18.0] - 2026-11-23

Python import findings are judged by which distribution provides the import
and where that evidence comes from, instead of by spelling and by what the
analyzer happens to have installed. Design and limits:
[docs/IMPORT_PROVIDER_RESOLUTION.md](docs/IMPORT_PROVIDER_RESOLUTION.md).

### Changes you see when upgrading

- Imports of a declared dependency whose import name differs from its
  distribution name (`Pillow` -> `PIL`, `scikit-learn` -> `sklearn`,
  `absl-py` -> `absl`, ...) are no longer reported as `phantom_import`
  (CRITICAL) where the dependency is not installed: they are
  `runtime_unavailable_dependency` (MEDIUM), or
  `declared_outside_primary_metadata` (LOW) when declared only outside
  `pyproject.toml`.
- Import names are compared exactly: with `PyPDF2` declared, `import PyPDF2`
  is declared and `import pypdf2` (which fails at runtime) is no longer
  excused as declared.
- PEP 735 `[dependency-groups]` and `[tool.uv] dev-dependencies` in
  `pyproject.toml` are read as declarations. `[build-system] requires` declares
  for the `setup.py` next to that `pyproject.toml` only, not for the package's
  modules.
- New `undeclared_dependency`: an import whose provider is known but not
  declared on the file's path. MEDIUM; HIGH only when the project's own
  virtual environment identifies the one provider. With several known
  providers (`cv2`, `faiss`) none is named and the candidates are listed.
- `phantom_import` now means no installed distribution, declaration or known
  provider supplies the name. Its message states that, and its suggestion no
  longer says "Verify it exists on PyPI and add it to dependencies": it asks
  which package was meant before anything is installed or declared.
- `phantom_import` is HIGH, at most; it was CRITICAL. On labeled projects not
  used to build the resolver, most imports it reports were real packages
  missing from the declarations, and an invented name could not be told apart
  from a real but unmapped one. Everything that reads CRITICAL changes with it:
  the CI gate no longer counts a `phantom_import` toward
  `critical_patterns_fail` (fail at 3 CRITICAL findings), and purity,
  `has_critical`, history and governance no longer count it as CRITICAL.
  Scores drop by the HIGH/CRITICAL weight difference per finding; that is a
  weaker claim, not fewer defects.
- An import under `if TYPE_CHECKING:` (it does not run) is listed in
  `unverified_imports` (`type_checking_only`, no score); the `else` branch is
  judged as before. After the file adds a directory to `sys.path` (in the
  import's scope or an enclosing one): a directory built from `__file__` that
  holds the module provides it (no finding); a directory not known statically
  (`"../"` and `os.getcwd()` depend on the working directory) withholds the
  import only when the project has a module of that name, listed in
  `unverified_imports` (`sys_path_modified`, no score) with `local_candidates`
  (project-relative POSIX paths). Every other import is judged as before; a
  finding after a directory not known statically carries
  `evidence.sys_path_unresolved: true` (the search path was not fully seen; the
  verdict stands).
- Import resolution reads the project only inside the scan root (for a single
  file, its project root), by real path: a symlink or Windows junction that
  leads out is not followed, listed or read (module index, fingerprint,
  sibling modules, `sys.path` directories, declaration files, the project's
  `.venv`, and the scan's file collection, which collected files behind a
  junction that leads out), and a link cycle is not walked again (an alias
  inside the project keeps its own path). An import only such a link could
  supply, or a verdict resting on a declaration file or environment behind
  one, is listed in `unverified_imports` (`out_of_boundary`, with
  `blocked_paths`) instead of reported. A link's target is part of the
  project fingerprint.
- New `provider_conflict` (MEDIUM): `phantom_member` no longer checks a module's
  names against an installed distribution other than the declared one (a
  declared `jwt` with `PyJWT` installed).
- A virtual environment directly inside the project root (a directory with
  `pyvenv.cfg`) is read as the project's environment, as files only, never
  executed. When present, whether a module is installed is decided there, not
  in the analyzer's environment, and environment markers and platform tests are
  evaluated for its platform and Python version. Without one they are unknown:
  an import under `if sys.platform == ...` is listed in `unverified_imports`
  (`platform_guard_undecided`, no score) instead of reported.
- Every import-evidence finding carries `evidence` in the JSON
  (`import_name`, `provider`, `provider_state`, `environment`,
  `target_platform`, and `marker_evaluation` / `candidates` where they
  apply). Findings of other rules serialize as before. A finding whose provider
  comes from the shipped mapping also carries `mapping_audit`
  (`ARTIFACT_VERIFIED` or `AUDIT_PENDING`, below).
- A finding that means "not declared on this file's path" (`phantom_import`,
  `undeclared_dependency`, `undeclared_optional_dependency`) lists, in
  `evidence.related_declarations`, declaration files in other subtrees of the
  project that declare a distribution which could provide the import: path,
  line (only when unambiguous), distribution, whether it matches by name or
  by known provider, marker, and the file's SHA-256. It is context
  (`CONTEXT_ONLY`), not the file's provider: findings, severities and scores
  do not change.
- Inside a regular package, a sibling `name.py` no longer makes `import name`
  local: the import is absolute and loads the distribution, so an undeclared
  package is reported instead of hidden (a module that imports the package of
  its own name, `pkg/redis.py` importing `redis`). A package module that also
  runs as a script (`if __name__ == "__main__":`), or that falls back to
  `from x import ...` after `from .x import ...` fails, gets an unverified
  `depends_on_run_mode` row instead: which one it loads depends on how it runs.
  Siblings of a script outside a package are local, as before. Such a finding
  carries `evidence.same_named_sibling` (path, module, package or namespace
  package, SHA-256 with a `hash_state` saying why one is missing, `CONTEXT_ONLY`)
  so whoever fixes it sees both readings. A file that links out of the scan root
  is not read for the hash.
- A first-level directory that is itself a regular package is no longer taken
  as a module root because it holds subpackages: `pkg/fhir/` no longer answers
  `import fhir` (the `fhir.resources` distribution), so findings such imports
  had been hiding are reported. A non-package directory holding packages
  (`backend/app`) is a module root as before.
- Work order ruleset `2.1.0`: `undeclared_dependency` and `provider_conflict`
  are in the dependency group, whose question asks which distribution provides
  the name before anything is declared or installed.
- Score contract `3.18`: an analyzer-only `provider_conflict` adds nothing,
  and `undeclared_dependency` adds once per (file, provider). Other weights are
  unchanged; scores change where these findings occur.
- Analysis cache `analysis-cache-v55`: the first scan after upgrading analyzes
  each file again. The project's own environment is part of the cache key, by
  the content of the metadata files read.
- The REST API answers local clients only. It no longer allows every origin
  (CORS `allow_origins=["*"]` with credentials let any web page open in a local
  browser make it scan a path and read the answer); no cross-origin access by
  default, `create_app(allowed_origins=[...])` allows listed origins without
  credentials. Requests whose host name is not `127.0.0.1`, `localhost` or
  `[::1]` (a DNS-rebinding page) get `400`; `create_app(allowed_hosts=[...])`
  adds names and `run_server(host=...)` adds the address it binds. A client
  that called the API from a browser page of another origin must be listed.
- Removed: the experimental `slop_detector.auth` package (OAuth handlers that
  returned simulated tokens and users, a SAML handler that did not verify
  signatures, RBAC, sessions, audit). Nothing in the analyzer, CLI, MCP server
  or REST API used it, its `jwt` import was an undeclared dependency, and it
  was never a supported surface. Code that imported it must remove the import.

### Known limits

- The distribution-to-import mapping shipped in
  `config/import_providers.json` is hand-curated. It was audited only against
  artifacts already on the audit machine, with nothing downloaded: 10 of 30
  entries are `ARTIFACT_VERIFIED` (the files of their import names matched the
  RECORD hashes of a local wheel or installation), 20 are `AUDIT_PENDING`.
- PDM, Rye and Hatch development-dependency tables are not read.
- Of `sys.path` targets, only a directory written inline from `__file__` is
  evaluated.
- An environment behind a link out of the scan root is recognised only under
  a conventional name (`.venv`, `venv`, `env`, `.env`, `virtualenv`).
- `phantom_import` is never CRITICAL in 3.18; CRITICAL would need evidence
  that the import fails where the code runs, which a static scan does not
  have.
- An environment outside the project root, or an explicit target platform,
  cannot be configured yet.
- The names a relative import asks for are not checked: `from .x import f`
  where `x` exists but defines no `f` is not reported.

## [3.17.0] - 2026-11-19

A new default terminal screen, `--interactive` report choice, fix texts that
name only changes the detector accepts, and a work order whose PROVE step can
be followed. How scores are computed and the findings are unchanged; the
`suggestion` / `fix` texts of six rules and the `--gate` recommendation
change (below).

### Changes you see when upgrading

- The default terminal summary is redrawn: the score, its band and a meter
  in a panel ("higher = more warning signs", the findings per severity, the
  files read per language), then `Fix first` (at most 5 findings) and
  `To review (not scored)` (at most 3 candidates) with one line per item:
  the location, the rule and the first clause of the message, cut where it
  does not fit. `Next` shows one step (the one that says where to start,
  or the first) and counts the others; JSON, `--details` and the report
  files keep every step. The `Score` / `Findings` / `Hollow` / `Promises` lines and
  wrapped messages are gone from this screen; `--details`, `--quiet`, JSON
  and every report file are unchanged. A script that read the summary's
  text should read `--quiet` or JSON.
- Progress on a terminal is a box that names the phase (files found per
  language, files analyzed, the score) and disappears when the scan ends;
  it was one updating line. Nothing is drawn when stderr is not a terminal.
- A console that cannot encode box-drawing characters gets the screen drawn
  in ASCII. So does a Windows console without VT processing whose code page
  is East Asian (949, and 932 / 936 / 950): it draws `●`, `·` and `…` two
  cells wide, which made lines wrap and the progress box leave earlier
  frames on the screen.
- With `--interactive`, the summary no longer ends with the line that
  suggests `--interactive`.
- `review` (`audit`) text says what its verdict judged:
  `Verdict: WARN - per file: 0 failed, 2 warned of 129 files`. The verdict
  is the CI gate's, which judges each file; `overall_status` is the score
  band of the whole project, so a WARN next to `clean` was correct but read
  as a contradiction. The JSON is unchanged.
- `--gate`: a HALT recommends fixing only the conditions that failed
  (`Recommend: Reduce empty/placeholder code (LDR).`); it listed all four
  metrics whatever stopped the gate, including DDC for a project where DDC
  was not measured. When all four fail, the sentence is the one it was. The
  `recommendation` value in the gate's JSON changes the same way; the
  decision, its conditions and the audit hash do not.
- Six fix texts recommended a change the detector does not accept, so
  following them gave the same finding back. They now name only changes that
  resolve the finding and say what does not: `empty_except` (log, re-raise or
  return a failure; a comment alone does not resolve it), the optional import
  guard (bind the fallback in the handler), `return_none_placeholder`
  (implement it or remove it with its callers; a docstring does not resolve
  it), `todo_comment` (a TODO with a ticket number is still a TODO), the two
  `lint_escape` suppressions (a rule-specific `# noqa` is still reported),
  and `placeholder_variable_naming` (`patterns.disabled`; the
  `domain_overrides` it named exists only for `god_function` and
  `nested_complexity`). Only the `suggestion` / `fix` text changes: findings,
  scores and the rest of the JSON are byte-identical. The analysis cache is
  `analysis-cache-v54`, so the first scan after upgrading analyzes each file
  again.
- The AI work order shows each item's `cause_key` next to its `semantic_key`;
  PROVE compares both, and a block showed only one. The backlog says that its
  keys are in the JSON Lines.
- The MCP server (`slop-detector mcp`) is no longer recommended in the README,
  the guides or the Claude Code skill: it frames each message with a
  `Content-Length` header, while the MCP specification's stdio transport is
  newline-delimited JSON, so a client that follows the specification gets no
  reply. The server itself is unchanged; a test holds the docs to what it
  does.
- The VS Code extension is 3.17.0: it bundles the 3.17.0 npm wrapper; the
  extension's own behavior is unchanged.

### Added

- `--interactive`: after the summary, choose which report files to save
  (`[1] HTML  [2] Markdown  [3] AI work order  [4] JSON`, Enter to finish).
  A choice writes the file `--report-dir` writes, under `slop-report/`;
  nothing is written before a choice. It asks only when the option is given
  and stdin and stdout are both terminals: without the option no scan waits
  for input, and with it but no terminal the scan prints a note and returns.
  Refused (exit 2) with an option that already decides the output
  (`--json`, `--output`, `--quiet`, `--format ai`, `--report-dir`), a CI
  option (`--ci-mode`, `--ci-report`, `--ci-claims-strict`), `--read-only`,
  or any option `--read-only` itself refuses (it writes a file, changes
  state or runs something other than the scan report: `--fix`, `--init`,
  the history options, ...).

---

## [3.16.3] - 2026-11-18

A fix for files with an `fp:` declaration. Scoring, the scan JSON format and
the gate are unchanged.

### Fixed

- A file with an `fp:` declaration failed to load from the analysis cache,
  so every scan after the first one lost it: a single-file scan ended with
  "Analysis failed" (exit 1), and a project scan left the file out of its
  results and its file count, with an error on stderr. The cache now reads
  the declaration back as it was written. The first scan after upgrading
  analyzes each file once more, as after any upgrade (the cache key includes
  the installed packages); later scans use the cache. `--read-only` scans,
  MCP and REST (read-only by default) were not affected because they do not
  use the cache.
- Before upgrading, the cache can be turned off in `.slopconfig.yaml`:
  `advanced: {analysis_cache_enabled: false}`.

---

## [3.16.2] - 2026-11-18

Self-calibration says where its evidence comes from and how far it can be
trusted; history records every analyzed language. How scores are computed
and the scan JSON format are unchanged. One case changes results: a
suppression comment with words after `fp:` now suppresses only the rules
before `fp:`, so such a line can show findings again, and its file's score
and the gate's decision can change with them.

### Changes you see when upgrading

- The first scan upgrades `~/.slop-detector/history.db` once, keeping the
  database as it was in `history.pre-v7.db`, and prints one notice. Some
  history commands of older releases fail on the upgraded database; restore
  the copy to go back (`docs/HISTORY_TRACKING.md`).
- A directive with `fp:` followed by words suppresses only the rules before
  `fp:` (a reason containing `all` or a rule id suppressed those too), so such
  a line can show findings again.
- `--self-calibrate` shows evidence per rule and calls the per-rule number an
  unchanged-warning rate (no false-positive label or exclusion advice).

### Calibration evidence

- `# slop-disable-next-line <rule> fp: <reason>` declares a finding a false
  positive. It suppresses what the plain directive suppresses and changes no
  score; the ledger entry gains `declaration` and `reason_sha256` (only for a
  declaration; other entries are unchanged). Valid for one rule, a non-empty
  reason and the next-line form; otherwise a plain suppression.
- Fix: the words after `fp:` were read as rule ids, so a reason containing
  `all` or a rule id suppressed those rules too. Only the rules before `fp:`
  are rules now. A directive with `fp:` and no rule suppresses nothing, as
  before.
- History rows gain `withheld_evidence` (nullable; older rows are kept as
  they are): per rule what the scan suppressed (plain or declared), could not
  measure, masked or ignored. The reason of a declaration is stored only as
  its SHA-256.
- The calibration result (`SelfCalibrator.calibrate`, shown by
  `--self-calibrate`) reports per rule how often each
  evidence state occurred between comparable runs (`verified_fix`,
  `unchanged_warning`, `user_suppressed_unverified`,
  `user_declared_false_positive`) and the declarations bound to file, line,
  file hash and measurement fingerprint. `unchanged_warning_rate` names what
  `per_rule_fp_rates` counts. The weights it recommends are unchanged: no
  evidence state is a learning label.

### History of all four languages

- History records every analyzed file, Python, JS/TS, Go and Rust (the CLI
  and the API project route recorded Python files only). Each row (schema
  v7, `provenance_state = "v7"`) records `language`, `parser_mode` and
  `unmeasured_metrics`.
- LDR, inflation and DDC hold a value only when measured and counted, else
  NULL with the reason: `not_supported` (JS/TS, Go, Rust), `skipped` (file
  role, `--patterns-only`, no executable code), `parse_error`. Fix: a Python
  file that did not parse stored placeholder values (LDR 0.0, inflation 999,
  DDC 0.0) as measurements, and a skipped metric stored its unused value.
- A database made before 3.16.2 is rebuilt once, in one transaction, so the
  three metric columns accept NULL: every row, id, value and the id sequence
  are kept; a failed rebuild leaves the table as it was.
- Before that rebuild the database is kept as it was, once, in
  `~/.slop-detector/history.pre-v7.db` (an existing copy is never
  overwritten): a SQLite backup checked for integrity and for the same
  schema, rows, ids and sequence, with the database's permission bits. A
  copy that fails or does not match stops the upgrade and leaves
  `history.db` as it was: a scan still runs with the same output and exit
  code and says in one stderr line that history was not recorded; a command
  that reads history says it could not be opened and exits 1 (no
  traceback); the error is in the debug log. A write by another process
  between the copy and the upgrade's write lock stops the upgrade the same
  way (the copy would miss it; debug cause `CONCURRENT_WRITE_DETECTED`); the
  next run makes a new copy. So does an older table that another process
  created after the check found nothing to copy: it is never upgraded
  without a copy. The upgrade prints one notice
  naming the copy's file, never an absolute path. Going back to 3.16.1
  needs that copy: 3.16.1's `--show-history` fails on a row with a NULL
  metric and its `--history-trends` on a day without an LDR value (both
  run with 3.16.1); the way back is in `docs/HISTORY_TRACKING.md`.
- Rules nobody looked at are unmeasured evidence: every rule when no pattern
  ran (a parse error, a role that skips patterns), and the rules a language's
  fallback reader does not measure. None of them can be a `verified_fix`.
- Fix: JS/TS, Go and Rust rows stored the path as the scan was given it
  (relative to the working directory), so `--show-history` did not find
  them and one file had a different key per working directory. Every row
  now stores the absolute path.

### Self-calibration preview

- Reading history for calibration writes nothing: the database is opened
  read-only, and an older schema is read as it is (it was migrated before).
- Runs read by different parsers are not compared; scanning the same bytes
  again adds no evidence; a pair with an unmeasured metric gives no
  weights-search event (`unmeasured_metric_pairs` counts them).
- `--self-calibrate` shows the evidence states per rule. The per-rule rate is
  shown as an unchanged-warning rate: the screen no longer calls it a
  false-positive rate or proposes excluding a rule because of it.
- `--self-calibrate --json` prints the report as data with
  `"applied": false`, and the same exit code as the screen. It writes
  nothing. `--apply-calibration` stays refused (exit 2).
- `tests/calibration_oracle.py`: synthetic history with a known answer, held
  out and scored for false positives and false negatives apart. Over 20
  seeds of 300 files, the learner's best candidate was the true weights in
  20 of 20 runs when every flagged real problem was fixed and in 0 of 20 when
  nine in ten were left unfixed; its held-out false-negative rate then
  averaged 0.192 against 0.079 for the current weights. The confidence gate
  withheld 19 of those 20; the one it passed had fewer false positives and
  more false negatives.
- The result says what `ok` rests on: `candidate_gap_passed` (the best
  candidate is at least 0.10 ahead of the second on this history's own
  labels) and `externally_validated: "not_tested"` (no data with a known
  answer was scored). The screen prints this under the status; `ok` and the
  exit codes are unchanged.
- The screen shows the `verified_fix` state as "Warning resolved - code
  correctness not verified"; the JSON key is unchanged.

### Documentation

- `docs/HISTORY_TRACKING.md` no longer says the `--export-history` JSONL
  feeds the ML pipeline's JSONL loader: the loader reads `code` and `label`
  lines, which the export does not have.

- `docs/GUIDE.md` says how its counts relate: 37 Python rules are 34 pattern
  checks plus 3 dependency-declaration checks, 55 rules in all languages. A
  test holds both totals to the registry table in `docs/PATTERNS.md`.
- `docs/GUIDE.md` no longer documents an adversarial-validation command this
  package does not install. A test requires every shell line of the guide to
  start with this package's own command or a common tool.

---

## [3.16.1] - 2026-11-17

Rust files are analyzed. JS/TS and Go file rows in the HTML and Markdown
reports show their score. There is no 3.16.0 on PyPI or npm: that number was
used by a VS Code Marketplace build only.

### Changes you see when upgrading

- A project with `.rs` files gets Rust findings. They count toward the project
  score and are judged by `--ci-mode` like JS/TS and Go files, so the gate's
  decision can change for such a project.
- JSON, REST and the npm types gain `rust_file_results`;
  `scan_coverage.analyzed` and `scan_coverage.analysis_modes` gain `rust`
  (additive keys).
- The Markdown report's Scan Coverage table has one column per analyzed
  language (a Rust column is added).
- With the `[go]` extra installed, Go results say `ast_mode: false` and
  `scan_coverage.analysis_modes.go` says `mode: regex`, `ast_available: false`
  (they said `true` / `tree_sitter_ast`). Go findings and scores are unchanged.
- Go files, and JS/TS files read by the regex fallback, no longer report
  findings for text inside strings or comments (see Fixed): their scores can
  drop, and a file that failed the gate on such text no longer does.
- The `--ci-report` body starts with the gate's verdict and its reason, lists
  the files that could not be analyzed (path, language, error), and names
  files by their path in the project instead of their base name.
- The third next step names the file with the most severe findings in any
  language ("Start with `svc/main.go` (3 critical ... finding(s))"), where it
  named the top Python hotspot or said "Run `slop-detector review .`".
- Finding messages of Go and JS/TS use " - " instead of an em dash; the
  `go_empty_func` fix reads "Implement the function body, or remove the
  function if nothing needs it". Finding ids are unchanged (they do not
  include the message).
- In the Markdown work order a code block is fenced with its file's language
  (`rust`, `go`, `javascript`, `typescript`, `python`), not always `python`.
- A project without a Python file: the metric table (and `metric_guide` in
  JSON) shows inflation and DDC as `N/A (Python only)` where it showed
  `0.00x` and `0.00%`, and the next steps (`next_steps` in JSON) no longer
  name DDC as the top concern or advise the `sweep` commands, which read
  Python files. `avg_inflation` and `avg_ddc` in JSON are unchanged (0.0).
- `--gate` judges only what was measured. On a project without a Python
  file it no longer halts on `ddc=0.000 < threshold=0.5`, and it no longer
  records `jsd=1.0000` for an inflation nobody measured: both read `n/a`,
  the output says `Not judged: di2, jsd`, and the decision can change from
  HALT to PASS. A scan that could not analyze every file now halts
  (`analysis incomplete: N file(s) could not be analyzed`), where it could
  pass on the files that were read; a project with nothing measured halts as
  `not evaluated` instead of on `ldr=0.000`. A gate decision gains
  `not_measured` (additive); the audit hash of a decision on measured values
  is unchanged.
- A project where nothing was measured: the next step reads "Not evaluated:
  no file was measured ..." (it read "All metrics are healthy - no action
  needed"). A clean project without a Python file reads "All measured
  metrics are healthy".

### Added

- Rust analysis. Rules, outside test code: `rust_todo_macro` and
  `rust_unimplemented_macro` (high: the call panics when reached),
  `rust_dbg_macro` (medium), `rust_todo_comment` (TODO/FIXME/HACK/XXX, low,
  reported, not scored); each finding carries a fix. Calls inside strings,
  comments and `macro_rules!` bodies are not calls; items under
  `#[cfg(test)]`, `#[test]` or an attribute ending in `::test` are test code.
  A token scanner (any Python) measures every rule; the `[rust]` extra adds
  tree-sitter-rust on Python 3.10+ and installs nothing on 3.8/3.9. Both
  readers report the same findings. Cargo's `target/` is skipped for Rust
  files only and listed as excluded in scan coverage. A `.rs` file neither
  reader can read is a failed file in scan coverage. File score: a stub call
  weighs 25 points and a `dbg!()` call 5 per 100 lines, a file shorter than
  100 lines counting as 100 (one stub call alone is 25 points in any file and
  does not fail `--ci-mode hard`; three in a short file reach the critical
  band), plus the logic density penalty.
- VS Code extension: activates on and analyzes `.rs` files.

### Fixed

- A scan ended with `UnicodeEncodeError` while printing its terminal summary
  when stdout was redirected on Windows and a finding message held a
  character the console encoding cannot (an em dash on cp949, a user's Korean
  TODO text on cp1252); `--report-dir` then wrote no file. The CLI now prints
  such a character escaped; report files are UTF-8 and keep it.
- Text inside strings and comments was read as code: the JS/TS regex
  fallback reported `console.log(...)` and `: any` written in a string, and
  the Go reader `fmt.Println(...)`, `panic(...)`, an empty function and a TODO
  written in a string or raw string. Braces in a Go string ended a function
  early (a long function was not reported), and a one-line `/* */` after code
  turned every later line into a comment. Both readers now judge code with
  strings and comments blanked, and comment rules read only comments.
- The terminal summary read text of the scanned repository as formatting
  tags. A path such as `app/[id]/page.jsx` was shown as `app//page.jsx`, a
  hollow candidate lost the input it names (`save_record [record]:` read
  `save_record :`), text in brackets inside a quoted docstring was dropped,
  and a docstring holding `[/x]` ended the summary with a `MarkupError`
  traceback. The summary now prints such text as it is (`--details` already
  did).
- Terminal summary: a next step that does not fit the line continues under
  its own text (it continued at the left edge); a scan of `.` is headed by
  the folder's name, not by `.`; the line `[INFO] Analyzed 1 Rust files`
  above the summary is printed with `--verbose` only.
- Advice and a gate decision rested on a metric nobody measured. Inflation
  and DDC are averages over Python files; with no such file the average of
  nothing was 0.0. A project of Rust and JS/TS files was told "Top concern:
  Dependency Usage Ratio (DDC) = 0.00%" and to run `sweep unused-deps`,
  `--gate` answered HALT on `ddc=0.000`, and the Markdown report's summary
  said `Inflation (Jargon) 0.00`. A Python project whose only files have no
  executable code was affected the same way. Such a metric now reads N/A and
  is neither a concern nor judged. The same rule now holds for the whole
  result: with nothing measured the advice said "All metrics are healthy",
  and `--gate` passed a scan in which a file could not be analyzed.
- `--ci-report` gave no reason when the hard gate failed only because a file
  could not be analyzed ("1 clean, 0 with issues"), and its message read
  "Build FAILED: analysis incomplete ... | Build PASSED: ...".
- The next steps and the terminal summary passed over files of other
  languages (the priority hotspots cover Python files only; the hotspots
  table now says so), and the terminal summary did not say that a file could
  not be analyzed.
- Two findings of one rule on one line were two identical rows in report.md,
  the HTML report, `--details` and the terminal; they show their locator.
- The Markdown work order's `target:` was empty for `--project .`.
- The headline score of a project said only "(score band)"; it says it is
  weighted by lines of code.
- A long-lived process (MCP server, watch mode) could miss a package
  installed or uninstalled right after its last look at the environment: a
  search-path directory was identified by its mtime, which a second change in
  the same tick keeps. A directory changed in the last two seconds is now also
  identified by its listing.
- `SlopDetector.analyze_file` (and the REST and MCP single-file paths) told
  the caller of a JS/TS, Go or Rust file to use `analyze_js_file` or
  `analyze_go_file`; it names the language and
  `analyze_language_file(language_registry.spec(...), path)`.
- Go: with tree-sitter-go installed, a Go result said `ast_mode: true` and
  scan coverage said the Go files were read with tree-sitter, although the
  analyzer's tree-sitter path only reused the regex result. The analyzer now
  has the one (regex) path, and its results and scan coverage say so.
- `report.html` and `report.md` listed JS/TS and Go files with score `N/A`
  although their score counts toward the project score; they show it now.
- VS Code extension: `.jsx` and `.tsx` files were not analyzed in the editor
  (its file filter knew `.js` and `.ts` only, and it did not activate on the
  `javascriptreact` / `typescriptreact` language ids), although project scans
  analyze them. The extension now keeps one language list that a test checks
  against the backend's languages.
- VS Code extension: a Go or Rust file showed the summary line of a Python
  file (`LDR ... Inflation: 0.000 DDC: 0.000`); it shows its language and
  LDR-equivalent, like a JS/TS file.

### Documentation

- The `[js]` and `[go]` extras need Python 3.10+ (tree-sitter 0.25 requires
  it); on 3.8/3.9 the install command fails to resolve and installs nothing,
  and the base package reads those files with its fallback readers (the
  checks a fallback cannot measure are listed in
  `scan_coverage.analysis_modes`). Earlier text said 3.9.
- Go: the analyzer reads every file with its regex reader; `[go]` installs
  tree-sitter-go, which the analyzer does not use yet. The docs no longer
  describe Go as tree-sitter analysis.
- `docs/ADDING_A_LANGUAGE.md`: how a language is added and what the tests
  enforce.
- README: rewritten. It opens with what the tool is and a quick start,
  then shows the terminal screen (a picture of the real output,
  `docs/assets/cli-summary.svg`), the HTML report and the outputs for AI
  agents, and gives VS Code, CI/CD, AI agents, local calibration and
  security a short section each. The full reference moved to
  `docs/GUIDE.md`, the release history to `docs/RELEASE_NOTES.md`; every old
  section anchor is a section of the README again or leads to its new
  place. The VS Code badge (the shields.io one was retired) shows the
  Marketplace version and installs.
- README: "No API key. No network calls." `tests/test_no_network.py` runs a
  project scan and writes the Markdown, HTML and AI reports with every
  network connection refused, and requires that none was attempted.
- VS Code extension 3.16.2 (Marketplace): built from this release. The
  3.16.1 build carried the npm wrapper's version 3.15.2, so without an
  installed CLI it fetched `ai-slop-detector==3.15.2` (no Rust) and with
  one it warned of a version mismatch; and three links of its Marketplace
  page (work order, patterns, changelog) led nowhere. Its README links are
  absolute now. The headline no longer says "AI-generated code": the tool reports
  signals in the code and does not tell who wrote it.
- `docs/PATTERNS.md` has a Rust section; the guides that listed the
  analyzed languages (CI, CLI, architecture, work order, how it works) name
  Rust.
- CI: the Go job is named "Go Analyzer" (it was "Go Analyzer
  (tree-sitter)"; Go files are read by the regex reader).

---

## [3.15.2] - 2026-11-13

The CI gate judges JS/TS and Go files. Findings, scores and the analysis are
unchanged; the gate's decision can change.

### Changes you see when upgrading

- A project with JS/TS or Go files can fail `--ci-mode hard` (or be warned or
  quarantined) where it passed before: those files are now judged.

### Fixed

- `--ci-mode` (hard, soft and quarantine; CLI, MCP and REST share it) read
  Python file results only. A project of one Go file with five `panic()` calls
  (three critical `go_panic` findings, score 100, CRITICAL_DEFICIT) passed
  `--ci-mode hard` with exit 0, although those files already counted toward the
  project score. JS/TS and Go files are now judged with the thresholds of a
  Python file: a score at or above the critical band or three critical
  findings fail, a score in the suspicious band or five high findings warn.
  They have no inflation or DDC metric, and an unmeasured metric is never
  judged. Quarantine records a JS/TS or Go file with its own score.
- The 3.15.1 README and docs/CI_CD.md said the gate judges Python files only;
  they now describe the gate as it is.

## [3.15.1] - 2026-11-13

Every finding now reaches every human report, with its fix. Findings, scores
and the analysis are unchanged.

### Fixed

- `report.md` (`-o report.md`, `--report-dir`) lists its findings from the
  report view behind the HTML report: JS/TS and Go findings appear (they never
  did), each finding carries its own fix (most read "Review specific line for
  code quality improvements."), the report names the tool version, and the
  fixed closing text ("Files with scores > 0.5 ...", "Purify Terminology")
  that ignored the scan is gone. A files table follows the findings.
  3.14.0 said every human surface reads one report view; for the findings of
  `report.md` and `--details` that was not true until now.
- `--details` (plain and rich) lists every finding and hollow review candidate
  with its location, rule, evidence and fix. Before, it listed findings only
  for files in a deficit band, so a scan could report "9 pattern findings are
  open, review them" and show none; JS/TS and Go findings and the hollow
  candidates were not listed at all. The single-file rich report listed no
  findings either.
- JS/TS findings from the regex fallback (the default install, without
  `ai-slop-detector[js]`) and the Go `go_fmt_print` and `go_todo_comment`
  findings had no fix, shown as `fix [DERIVED]: MISSING` in the AI report and
  work order. They carry the same fix text as the tree-sitter path (one table
  for both parsers) or a new one for the two Go rules.

### Documentation

- CI: `--ci-mode hard` judges Python files only. JS/TS and Go files and
  their findings are reported but not counted by the gate, even when they put
  the project in a deficit band; README and docs/CI_CD.md now say so.
  Counting them is a behavior change planned for a minor release.
- docs/REPORTS.md: the item id is built from the semantic key and the locator
  (no line number), and the 3.14.0 example header names `analysis-cache-v53`.

## [3.15.0] - 2026-11-13

The AI work order (`--format ai-md`) groups its items into families, binds
each file once, and reads itself back before it is written. The JSON Lines
report (`--format ai`), findings, scores and the analysis are unchanged.

### Changes you see when upgrading

- The work order names its own format, `ai-slop-work-order/2 markdown work
  order`, beside its records' `ai-slop-report/1`. A tool that parses the
  Markdown work order reads item blocks as `#### Wnn ...` under family
  headers `### Gnn ...` and the file hash from the `## FILES` table; the
  item fields themselves are unchanged.

### AI work order

- Families: items that share kind, rule, severity, fix, channel state and
  evidence shape (the evidence sentence with quoted names and numbers
  replaced) are grouped for display. The family header (`### G01 ...`) states
  the shared fix and channel once; every item keeps its own block (`#### W01
  ...`: id, location, locator, binding, evidence, promise, code), its own
  verdict and its own response line. Severity stands in for a fix-risk tier,
  which the detector does not compute yet.
- `## FILES`: every file once with its scan-time SHA-256 and binding (MATCH,
  VOID HOLD, MISSING HOLD); item blocks and index lines point to it (`B01`)
  instead of repeating the hash. Paths come last on these lines, since a path
  may hold spaces.
- Read-back check: before it is written, the document is read back. Every
  item appears exactly once, bound to its file's hash, under a family whose
  fix and channel are its own, and family counts add up; every field an item
  block shows (kind, rule, severity, file and line, locator and semantic key,
  evidence, promise) and every field an index line shows (severity, rule,
  file and line) equals the item's record. Otherwise nothing is written:
  `the work order is not lossless`.
- Token budget: family headers are paid for in the allocation. An item's
  evidence form is the cheaper of T2 (signature, evidence, range to read) and
  T1 (the whole function): a short function whose whole body costs less than
  its excerpt is drawn whole, and the whole-body pass goes on past it to the
  longer items. On a snapshot of this repository (227 items, same script),
  the auditor work order at 32,000 estimated tokens shows the evidence of 144
  items instead of 113 with 3.14.2, 71 of them whole instead of 6; at 16,000,
  18 instead of 12.

### VS Code extension

- "Copy work order" also carries the item's family header and its FILES row,
  and still reads a work order from a 3.14 backend.

## [3.14.2] - 2026-11-12

One defect of the AI outputs with tree-sitter installed, and the JS/TS and Go
fix of the VS Code extension. Findings, scores and the analysis are unchanged.

### Fixed

- Two JS/TS or Go findings of one rule on one line (`(a: any, b: any)`) had
  one id, so the AI report, the work order and `--report-dir` refused the whole
  project ("the AI report has two items with one id"). Seen with tree-sitter
  installed (`ai-slop-detector[js]`); the regex fallback reported only one of
  the two. Such findings are now located by their column (JS/TS, `L38C12`) or
  their order on the line (Go, `L7#2`); a finding alone on its line keeps its
  locator and its id.

### VS Code extension

Shipped first in the Marketplace build of 3.14.1 (built after that tag) and
part of 3.14.2.

- JS/TS and Go files: a file analyzed on its own comes back from the backend
  in the project shape (its result under `js_file_results` /
  `go_file_results`), which the extension rejected ("CLI output schema
  mismatch") and so showed no line findings for these languages. The
  extension now reads that result: line highlights, hover, Problems, the
  Issues view and "Copy work order" work for JS/TS and Go. Analyze
  Workspace lists JS/TS and Go files too.
- For those files the summary, the status bar tooltip and the Issues view
  show the language and its LDR-equivalent instead of the Python-only
  inflation and DDC values (which they printed as 0).
- Checked in VS Code 1.145.3 with the packaged extension on
  `examples/demo_project`: diagnostics, hovers (docstring promise, merged
  promise), the copied work order for a Python and a JS item, the
  changed-file marking and its removal after a revert.

## [3.14.1] - 2026-11-12

Two defects of the 3.14.0 AI outputs, and the VS Code extension brought up to
the 3.14 report surfaces. Findings, scores and the analysis are unchanged.

### Fixed

- `--format ai` and `--format ai-md` written to stdout failed with
  `UnicodeEncodeError` on a console whose code page lacks a character of the
  report (cp949 on a Korean Windows: an em dash in a JS rule message, a
  docstring promise or a code excerpt). Both are now written to stdout as
  UTF-8, the encoding of the `-o` file. Output to a file was not affected.
- A file scanned on its own was located as `.` when the scanned root was the
  file itself (a single JS/TS or Go file): in the AI report, the work order
  (`at [FACT]: .:3`) and the human reports. It is located by its name.
- npm types: file results declare `claim_findings`, `claim_coverage`,
  `source_sha256` and `content_origin`, which the 3.14.0 types left out.

### VS Code extension

Needs the 3.14 backend; 3.14.1 for the two fixes above (the extension itself
works around both on a 3.14.0 backend).

- Docstring-promise candidates (`claim_without_mechanism`) appear with the
  hollow candidates: Information diagnostics, purple highlights, the Issues
  view, and a hover with the promise, what the body needs and what was
  found. A promise merged into a finding is shown on that finding.
- "Copy work order for an AI agent" copies the item as the backend's
  `--format ai-md` writes it (contract, the rule's VERIFY question, the item
  block, the response form); mode from `slopDetector.workOrderMode`
  (`auditor` default, or `agent`). It reads the work order from a file.
- Export Report offers the AI work order (auditor with an optional token
  budget, or agent); the bundle description lists `ai-report.md`.
- A file that differs from the bytes its analysis read (unsaved edits or a
  change on disk) has faint, dotted highlights, an "Analyze again" link in
  the hover, and "changed" in the status bar and the Issues view.
- The hover, the status bar tooltip and the Issues view state what each
  channel measured (`pattern`, `hollow`, `promises`); a channel that did
  not run reads "n/a" or "not measured", never 0. The status bar follows
  the active editor.
- README links resolve against the extension's own folder in the vsix (see its
  Development section).

## [3.14.0] - 2026-11-12

New report surfaces for people and for AI agents, and a separate, unscored
channel for code that reports work it does not do.

### Changes you see when upgrading

- The default terminal output is a one-screen summary (top 5 findings, top 3
  hollow candidates, next steps). `--details` prints the full tables of 3.13,
  `--quiet` one line; per-file `[INFO] Analyzing` lines moved to debug. JSON
  output (`--json`) only gains keys. Exit codes do not change.
- Next steps no longer say "no action needed" while pattern findings are open;
  the score band is unchanged.
- Pattern channel (scored): an empty registered *method* is a
  `pass_placeholder` unless its summary sentence or a comment in its body
  declares the no-op (a registered module function such as a `click.group`
  stays exempt); a comment that marks the body unfinished ("not ready yet",
  "currently unavailable") keeps the finding; text that reports work as done
  ("uploaded successfully") is never a declared answer; fixed text returned
  where the docstring promises a state lookup ("Check the status") is
  reported. `ignored_parameter`: in a class named as a base or a null object,
  only a method that reads none of its inputs is exempt; a sibling family needs a member
  handed over by value (a dispatch table, a registered callback), not only the
  same parameter names.
- Analysis cache `analysis-cache-v53`; older entries are not served.

### Reports

- One report view behind every human surface: findings and review candidates
  are separate kinds, each channel states its measurement state
  (`MEASURED`, `SKIPPED`, `UNMEASURED`; never "0 findings" for a channel that
  did not run), and hollow results carry their denominator.
- HTML report: one self-contained page (inline CSS and script, a CSP that
  allows no network request, every repository string escaped) with a page-1
  brief; `-o report.pdf` prints it to A4 with an installed Chrome, Edge or
  Chromium (nothing is downloaded; without a browser the command fails with
  `ENV_BLOCKED`, exit 2, and writes nothing).
- AI report `ai-slop-report/1` (`--format ai`, JSON Lines): a header with the
  rules shared by every item and one record per item; every record is checked
  against the schema before anything is written (fail closed, exit 2);
  `--ai-limit N`. MCP tool `slop_ai_report`; npm `aiReport()`.
- AI work order (`--format ai-md`): the same records as one Markdown document
  for an agent: contract, hard stops, forbidden changes, invariants, a VERIFY
  question per rule, one block per item and a response form.
  - `--ai-mode auditor` (default: code excerpts, read-only) or `agent` (no
    code copied; preconditions P1-P4 start `NOT-MEASURED` and every item holds
    until they pass; the document grants no right to change code).
  - Rule texts come from `config/work_order_rules.json`
    (`ai-slop-work-order-rules/2`), strictly validated and identified by the
    SHA-256 of its canonical JSON; a missing or invalid ruleset fails every AI
    report closed.
  - `--ai-token-budget N` (auditor): each item drawn whole, as signature and
    evidence, or as one index line, breadth first in priority order; no item is
    left out; a budget below the index of every item is refused with
    `BUDGET_UNSATISFIABLE` and the least budget that holds. Tokens are
    estimated as characters / 4. `--ai-limit` and `--ai-token-budget` together
    are refused.
  - Repository text (evidence, file paths, docstring promises) is printed on
    one line, so it cannot open a section of the document.
  - See [docs/AI_WORK_ORDER.md](docs/AI_WORK_ORDER.md).
- `--report-dir DIR` writes `report.md`, `report.html`, `report.pdf`,
  `ai-report.jsonl`, `ai-report.md` and `scan.json`, lists what it could not
  write and exits 2 when incomplete; `--read-only` refuses it.
- Item identity: an id is built from the rule, path, enclosing symbol,
  subject and the text of the line (no line number), plus a structural locator
  that tells identical copies apart; two items with one id fail the report
  closed. Each item is bound to the SHA-256 of the bytes the scan analyzed
  (`source_sha256`, `content_origin`); a file changed after the scan is shown
  as `VOID HOLD`, a result without the hash as `MISSING HOLD`, with no code.
  `prove_state` tells a fixed item from a moved or reworded one.

### Hollow channel (review candidates, not scored)

- A closed module call graph finds `success_without_effect` (a function that
  reports success while every call it makes resolves to module code with no
  effect), `input_never_used` (a value passed through module helpers that drop
  it), `failure_reported_as_success`, `finally_return_hides_failure`,
  `success_ignores_outcome` and `effect_never_runs` (a coroutine or generator
  called as a statement). Calls the graph cannot follow are counted with their
  reason (`external`, `dynamic`, `ambiguous`, `module_defined_unresolved`,
  `unclassified`), and a function whose effect cannot be decided is
  `EFFECT_UNKNOWN`, never a candidate.
- Docstring promises: the first sentence's own action (pagination, parallel
  work, aggregation, rejection, validation, live data, a computed result) is
  checked against the body. `claim_without_mechanism` is reported only when
  the body cannot keep the promise and no open call could; a promise that
  merges into an existing finding is shown on that finding instead.
- A failure inside the channel marks it `UNMEASURED` for that file; the file
  is still analyzed and the score is unchanged.

### VS Code extension

- Flagged lines get a severity tint, a left bar and a scroll-bar mark; the
  line under the cursor gets a frame and a status-bar message;
  `showInlineWarnings` now works.
- Hover with severity, rule, evidence, fix and links to copy the item for an
  AI agent or open the report; hollow candidates as Information-level
  diagnostics in a separate list; Export Report (HTML, PDF, Markdown, AI
  JSON Lines, all) and Open Report.

### Other

- `examples/demo_project`: the project the README screenshots and excerpts
  were made from.
- npm wrapper: the `bin` path has no `./` prefix (npm 11 publish warning).

## [3.13.0] - 2026-11-08

Fewer findings on code that declares its defaults, and a few more stubs caught.

- `return_constant_stub`: a function that only returns a class built from
  literals with a success mark (`Result(ok=True)`, a `HEALTHY` / `SUCCESS`
  member) is reported.
- `failure_as_success`: a catch-all that swallows the failure and falls
  through to a constant its comment calls invented (placeholder, dummy, fake)
  is reported.
- `ignored_parameter`: a parameter the docstring documents is reported when
  never read, with or without a default (in a sibling family only when a
  sibling reads it); `Annotated[...]`, `Depends()` / `Security()` and
  "tracking only" arguments are not. A module function that only builds values
  it discards and returns nothing ignores its inputs
  (`def prompt_fn(question): TEMPLATE = "...".strip()`).
- Placeholder findings respect declared defaults: methods of a class named as a
  null object or a base (`NullRenderer`, `NoopSink`, `BaseFeature`), a constant
  answer in a subclass of such a named base, an empty body under a registering
  decorator (`@click.group()`), and `raise NotImplementedError` in a class with
  a base the module does not define or with two or more such methods. A log
  line in front, a constructed answer (`SendResult(success=True)`) or a
  docstring calling the body a placeholder keeps the finding.
- An empty body (`pass`, `return`, `return None`) whose docstring summary
  sentence declares it a no-op ("IRC has no typing indicator - no-op.") is not
  a placeholder when its signature is fixed elsewhere: a method of a class with
  an outside or module base, a subclass of a named base, or a callback
  registered by value. Not when the sentence denies or demands (not, never,
  must, should), the docstring says placeholder / todo or limits it in time
  (for now, currently, future), the declaration is only in a later sentence,
  or the function has no such anchor.
- `not_implemented`: print or log lines before `raise NotImplementedError` do not
  make it an implementation. An empty `__init__` is not `pass_placeholder`.
- Analysis cache `analysis-cache-v37`.
- npm: the wrapper is published as `ai-slop-detector` with the PyPI version;
  with no Python backend installed it runs that PyPI release through `uvx` or
  `pipx`, so `npx ai-slop-detector` needs no Python install when uv is present.
  From this release the npm package is published by the release workflow with
  provenance.
- Package metadata: the PyPI project links point at the public repository.
- npm wrapper: an installed backend of another version is named on stderr
  (`using backend 3.12.0 (path:ai-slop-detector); this wrapper is 3.13.0`).
- CI: the example quality-gate workflow analyzes the checked-out source, not
  the latest PyPI release; its PR comment reads the report from the file
  instead of placing it in the script source (a file name or finding message
  could break or inject into the script), and a failed analysis fails the job
  instead of being posted as a report. The analysis and the comment run in
  separate jobs: the job that runs the PR's code has a read-only token, the
  commenting job runs no PR code, and fork PRs (whose token cannot comment)
  get no comment rather than a failed job. The release workflow publishes only a
  tagged commit on `main` whose `pyproject.toml` and `__version__` match the
  tag.
- VS Code extension: version-aligned with the core at 3.13.0 (it had stayed at
  3.8.9 through the 3.9.x-3.12.x releases); the output channel reads the
  version from the extension manifest instead of a fixed string.

## [3.12.0] - 2026-10-26

Detection of code that looks finished but is not.

- `return_constant_stub` sees through logging: a body that only logs, prints
  or passes before `return <constant>` is still a stub. Callbacks the module
  hands over by value, functions whose job is to log, and log arguments that
  call non-builtin code are left alone.
- `return_input_stub` (new, Medium): logs, then returns an argument unchanged.
- `failure_as_success` (new, High): a catch-all handler returns the same
  result as the `try` body's only return, so a failure cannot be told apart.
  `except Exception: return True` after a different success result is not
  reported (often a deliberate fail-open or fail-closed choice).
- `ignored_parameter` (new, Medium): a parameter the function never reads,
  either an option (a parameter with a default) or any input of a top-level
  function answering with a literal. A log line, `del name` and a nested
  function reading it are uses. Signatures fixed elsewhere (overrides,
  callbacks, decorated functions, sibling methods with the same parameters,
  outside bases), stub bodies, parameters the docstring says are kept, and
  command handlers returning exit codes are left alone.
- Analysis cache `analysis-cache-v34` (old entries are recomputed).

For scripts and agents: the four rules add findings (new pattern ids
`return_input_stub`, `failure_as_success`, `ignored_parameter`); scores of
files with such code go up by the existing penalty of the finding's severity.
The scoring formula, band boundaries and JSON keys are unchanged.

#### How a rule change is verified (development tools)

- `scripts/dev/parallel_tests.py`: runs the suite in shards balanced on the
  per-file seconds of the previous run (`.pytest_durations.json`), each
  worker with its own `--basetemp`: 77-87 s instead of 270 s for 1,678 tests
  on 8 logical cores (three consecutive runs).
- Every rule in this release was narrowed on findings read in the source:
  the stub extension added 6 findings, 5 of them callbacks, and 1 after the
  callback exemption; `failure_as_success` 158 -> 1; `ignored_parameter`
  1,006 -> 132.
  Mutation: 21 of 21 rule breakages caught. Workflow:
  [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#how-a-detection-rule-is-verified).

## [3.11.0] - 2026-10-23

One scan engine for every surface, and safer defaults for the two that other
programs call. The CLI, the MCP tools and the REST routes now run the same
`ScanService`; findings, scores and the analysis cache format do not change.

For scripts and agents:

- **Behavior changes (check before upgrading):**
  - MCP `slop_analyze_file` / `slop_analyze_project` no longer write the
    analysis cache or history.
  - REST routes no longer write the analysis cache. `save_history` now
    defaults to `false`; `/analyze/*` record history only when a request
    sets `"save_history": true`.
  - `slop-api` (`run_server`) binds `127.0.0.1` instead of `0.0.0.0`. Pass
    `host="0.0.0.0"` to listen on the network; the API still has no
    authentication.
- Additive keys: the agent project response (`/agent/project`,
  `slop_analyze_project`) carries `summary.measurement_state`,
  `summary.score_valid` and `summary.reason`. `overall_status` keeps its
  meaning, so a scan whose files all failed is still `clean`: read
  `score_valid`.
- New Python API: `slop_detector.service.scan` (`ScanRequest`,
  `ScanService`, `WritePolicy`, `ScanOutcome`, `CancelToken`,
  `ScanFailedError`, `ScanCancelledError`) and
  `slop_detector.service.export.ExportService`.
- The CLI's output, exit codes and messages are unchanged, except that a
  target that does not exist is reported as `<path> does not exist`
  (exit code 1 as before).
- Analysis cache unchanged (`analysis-cache-v32`).

#### One engine behind CLI, MCP and REST

- `ScanService` resolves the config, applies the run's options, analyzes,
  evaluates the gate and the `--fail-threshold` decision, and reports
  progress events (`started`, `discovered`, `file_done`, `aggregating`, then
  `completed`, `failed` or `cancelled`). It adds no analysis of its own.
- Its default is read-only (`WritePolicy.READ_ONLY`: no cache, no history);
  history is an explicit opt-in. One scan runs per process; a second
  concurrent one is refused. A cancel takes effect at a file boundary.
- Failures are typed (`ScanFailedError.kind`: `target_not_found`, `config`,
  `invalid_request`, `busy`, `observer`, `unsupported_language`,
  `internal`).
- `ExportService` renders `json`, `md`, `html` and `text` with the CLI's
  renderers; `export()` writes the same bytes as the CLI's `-o`.
- An invalid configuration given to the REST server now answers `500` with
  the configuration error as `detail`, instead of a bare
  `Internal Server Error`. The MCP tools report the same message as before.

#### Verification

- CLI: stdout, stderr and exit code identical to the output recorded before
  the migration, over 70 target and option combinations. MCP and REST: 55 answers compared; the successful
  ones are identical apart from the three added summary keys.
- Each behavior change was checked against deliberately broken versions of
  the code (mutation testing): 25 of 25 were caught.
- CI runs the REST tests on Python 3.12 and fails if they are skipped.

#### Known limitations

- `slop_detector.auth` (experimental, not used by the analyzer) imports
  `jwt`, and PyJWT is not a declared dependency: importing it without
  PyJWT fails.
- The REST API has no authentication and allows any origin (CORS
  `allow_origins=["*"]`). Binding `127.0.0.1` limits it to this machine; it
  does not protect it from web pages in a local browser.

## [3.10.1] - 2026-10-14

Fixes found by hunting for wrong results before the desktop release: what a
function's length and nesting count, files that were scored or crashed for
reasons unrelated to their code, and runs that read as clean or passed while
measuring nothing. Score changes were replayed on the 18-repository corpus.

For scripts and agents:

- Findings that change: `god_function`, `nested_complexity` and
  `deep_nesting` (see below). On the corpus they went down by 608, 471 and
  472; nothing was added.
- Additive keys: `scan_coverage.measurement_state` (`COMPLETE` / `PARTIAL` /
  `NO_MEASUREMENT`), `score_valid`, `reason`. `overall_status` and the scores
  keep their types and meaning.
- A config that cannot be applied as written now stops the run before any
  analysis (`ConfigError`, a `ValueError`). Configs that loaded before may be
  refused if a value has the wrong type (`"10"` for a number, `true` for a
  number) or a named config file does not exist.
- `--fail-threshold` fails a scan in which every file failed to analyze.
- `SlopDetector.analyze_file` raises `UnsupportedLanguageError` for a JS/TS
  or Go file; the MCP file tool returns `unsupported_language`; the REST file
  endpoints answer 400.
- `analyze_project(..., observer=None)` reports progress events
  (`slop_detector.service.events`).
- Analysis cache `analysis-cache-v32` (old entries are recomputed).

#### Length and nesting count logic, not layout

- `god_function` counts logical lines: a statement spread over many physical
  lines (a dict literal, an SQL string, call arguments) counts once;
  docstrings are still excluded. The limit stays 50 (pylint's
  too-many-statements default).
- Nesting depth rises for `if`, `for`, `while`, `async for` and `except`
  only; a `try` body or a `with` block is not a level (SonarSource Cognitive
  Complexity nesting rules). `deep_nesting` and `nested_complexity` share it.

#### Files no longer scored or crashed for the wrong reason

- A UTF-8 byte order mark made a valid Python file a parse error (score 100).
  Source, `__init__.py`, `setup.py`, `setup.cfg` and requirements files are
  read as `utf-8-sig`.
- `slop-detector app.js` (or `.ts`, `.go`) parsed the file as Python and
  scored a parse error, so a CI gate on a clean JS file failed. A single
  JS/TS/Go file is analyzed in its own language.
- A project scan of a git repository inside a folder with a non-ASCII name
  (e.g. Korean) crashed while reading git's output. git and helper output is
  decoded as UTF-8 and git paths are not quoted (`core.quotepath=off`), so
  staged files, changed files and churn keep non-ASCII file names.
- `--project -o report.html` crashed for every project. The HTML report now
  renders projects, escapes its text and declares UTF-8.

#### Nothing measured is not a pass

- Human reports (rich, text, Markdown) say how many files could not be
  analyzed and how many had checks that could not run; they showed only
  "analyzed=0 ... CLEAN".
- When no file was analyzed, human reports show `NOT EVALUATED` and `N/A`
  instead of `CLEAN` and `0.0`. A CI gate with nothing to measure (no
  eligible or only excluded files) warns and does not block; a scan whose
  every file failed still fails a hard gate.
- `--fail-threshold` treated a scan in which every file failed as a 0.0
  score and passed it; it now fails ("no file could be analyzed").

#### Configuration is checked before the run

- Every key the detector reads is validated with its type and range; values
  are not coerced (`"10"` is not 10). Allowed values of
  `advanced.topology_mode_above_ceiling` are checked.
- A missing or unreadable `--config` or `SLOP_CONFIG` file, invalid YAML, or
  a top level that is not a mapping is an error instead of a silent run on
  defaults. Messages name the file, key path and expected type, not values.
- The check uses the standard library only, so it runs where pydantic is not
  installed (a project with a `.slopconfig.yaml` no longer depends on it). A
  null value leaves its key at the default (it used to replace the default
  with null).
- Unchanged: keys that never had an effect still only warn, unknown keys are
  accepted, `SLOP_CONFIG` still wins over `--config`, an empty file means
  defaults.

#### Pre-commit hook installer

- `GitIntegration.install_pre_commit_hook` wrote a hook that called options
  the CLI does not have, so every commit with a staged `.py` file failed. The
  hook now runs `python -m slop_detector.precommit --staged --ci-mode hard`
  with the interpreter that installed it, in the hooks directory git reports
  (worktrees, `core.hooksPath`), and it never overwrites a hook it did not
  write. `--staged` reads git's NUL-separated list, so spaces and non-ASCII
  names survive; a staged file with unstaged changes stops the commit (the
  scan reads the working tree).

#### Other

- `--inspector-read-only` is accepted as another name for `--read-only`
  (same option, same restrictions).
- The optional Rust discovery helper stops after 30 s (the slowest corpus
  repository took 0.243 s) and discovery falls back to the Python walk.

## [3.10.0] - 2026-10-11

Every score says what it looked at and what it came from, and a finding needs
evidence. Found by re-scanning three private research codebases with
3.9.3 and by the 18-repository precision study; every change below was
replayed on that corpus (or on the part of it the change can reach) and lists
what moved.

For scripts and agents:

- Additive keys: `scan_coverage.unsupported.by_extension`,
  `excluded.by_source` / `custom_rules` / `tests`, `unmeasured`,
  `analysis_modes` (JavaScript and Go, with `not_measured`),
  `aggregation_exclusions`; file flag `literal_data_module`;
  `unverified_imports` rows with reason `no_project_context`.
- `analyze_code_string(content, filename, project_root=None)`: without a
  project root the source has no location (see below).
- Findings that change: `phantom_import` (declared / local states),
  placeholder and clone families (declared intent, protocol methods),
  `bare_except` / `empty_except` (one finding per bare handler),
  `mutable_default_arg` (HIGH without mutation evidence), inflation (claim
  words only); JS `js_callback_hell` location and function names.
- `--init` output and generated configs change; history gains schema v6
  columns; `--self-calibrate` reads only v6 evidence.
- Analysis cache `analysis-cache-v30` (old entries are recomputed).

#### Scan coverage says what was not looked at

- `unsupported` also counts code files no analyzer reads (notebooks, `.lean`,
  `.mjs`/`.cjs`, `.vue`, ...) with `by_extension`. One private codebase: 4 -> 31 (26 `.lean`,
  1 `.ipynb`) while the scan said `complete: true`.
- `excluded.by_source` splits default rules from custom ignore rules and
  `excluded.custom_rules` names each custom rule's file count (a private codebase: 17
  files hidden by its own config, beside 16,820 default exclusions).
- `excluded.tests` counts the project's unevaluated test files (dependency
  tests inside environments are not counted).
- `unmeasured` lists files where a pattern could not measure (it raised); such
  a scan is not complete: a hard gate fails closed, a soft gate warns. An
  environment lookup that raises no longer answers "installed" (it made two
  import findings vanish under resource exhaustion), and a partial result is
  not cached.

#### `--init` writes evidence, never hides findings

- Every generated config uses the default weights; profiles no longer carry
  weight vectors (the general profile still had the reverted v3.7.0
  `ddc 0.6215`; the scientific/ml weights alone removed every CRITICAL file on
  two private codebases). `--init` prints the profile's threshold changes.
- Domain detection walks the tree once with environments pruned (one private
  codebase: 215.9 s -> 0.5 s), ignores test files, no longer counts numpy, scipy,
  matplotlib, seaborn or argparse, and a tied lead is `general`. On 8 repos
  a wrong non-general profile went from 6 to 1.
- Function overrides are listed as review hotspots and never written (they
  exempted today's worst functions by bare name, project-wide).
- `--apply-init-suggestions` keeps the existing text and comments, inserts
  only new ignore lines (CRLF kept), verifies the result parses to the merged
  config (else rewrites with a warning), and leaves an unchanged config
  untouched. Ignore suggestions name only directories that hold code and are
  not already excluded; `data` is no longer a noise name.
- `--include-tests` removes the built-in test patterns from any config (an
  `--init` config made it fail).

#### Import evidence

- Declarations are read from PEP 621 and Poetry `pyproject.toml`, `setup.py`
  (`install_requires`/`extras_require`, literals or module-level names, read
  with `ast`), `setup.cfg`, `Pipfile`, `requirements*.txt`/`.in` and conda
  `environment*.yml` (with its pip list), at each root and in the directories
  between a file and its root; every declaration file is part of the cache
  identity.
- A package directory next to a script (regular or namespace) is local
  evidence; inside a regular package it is not (imports there are absolute).
- An install or uninstall is seen inside a long-lived process (MCP, watch).
- DDC `fake_imports` uses the same exclusions as `usage_ratio`
  (annotation-only, `TYPE_CHECKING`, `noqa`, `__all__`).
- On 18 repositories only import findings and `fake_imports` changed:
  `phantom_import` -168 (OpenClaw 150, minGPT 13, cytools 4, a private codebase 1),
  reclassified as declared or local; minGPT 49.19 -> 22.04. OpenMythos
  10.60 -> 12.45: its Poetry dependencies are now read, so "not in pyproject"
  (LOW, false) became "declared but unavailable in the analyzer runtime"
  (MEDIUM, the existing policy). Imports with no evidence of any kind stay
  `phantom_import`.

#### Calibration v2 (advisory)

- History schema v6 (migrated in place, old rows never rewritten): detector
  version, measurement fingerprint (detector + engine + whole configuration),
  weights, canonical project root, relative path, base deficit and pattern
  penalty. CLI and API scans write it.
- `--self-calibrate` and the calibration injection YAML use only v6 rows of the scanned project root;
  runs pair only under the same measurement; an improvement needs a changed
  file and a metric-only drop from the canonical `SUSPICIOUS_AT` (30);
  `stable_flag_candidate` (renamed from `fp_candidate`) counts once per file;
  only ldr/inflation/ddc are learned, purity is held; the default current
  weights are the configuration defaults. Nothing writes weights.
- On a copy of a real history database (31,065 rows) v1 reported 364
  improvements, 289 (79%) with an unchanged file; v2 reports the rows as
  legacy, 0 evidence, and starts from new scans.

#### Placeholder, clone and inflation findings need evidence

- Placeholder patterns read the module's declared intent: methods of a
  declared interface (ABC / Protocol / `metaclass=ABCMeta`) and base methods a
  subclass in the module overrides are contracts; an override returning a
  constant or `None` is a hook implementation; a decorated accessor returning
  a constant is declared. An override that is `pass` or raises is still
  reported. 18 repositories: of 514 placeholder-family findings 336 had such
  evidence; -285 findings (return_constant_stub 191, interface_only_class 36,
  not_implemented 20, return_none_placeholder 19, pass_placeholder 11,
  ellipsis_placeholder 8). Hierarchies across modules are not read.
- `function_clone_cluster` leaves out dunder methods and names the module
  defines more than once (one operation per class or per decorator closure)
  before sizing a group: 27 findings -> 12 removed, 4 resized. Polymorphism
  across files is not visible to a module rule and stays.
- Inflation counts claim words (quality and scale qualifiers such as robust,
  state-of-the-art, production-ready, scalable, and venue names), not the
  vocabulary of the domain: the ai_ml category and the nouns distributed,
  microservices, serverless, byzantine, optimization and equation are gone
  (sampled hits were descriptions such as "Henderson Hasselbalch equation").
  No pattern finding changed; weighted scores fall by up to 0.78; 7 files move
  down a band. The claim judge's "advanced" evidence rule now matches the
  counted word.
- `docstring_inflation` is reported, not part of the score; the README said
  it added points and is corrected.

#### Analysis modes say which checks they could not run

JS/TS without the `[js]` extra runs a regex fallback that finds no god
functions, dead code or complexity (hermes-agent: 0 god functions vs 2,703
with tree-sitter). `scan_coverage.analysis_modes` describes JavaScript and Go
(`mode`, `ast_available`, `not_measured`), and the text, rich and markdown
reports add one line per language with unmeasured checks. Scores and findings
are unchanged.

#### One finding per defect

- A bare `except: pass` was reported twice as CRITICAL (`bare_except` and
  `empty_except`). `empty_except` now leaves bare handlers to `bare_except`,
  which says when the handler only passes. OpenClaw -0.11 (3 files move band).
  `empty_except` declares the severity it reports (MEDIUM; LOW for an import
  guard) instead of CRITICAL, which it no longer emits.
- `mutable_default_arg` is CRITICAL when the function mutates the default
  (mutating method, item or attribute assignment, augmented assignment,
  deletion) or lets it escape (return, yield, alias); otherwise HIGH ("not
  mutated here"). sentence-transformers -0.33 (1 move), HealthChain -0.29.

#### Data modules leave the project line weight

A module that is only data scored 0 and counted as that many lines of
defect-free code in the weighted project score. A file is flagged
`literal_data_module` when its AST holds only a module docstring, leading
`from __future__` directives and assignments of static literals to plain
names (no other import, def, class, control flow, call, comprehension,
f-string, name, operator or unpacking) and it has no finding and no pattern
error. Flagged files stay analyzed and listed; only their line weight leaves
the weighted score. `scan_coverage.aggregation_exclusions` (present when there
is a candidate) gives candidates, lines and whether they were applied; when
every file is a candidate, or aggregation is unweighted, nothing is excluded
and the reason is given. 18 repositories: 38 files, all scored 0, none
ordinary code; jieba 0.09 -> 13.30, OpenClaw 31.80 -> 33.34, biopython 24.02
-> 24.43, a private codebase 4.79 -> 4.80; no band moved. Tables built item by item
(`table["k"] = {...}`, biopython's Restriction_Dictionary) are not covered.

#### `analyze_code_string` has no implicit context

The virtual filename resolved to the working directory, whose sibling
modules, project root and declarations were read as the source's own: the
same string scored 37.8 or 76.8 depending on where it ran (the ML dataset
pipeline labels code through this call). Without `project_root` the source
now has no location: an import the environment cannot resolve may be local
code, so it is listed in `unverified_imports` (`no_project_context`, no score
effect) instead of reported; standard-library and installed-package evidence
still applies. With `project_root` the source is analyzed as
`analyze_file(project_root / filename, root=project_root)` would analyze it.
`analyze_file` and `analyze_project` are unchanged.

#### Locations and names

- JS `js_callback_hell` was always at line 1. With tree-sitter it is at the
  start of the first function that reaches the file's maximum nesting; in
  regex mode at the first line where the counted nesting does (typia and
  hermes: 456 findings moved, counts and scores unchanged).
- A function expression or arrow function assigned to a variable takes the
  variable's name instead of `(anonymous)`.
- `--init --init-preview` caps complexity hotspots per function, not per
  file, and groups a function's files under its name: one function copied
  into three files no longer hides every other hotspot.

#### Speed

One project walk per scan (shared by coverage and Python/JS/Go discovery),
one AST walk per module shared by every module-wide check, and a cheaper claim
scan. Cold / warm on two private codebases: 33.09 s / 10.24 s -> 10.92 s / 3.24 s
and 11.05 s / 1.55 s -> 4.31 s / 0.78 s; output byte-identical except the bounded
excluded-file sample: which of the excluded files it lists (200 of 13,997 in one
codebase) and in what order. Symlinked directories are not followed.

#### Distribution says what was published

The release Docker job reports `PUBLISHED` or `BUILT_NOT_PUBLISHED` (it
reported success while nothing was pushed). The npm wrapper, never published,
is marked `private`.

#### Fixed

- Python 3.8: `empty_except` used `ast.unparse` (3.9+) and failed on every
  typed handler since 3.0.2, leaving those files unmeasured.

#### Not in 3.10 (measured, moved to 3.11)

`nested_complexity` severity, file-size normalization of the pattern penalty
(its cap equals the INFLATED boundary), tables built item by item, test-quality
patterns, clone and override evidence across files, TypeScript class-field
function names.

## [3.9.3] - 2026-10-09

A precision and contract correction. Scores mostly go down because
over-counted or non-applicable evidence is no longer penalized; a scan can now
report itself incomplete and fail a hard gate. For scripts: findings that
remain can report a smaller nesting depth; `scan_coverage` gains `failed`,
`complete` and `analysis_modes` (additive); `--json --js` stdout is a single
JSON document; a module without executable code carries the
`no_executable_code` flag and `ldr`/`ddc` in `skipped_metrics`.

### Fixed (precision: findings that were not there)

Found by a cross-domain precision study of the published 3.9.2 on 12
repositories outside this project (stdlib-style libraries, ML research code,
web/API, finance, numerical, CLI, a TypeScript library, agent repositories).

- An `elif` is no longer a level of nesting. In the AST it is an `if` inside the
  previous `if`'s `else`, and the depth counted it, so a flat dispatch chain of
  eleven branches was "nesting depth 11" (langdetect `NGram.normalize`, real
  depth 2). `deep_nesting` and `nested_complexity` now count an `elif` (a line
  that starts with `elif`) as part of its `if`; an `if` written under `else:` is
  still nested, and cyclomatic complexity still counts each `elif` as a
  decision. On the 11 Python repositories: 1,158 findings were only `elif`
  depth and are gone; 550 more remain with a smaller reported depth.
- An `@overload` / `@typing.overload` signature is no longer a placeholder: its
  `...` body is what the typing construct requires. 35 `ellipsis_placeholder`
  findings are gone. Other decorators, including another object's `.overload`,
  still do not exempt an `...` body.

### Fixed (scoring: a module without code is not scored as empty logic)

- A module with no executable code (0 bytes, whitespace, comments only, or a
  module docstring only; `ldr.total_lines == 0`) got a logic density of 0.0 and
  a deficit of 97.49 (`critical_deficit`) and failed the hard gate, although
  nothing in it was measured. It now carries the flag `no_executable_code`;
  LDR and DDC are skipped (`skipped_metrics`), patterns and inflation still
  run, and it is left out of the project's LDR and DDC averages. `pass`, `...`
  and `raise NotImplementedError` are code and keep their placeholder findings;
  an empty `__init__.py` keeps its packaging semantics; a syntax error stays a
  `parse_error`. HealthChain: 3 empty modules were 3 of its 7 hard-gate
  failures.

### Fixed (coverage: a file that fails to analyze is counted, not lost)

- Project analysis caught an exception per file, logged it, and dropped the
  file: it was in no coverage count and not in the score, and the gate passed
  over fewer files without saying so (seen once: 167 Python files missing from
  a scan made under memory pressure). Each such file is now listed in
  `scan_coverage.failed` (path, language, error type; totals by language and
  by error type) and `scan_coverage.complete` is false. The hard gate fails
  with "analysis incomplete"; soft and quarantine modes warn. A failed file is
  not scored: an analyzer or environment failure is not a defect of the code.
  The CLI's fallback scan, which skipped such files without a log line, records
  them the same way.

### Fixed (JS/TS output)

- `--js` analyzed JS/TS a second time after the project scan, without the
  project's exclusions, and printed a text block after the JSON, so
  `--json --js` stdout was not JSON (also with no JS file) and the two passes
  disagreed (typia: 2,216 vs 1,500 files). The project scan is now the only JS
  pass: text mode renders its results, JSON mode prints nothing after the JSON.
- `scan_coverage.analysis_modes.javascript` says how JS/TS was analyzed:
  `tree_sitter_ast`, `regex_fallback` or `mixed`, and whether tree-sitter is
  available. Regex fallback detects fewer patterns (no god functions), so the
  same project scores differently with and without the `[js]` extra
  (hermes-agent: 33.35 vs 39.72); compare scores only in the same mode.

### Verification of the fixes above

- Study corpus (11 Python repositories, 3.9.2 vs this change, same
  environment): 1,193 findings are gone and every one is an `elif`-only
  nesting finding (1,158) or an `@overload` signature (35); 550 findings
  remain with a smaller reported depth; no other finding changes; every file
  score equals the score recomputed from the 3.9.2 result with only those
  changes. biopython's project score goes from 32.02 (suspicious) to 25.11
  (clean); HealthChain's hard gate fails 3 files instead of 7.
- The 9-codebase replay: all 18 exit codes unchanged; 240 `elif`-only and 2
  `@overload` findings gone, 172 with a smaller depth, 2 modules without code
  flagged; no other finding changes; every file score equals the
  recomputation; JS and Go results unchanged; hard-gate failures go from 10 to
  9 (AI-Scientist), 18 to 16 (LMCache), 25 to 16 (graphify), 44 to 40
  (unsloth), 4 to 4 (unstructured).
- A private research codebase (a frozen copy, prediction recorded before
  the change): the one predicted file moves from 24.88 to 10.00 and the
  project from 2.5316 to 1.9657; the other 65 file results are identical;
  `--json --js` stdout equals `--json`.
- Cache `analysis-cache-v25`: the first run after upgrading re-analyzes every
  file.

## [3.9.2] - 2026-10-09

A consistency and correctness release after v3.9.1. Scores move in both
directions; each section below says what moved and how it was measured
(the same 9 codebases throughout, plus three dogfood projects for the later
sections). Output is byte-identical across a warm cache, another hash seed,
no Rust helper, and another working directory. Cache `analysis-cache-v24`:
the first run after upgrading re-analyzes every file. For scripts:
`SlopStatus.DEPENDENCY_NOISE` is no longer emitted (see `flags`),
`CrossFileReport.risk_score` is gone, `--apply-calibration` writes nothing and
exits 2, `SelfCalibrator.apply_to_config` and `CALIBRATION_MILESTONE` are
removed, configuration keys that nothing read are removed (a config that sets
one loads and warns), and `--init <path>` writes into `<path>`. The VS Code
extension changes (advisory self-calibration) ship with its next release.

### Changed (scoring and classification consistency)

One analysis result now means the same thing on every surface. A status is
always the band of the score; each consumer renders the canonical result
instead of re-judging metrics.

- One band set for every score on the 0-100 deficit scale, in one place
  (`slop_detector.diagnostic_bands`): CLEAN <30, SUSPICIOUS 30-<50,
  INFLATED_SIGNAL 50-<70, CRITICAL_DEFICIT >=70. Projects used >=50 as
  CRITICAL and had no INFLATED_SIGNAL; JS used <20 clean and >=50 critical; Go
  had no INFLATED_SIGNAL. The bands are product semantics, not configuration;
  a stricter CI policy is set with the gate thresholds, whose defaults now come
  from the same bands.
- `dependency_noise` is a flag, not a status. A file whose imports are almost
  all unused keeps its band (a 96-point score is `critical_deficit`, not
  `dependency_noise`) and gets `"dependency_noise"` in the new `flags` list.
  `SlopStatus.DEPENDENCY_NOISE` is no longer emitted (the enum member stays for
  one release). The override "5 or more critical findings on a clean file ->
  suspicious" was removed: 5 critical findings already add 50 points, so it
  could not fire.
- No file role skips inflation. A `@dataclass` anywhere in a file made it a
  `model` file and removed inflation from its score (a jargon-heavy file went
  from 93.7 to 0.0 by adding one dataclass). The role is kept as a
  description.
- Each file result reports `file_role` and `skipped_metrics` (the metrics its
  role, or `--patterns-only`, leaves out of the score). The CI gate applies its
  inflation and import-usage thresholds only to metrics that apply to the
  file: an `__init__.py` with re-exported imports was `clean` but failed
  `--ci-mode hard` on import usage.
- A Python file that fails to parse keeps a weight in the project score (its
  non-blank, non-comment line count) instead of 0, gets the `parse_error`
  flag, and is left out of the metric averages; its placeholder inflation of
  999 had been averaged into `avg_inflation`. New `parse_error_files` on the
  project result.
- The CLI's fallback project scan uses the same aggregation as
  `analyze_project` (it had its own copy with the old project bands).
- `--cross-file` no longer prints a "Risk Score", and `CrossFileReport` has no
  `risk_score`. It added cycle, duplicate, and hotspot counts with weights
  that had no derivation, beside structure evidence that is explicitly not
  scored. Cycles, duplicates, and hotspots are still reported.
- Measured with project scans of 9 Python codebases plus 4 more with JS and Go
  (2,259 Python, 1,059 JS/TS, 110 Go files), old vs new code:
  - Python: 63 files score higher (all from the dataclass rule, none moved
    band); 2 files go from `dependency_noise` to `critical_deficit` (their
    scores were above 70); 1 `__init__`/re-export file no longer fails the
    hard CI gate.
  - Projects: graphify (weighted 61.59) goes from `critical_deficit` to
    `inflated_signal`; unsloth's `avg_inflation` goes from 12.5 to 0.012 once
    its 2 unparseable files are left out, and its weighted score from 33.36 to
    34.38 now that they count.
  - JS: 21 files go from `suspicious` to `clean` (scores 20-30: 10 are 4- to
    5-line barrel `index.ts` files, 9 have only style findings such as `any`
    or `==`); 6 go from `critical_deficit` to `inflated_signal` (50-70).
  - Go: 7 files go from `suspicious` to `inflated_signal` (50-70).
- The analysis cache version moves to `analysis-cache-v17`.

### Fixed (correctness)

- Logic density (LDR) treats docstrings exactly like comments: a module,
  class, or function docstring counts neither in the lines nor in the logic.
  Before, docstring lines counted as logic, so a stub file scored 100 and the
  same file with a 30-line module docstring scored 14.7 `clean`. A
  docstring-only `__init__.py` is a packaging file, like an empty one.
- A function made of calls is not empty. The empty-function check dropped
  every expression statement, so `def configure(c): c.add(1); c.add(2)` counted
  as an empty stub. Now only a leading docstring, `pass`, `...`, and
  `return None` make a function empty. (Whether a bare string statement in the
  middle of a function counts as logic is not settled yet.)
- Measured on 9 codebases (1,888 files), each step separately:
  - docstrings as comments: 439 files changed score (345 up, 94 down), 8
    changed band (6 more severe, 2 cleaner);
  - call statements are not empty: 269 files score lower, 12 changed band, all
    cleaner (for example a `pytest_configure` that only registers markers:
    56.5 -> 0.0);
  - together: 479 files (181 up, 298 down), 15 band moves (12 cleaner, 3 more
    severe: two all-`pass` no-op classes whose docstrings had raised their
    density, and one `conftest.py` that holds only a docstring and now scores
    like a comment-only file; it needs manual review, it is not a confirmed
    defect).
- A pattern that raises no longer disappears: the file result lists it in the
  new `pattern_errors` (`pattern_id`, `error_type`, `state: "unmeasured"`). It
  is not a finding and does not change the score.
- Changed-code attribution (`review` / audit) compares one representation, the
  project-relative path. A changed `models.py` also marked every other
  `models.py` as introduced (file-name match), and changed paths were taken
  relative to the repository root, so a project in a subdirectory matched only
  by file name. Changed files now come from `git diff --relative`, and
  attribution paths are POSIX-style on every platform. On this repository with
  6 changed files, including one `models.py`: 8 files were reported as
  introduced before (two other `models.py`), 6 now.
- If `known_deps.yaml` is missing, cannot be parsed, or is not shaped as
  `categories: {name: [libraries]}`, the hallucinated-dependency check reports
  `status: "UNMEASURED"` and `evidence_state: "unmeasured"` (new field;
  `measured` otherwise) instead of `PASS`, and logs a warning. The rest of the
  analysis runs as before.
- The analysis cache version moves to `analysis-cache-v18`.

### Fixed (found by running the detector on its own repository)

- A dict key and argparse `help=` / `description=` / `epilog=` / `usage=`
  text are metadata, not claims. `--ci-claims-strict` failed this repository's
  own source because the claim-evidence vocabulary table
  (`"production-ready": [...]`) and the help text of `--ci-claims-strict` were
  read as production claims. Comments, docstrings, log messages, assigned
  strings, and dict values are still claims. On 9 codebases: 20 jargon hits
  removed (16 in this repository; 4 elsewhere, all argparse help/description
  text or a dict key), 0 added, 5 files score lower, no status change.
- `sweep dead-code` reported 11 implemented files of this repository as
  "placeholder-only" (for example `path_facts.py`): any `TODO`, `FIXME`, or
  `NotImplementedError` text in the file, or any single block of only
  `pass`/expression statements (one `except: pass`, one Protocol `...`), made
  the whole file placeholder-only, and call statements counted as empty. A
  file is now placeholder-only only when nothing at module level runs and
  every function is an empty stub (the logic-density rule, or a lone `raise
  NotImplementedError`); interface methods (Protocol, ABC, `@abstractmethod`,
  `@overload`) are neither. Files with dead-code pattern findings are still
  reported; the intentional placeholders in `tests/corpus` still are.
- The status enum moved to `slop_detector.diagnostic_bands`, next to the bands
  that define it; `from slop_detector.models import SlopStatus` still works.
  This removes an import cycle (`diagnostic_bands -> models ->
  renderer_glossary -> diagnostic_bands`) added with the band module, which
  also made `sweep boundary-violations` fail on this repository.
- The Markdown executive summary shows the score its status comes from: a
  project's weighted deficit (the average is still in Project Metrics). It
  showed the average next to a status derived from the weighted score.
- Self-scan after these fixes: `--ci-claims-strict` fails no file, no import
  cycle, `sweep dead-code` reports nothing, and every slop-corpus file is
  still non-clean at the same score.
- The analysis cache version moves to `analysis-cache-v19`.

### Added (connection evidence, candidate-only)

- `--cross-file` adds `structure_evidence.connections`: for every top-level
  function and class in a non-test file, the evidence that connects it (call,
  reference, registry entry, registering decorator, `__all__`, package
  re-export, pyproject script or entry point, each kept by kind) and one state:
  `connected`, `externally_exposed`, `dynamic_unknown`, `unmeasured`, or
  `disconnected_candidate`. The text output shows the counts and a few
  candidates. See docs/IMPORT_GRAPH.md.
- Candidate-only: no finding, no score or status change (`score_effect:
  "none"`), methods not evaluated. The default scan, `sweep`, and MCP do not
  run it. `dynamic_unknown` and `unmeasured` are local to a symbol: an
  unresolved import that cannot name it changes nothing.
- On 9 codebases (1,000 scanned files, 6,733 symbols): 6,082 connected, 144
  exposed, 136 dynamic, 130 unmeasured, 241 disconnected candidates. A first
  pass had 390 candidates; the review found imports that resolve only from a
  script directory, an app root, or a plugin's `src`, package scans through
  `__path__`, module paths built from strings, modules stored and called
  through attributes, and `eval`, and each became `unmeasured` or
  `dynamic_unknown` instead. Of the 241: 134 are named in no other Python file
  of their repository, 68 only in test files, 39 in other non-test files. A
  hand review of those 39 found 3 real uses the evidence misses (a function
  called from a generated hook script, two connector classes an external
  framework loads by name), 5 public library functions nothing in the
  repository calls, and 31 with no use of that definition (a same-named
  definition elsewhere, a comment, or an import that is never used). On this
  repository the 28 candidates include 7 pattern classes that are defined but
  never registered.
- Closing the measured gaps: test files the scan skips (the default
  configuration excludes `tests/`) are read as evidence only, so
  `test_referenced` is filled in without creating candidates or changing a
  state; an unresolved import in a test changes nothing. An import written
  inside a string run as code elsewhere (`code_in_string`) and a configuration
  value that is exactly a symbol's name or dotted path (`external_config_reference`;
  YAML, TOML, CFG, INI, CONF, including CI directories such as `.buildkite`)
  make it `dynamic_unknown`. JSON is not read as configuration: in the
  measured codebases it was data. The three real uses found by hand (the hook
  template function, the two connector classes named in a CI configuration)
  are now `dynamic_unknown`.
- `promotion_hold`: a disconnected public name of a project that declares a
  package build is held as `public_api_of_distributable_package` (code outside
  the repository may use it). The state stays `disconnected_candidate`.
- Remeasured on the same 9 codebases (6,744 symbols): 237 disconnected
  candidates (from 241: the three real uses, and one public function of
  unstructured named in a YAML report a previous detector run had written into
  that repository). Of the 237, 68 are used by tests, 157 are held as public
  API (67 are both), and 79 have neither. 709 test files and 302 configuration
  files were read; the collector adds about 5 to 7 s to a 50 to 60 s scan.
- The analysis cache is unchanged: connection evidence is not part of a
  cached file result.

### Removed (pattern registry reconciliation)

Seven pattern classes had been in the source since v2.5.0 without ever being
registered: no scan ran them, `--list-patterns` never showed them, and no
release offered them. Each was measured on the same 9 codebases by
registering it in memory only, then removed. Findings, scores, and statuses
do not change.

- `js_length` (`.length`): 28 hits, all legitimate fields such as
  `metadata.length` (0 of 28 were slop). Registered, it would have moved 2
  files to a worse status, and its autofix would have rewritten
  `metadata.length` to `len(metadata)`. Removed with that fixer.
- `java_tostring`, `csharp_tolower`, `php_array_push`: 0 hits. Zero hits is
  no evidence of value, and Java/.NET interop code calls `.toString()` and
  `.ToLower()` legitimately. Removed with the `csharp_to_lower` fixer, whose
  id never matched the pattern.
- `ruby_nil`: could never fire. It looked for an attribute named `nil?`,
  which Python cannot parse.
- `exec_eval_usage` (81 hits) and `assert_in_production` (1,065 hits): they
  find real `exec`/`eval` and `assert`, but those are generic security and
  lint rules, not AI-slop signals. Registered, they would have moved 12 and
  21 files to another status, and one project (LMCache) from clean to
  suspicious. The test corpus no longer says they "should trigger".
- A test now fails when a concrete pattern class is not a default detector,
  so a pattern cannot sit unregistered again.
- The autofix `csharp_to_upper` fixer is removed: no pattern has ever had that
  id, and fixers are looked up by a finding's pattern id. A test now fails
  when a fixer or an "unfixable" entry names no default detector. The autofix
  docstring no longer lists fixers that do not exist (`js_length`,
  `js_to_lower`, `js_to_upper`, `return_none_placeholder`).

### Changed (cross-language precision)

- `js_push`, `java_equals`, `ruby_each`, and `csharp_length` fire only when
  the receiver is proven to be a Python built-in: a built-in literal, or a
  name bound exactly once in the same scope, by a top-level statement before
  the use, to a built-in literal or an unshadowed built-in constructor
  (`items = []; items.push(x)`). They used to fire on any method or attribute
  of that name, so `self.pool.push(x)`, `df.equals(other)`, or a .NET
  `.Length` were reported. A parameter, an attribute, a factory result, or a
  name bound in a branch or rebound is not proven and is not a finding.
- On the 9 codebases the registered cross-language patterns had 2 hits, both
  `js_push` and both false positives (a class's own `push` method, another
  object's `push`); both are gone. One file moves from inflated_signal to
  suspicious (51.41 to 49.41), and the LMCache project score goes from 27.75
  to 27.69 (still clean); every other file is unchanged. `go_println` and
  `php_strlen` are unchanged. Pattern ids, `--list-patterns`, `--disable`,
  and the config disabled list are unchanged.
- The `js_push` and `csharp_length` fixers rewrite only the reported
  occurrence (at the finding's column), not every `.push(` or `.Length` on
  the line.

### Fixed (CI gate output)

- `--ci-mode` (soft, hard, quarantine) and `--ci-claims-strict` without
  `--ci-report` print the normal scan report again (text, `--json`, or
  `--output`) and run the rest of the scan (`--emit-calibration-yaml`,
  `--fail-threshold`, optional features, history, impact, telemetry) before
  returning the gate's exit code. Since 0d67997 (first released in v3.7.0),
  any CI option returned right after the gate, so `--ci-mode hard` printed
  nothing and the `slop-detector-warn` pre-commit hook, described as
  reporting findings, was silent.
- `--ci-report` writes the gate report to `--output` when given, with nothing
  duplicated on stdout; without `--output` it prints to stdout as before.
  `--json` still selects the JSON gate result.
- Gate thresholds, verdicts, and exit codes are unchanged. On the 9
  codebases, 7 invocations each (`--json`; `--ci-mode` hard, soft, and
  quarantine with `--json`; `--ci-mode hard` as text; `--ci-report --json`
  with and without `--ci-mode hard`), all 63 exit codes and all 18
  `--ci-report` outputs are identical before and after, and `--ci-mode ...
  --json` now prints the same analysis JSON as `--json`.
- The `--output` help names the formats it writes, and the pre-commit hook
  descriptions no longer restate gate thresholds (the hard hook's listed only
  two of the four).

### Fixed (determinism and runtime context)

The same target in the same environment now gives byte-identical output
whatever the analyzer's working directory, whether the Rust discovery helper
is present, the hash seed, and whether results come from the analysis cache.

- `phantom_import` and `phantom_member` no longer take evidence from the
  analyzer's working directory (`""` or the cwd on `sys.path`, as `python -m`
  and the pre-commit hooks put it) or from the analyzed project's own roots.
  A `models/` directory where the analyzer ran used to resolve an unrelated
  target's `import models.tensoRF`. The lookup is in
  `slop_detector.environment_resolution`; nothing is imported.
- The analysis cache key includes an environment fingerprint (interpreter,
  search path without the cwd, top-level names in each search-path
  directory), so a result computed under another environment is not reused.
  Cache `analysis-cache-v20`: the first run after upgrading re-analyzes every
  file. Not covered: editing an installed package's source in place.
- Project files are analyzed in one canonical order (root-relative POSIX
  path), with or without the Rust helper. Approximate structural coherence
  samples by position and next steps name the first of tied files, so both
  used to depend on whether the helper was built.
- `hallucination_deps` evidence is ordered by (line, library, category)
  before the first 10 are kept; a library's categories are a set, so the hash
  seed used to decide the order and, past 10 entries, which ones were listed.
- A cache hit serializes exactly like a fresh analysis: the cache stored
  results with sorted keys, so `dcf` and `deficit_breakdown` printed in a
  different key order on the second run.
- On the 9 codebases (`--json` and `--ci-mode hard --ci-report --json` each)
  every context gives the same output as the reference run: warm cache,
  another hash seed, no Rust helper, another working directory (18/18 each).
  Against the previous `main`, run from this repository: one AI-Scientist
  file gains a `phantom_import` for `models.tensoRF` (deficit 57.07 to 69.09,
  project 15.90 to 15.94; it had resolved through this repository's own
  `models/`), and two unsloth files list the same `hallucination_deps` in the
  new order. Every other result and all 18 exit codes are unchanged.

### Fixed (project context and caches)

- A file's `phantom_import` / `phantom_member` result follows the project's
  current dependency declarations and module topology, from the analysis
  cache or not. Declaring a dependency used to leave a cached
  `phantom_import` (CRITICAL) where a fresh run reports
  `runtime_unavailable_dependency` (MEDIUM); adding a sibling module, an
  `__init__.py`, or a directory, or removing a module, was likewise not seen.
- Two caches were involved. The analysis cache key now includes a project
  context fingerprint (`slop_detector.project_context`): the contents of
  `pyproject.toml`, `requirements.txt` and `requirements/*.txt`, and every
  project-relative directory and `.py` path. The process-local resolver
  caches (project packages, module index, sibling modules, declared
  dependencies) are keyed by root and the same fingerprint, so a
  long-running process (`watch --follow`, the MCP server) sees the change
  too. Cache `analysis-cache-v21`.
- Editing a module's content is not a context change: other files stay
  cached. Adding, removing or renaming a `.py` file or a directory, or
  editing a dependency file, re-analyzes that project's files.
- The fingerprint is built once per project per scan (0.16-0.52 s on the
  codebases measured, one walk of the project tree). Warm-cache scans keep
  their benefit: median of 5 warm runs, before and after, 1.93 / 2.24 s
  (this repository), 7.95 / 7.43 s (LMCache), 5.98 / 6.79 s (unsloth,
  run-to-run spread 5.3-9.7 s).

### Fixed (project root for import evidence)

- In a project scan, a directory with its own marker inside the scanned
  project no longer splits it. `phantom_import` and `phantom_member` used the
  nearest marker only, while the scan root was known to the path facts alone:
  a service directory with its own `requirements.txt` (`backend/`) that
  imports from the repository root (`src.rex...`, `backend.app...`) reported
  modules that exist in the repository as phantom imports (CRITICAL).
- Import evidence now comes from the nearest root and, during a scan whose
  root is itself a project root containing it, from the scan root: a module
  found under either is project code, and dependency declarations of both
  count. The scan root contributes its E1-E3 package names and exact module
  paths only; a package importable only under a conditional (E4) root is no
  evidence for a file elsewhere. Nothing above the scan root is searched; a
  single-file analysis, a scan below the project root, and a scan of a folder
  that is not a project keep the nearest marker. The project-context
  snapshots and the analysis cache key cover the same roots.
- A private codebase: 13 phantom imports and 3 undeclared optional dependencies
  that all name repository modules are gone; two files change band
  (92.38 critical_deficit to 68.23 inflated_signal, 63.93 inflated_signal to
  29.00 clean). On the 9 codebases, all 18 exit codes are unchanged; imports
  of the scanned project's own package are no longer reported as unavailable
  or phantom (LMCache, OpenMythos, unstructured, unsloth), and unsloth's
  declared `triton` moves from `phantom_import` to
  `runtime_unavailable_dependency` in 7 files (5 change band). A real phantom
  (`utils.paths`, which exists nowhere in unsloth) is still reported.

### Fixed (god_function line count)

- `god_function` reports "N logic lines (limit 50)", but N included docstring
  lines, while LDR treats docstrings like comments. It now counts the same
  way: blank lines, comments and docstrings (the function's own and those of
  nested functions and classes) are not logic lines. Both use one helper,
  `slop_detector.metrics.ldr.docstring_line_numbers`. The complexity limit is
  unchanged. Cache `analysis-cache-v22`.
- Two private codebases: 19 and 17 `god_function` findings existed only
  because of docstrings and are gone. No file changes band. On the 8
  external codebases of the 9-codebase replay, 45 findings are gone, 498 report
  a smaller line count, no file changes band, and all 18 exit codes are
  unchanged.

### Fixed (score correctness: nested nesting charged once)

- A function over both nesting and complexity limits was charged for its
  nesting twice: `nested_complexity` (CRITICAL, +10) is deep nesting plus a
  complexity condition, and `deep_nesting` (HIGH, +5) is created at the same
  function location for the same nesting. A `deep_nesting` finding at the
  location of a `nested_complexity` finding now adds no penalty. Both
  findings are still reported, severities are unchanged, and
  `nested_complexity` still counts as CRITICAL for purity. `god_function`
  (length, or its own complexity limit) keeps its penalty. This is a score
  fix, not a finding change. The CI gate's file evaluation now uses the same
  penalty function instead of its own copy. Cache `analysis-cache-v23`.
- Measured: in three private codebases, every `nested_complexity`
  finding (26 of 26) shared its function with a `deep_nesting` finding. On
  the 8 external codebases of the 9-codebase replay, findings are identical,
  289 pairs are charged once, every score change equals the removed +5 per
  pair (873 files checked, 0 mismatches), and 15 files move one band down
  (LMCache 4, graphify 5, unsloth 6); LMCache's project score moves from
  30.02 (suspicious) to 29.40 (clean). All 18 exit codes are unchanged;
  unsloth's hard gate fails 44 files instead of 45. A private codebase: 1 file
  changes band (32.80 suspicious to 27.80 clean).

### Fixed (exact duplicates: one body identity, one size floor)

- `exact_duplicate_pair` (same file) and the cross-file duplicate list both
  say "exact duplicate" but compared different things. The same-file pattern
  dumped the whole definition (docstring, annotations, decorators included)
  and skipped only definitions under 12 AST nodes, so a docstring or annotated
  parameters made `pass` or `raise NotImplementedError` "big enough"
  (59 of 107 groups in the dogfood were single statements; 9 were CRITICAL,
  among them `pass` x5). The cross-file hash included the function name and
  docstring and had no floor at all, so renamed copies were missed and
  trivial bodies were paired.
- Both now use `slop_detector.clone_identity`. Identity is the function body
  without its leading docstring, with parameters and local names normalized;
  the name, decorators and annotations are not part of it, while operators,
  call targets, attributes and constants are, and `def` and `async def` stay
  distinct. Eligibility is separate: a body needs at least 8 semantic AST
  nodes (context and operator nodes not counted). This floor is a
  precision-oriented value derived from the current multi-repository dogfood
  corpus, not a universal constant: below it were leaf statements and single
  delegating calls, and from 6 to 10 the set of 4-or-more-function groups was
  the same. Same-file `visit_*` methods of one class whose shared body is at
  most three call statements including `generic_visit` (visitor protocol
  glue) are not reported. Severities and the cross-file output cap of 50 are
  unchanged. Cache `analysis-cache-v24`.
- Measured, same file, 8 external codebases of the 9-codebase replay: 39
  groups are gone (34 HIGH, 5 CRITICAL), every one below the floor; 11 HIGH
  groups are new, each one a body the old identity split by docstring (9),
  annotations or arguments (5), name (4) or decorator (1). 7 files move one
  band down, all 18 exit codes are unchanged, and sloppylint's AST visitor is
  not reported. One private codebase loses its 2 `to_dict` groups (one CRITICAL);
  another gains `viscosity_rescale_velocity` / `viscosity_rescale_force`,
  identical except for annotations. Cross-file, over the 11 codebases
  without the cap: 2,121 pairs are gone, all below the floor; 243 are new,
  151 renamed copies and 92 with the same name but a different docstring,
  annotations or local names.

### Fixed (`--init` target path)

- `slop-detector <path> --init` (or `--init <path>`) wrote `.slopconfig.yaml`
  and `.gitignore` into the working directory and detected the domain and
  adaptive signals there, not in `<path>`. Every read and write of an init
  (config, `.gitignore`, domain detection, adaptive signals, the merge with an
  existing config) now uses the given path; the default is still the working
  directory. A path that does not exist, or is a file, is refused with exit 2
  before anything is written, and no directory is created.
- `docs/CLI_USAGE.md` showed `slop-detector --init-preview` alone, which runs
  a scan; the preview is `--init --adaptive-init --init-preview`.

### Changed (self-calibration is advisory only)

- Scans no longer run self-calibration, and nothing writes calibrated weights.
  `--self-calibrate` still prints its report, now with a warning on stderr that
  the evidence is legacy; `--self-calibrate --apply-calibration` writes nothing,
  explains why on stderr, and exits 2. History recording is unchanged.
- Why: the history the calibrator learns from records neither the detector
  version, the configuration, nor the project root. Measured on 29,303 real
  history rows: 241 of the 301 "improvement" pairs (80%) had an unchanged file,
  so a detector or configuration change was learned as a user fix; 61% of
  flagged rows were flagged by pattern penalties that weights cannot move; and
  `project_id` came from the working directory, so projects scanned from one
  directory shared one history. The scan-time trigger also fired only at exact
  multiples of 10 multi-run files, so a 12-file project never calibrated, while
  the documentation said `>= 10`.
- `SelfCalibrator.apply_to_config` and `CALIBRATION_MILESTONE` are removed.
  The VS Code extension's Self-Calibrate command shows the advisory report
  without an Apply button, and treats exit 1 (insufficient data) as a report
  rather than a failure; its unused `slopDetector.showCalibrationHints`
  setting is removed. A provenance-stable Calibration v2 is planned for v3.10.

### Removed (configuration)

- `patterns.severity_threshold` ("minimum severity to report") is gone from
  the defaults and the `--init` template. Nothing ever read it: with
  `critical`, every severity was still reported. It is removed rather than
  implemented. A config that still sets it (earlier `--init` runs wrote it)
  loads as before and logs a warning; results are unchanged. To stop a
  pattern from reporting, use `patterns.disabled`.
- The same applies to more keys that the defaults, the `--init` template, the
  example config or the docs carried and that no code read:
  `patterns.enabled`, `thresholds.inflation`, `thresholds.ddc`,
  `advanced.min_file_size`, `advanced.max_file_size` and
  `advanced.ml_detection`, plus the example config's legacy names
  `thresholds.bcr` and `weights.bcr` (the inflation weight is
  `weights.inflation`; `weights.bcr: 0.30` was silently the default). The docs
  described inflation/ddc thresholds and a size limit that never applied. Each
  is removed, not implemented; a config that sets one loads, warns on stderr,
  and gives the same results. Only `thresholds.ldr` is a configurable
  threshold.
- LDR's empty-line rules no longer list `# TODO`, `# FIXME`,
  `# placeholder` and `# implementation details`: LDR skips comment-only
  lines before trying the rules, so they never matched. No result changes.
- The JS/TS analyzer's module docstring no longer lists
  `ts_missing_return_type`, a pattern no code emits.

## [3.9.1] - 2026-10-03

A checkpoint for the claim and path work after v3.9.0. Scores move: jargon in
import paths, identifiers, and license notices no longer counts (lower scores),
and jargon justified only by text no longer counts as justified (higher
scores). On 9 codebases (1,887 files) none of the claim and path changes
moved a file to another status (each step measured separately; the numbers
are below and in docs/RELEASE_NOTES.md). The new `phantom_member` pattern adds
findings (3 on 10 codebases); its effect on status was not measured as band
moves. The analysis cache moves to `analysis-cache-v16`, so the
first run re-analyzes every file.

### Added

- `phantom_member` (HIGH): an import names a module or attribute that an
  installed package does not define, such as `from json import parse` or
  `import json.this_api_does_not_exist`. `phantom_import` keeps its meaning (the
  package itself is not installed). The check reads the installed package's
  source only: the target is located with `importlib.util.find_spec` (which does
  not run it) and is never imported. The message names what it was checked
  against (installed version or Python version), since a name can be missing
  from the installed version without being invented.
- `unverified_imports` on every file result: imports of installed packages
  whose existence cannot be shown statically, each with a `reason`
  (`no_python_source`, `module_getattr`, `star_reexport`,
  `conditional_definition`, `dynamic_namespace`, `declared_in_all_only`,
  `runtime_dependent_alias`, `namespace_portion_not_installed`,
  `type_checking_only`), `evidence_state: "unknown"`, and
  `score_effect: "none"`. They are never findings and never scored.
- Not checked: relative imports, the project's own packages and sibling
  modules, `phantom_import_allowlist` entries, imports in a `try` body guarded
  by `ImportError`, and imports in an `except` branch (version fallbacks).
- On 10 codebases (1,959 files) it reports 3 findings: `json.parse` and
  `json.stringify` in sloppylint's hallucinated-import corpus, and one name
  missing from the installed `transformers` 4.57.6 in code written for v5. The
  first version reported 26; 23 were namespace-package portions from
  distributions that are not installed and version fallbacks in `except`
  branches, which are now `unknown` or skipped.
- Cost: about 6 to 8 percent of analysis CPU time with a cold cache (CPU time,
  `time.process_time`; 5.8 % on this repository's `src`, 7.8 % on
  `unstructured`). Parsed package sources are cached per file and modification
  time, and package lookups per `sys.path`.
- The analysis cache version moves to `analysis-cache-v13`.

### Changed

- Inflation (jargon) counts a claim only where a claim can be written: in a
  comment or a string literal (docstrings, log and error messages). The same
  word inside an import path, an attribute path, or an identifier is code, not
  a claim: `import torch.distributed`, `from x.distributed import y`,
  `config.distributed`, `nn.Embedding`, and `class Transformer` no longer
  count. If a file cannot be tokenized, every match counts as before. One-line
  docstrings are still skipped by the scan (unchanged; tracked separately).
- On 9 codebases (1,886 files; 2 of them have syntax errors and are excluded
  from the cost figure below) jargon hits went from 1,332 to 479 and justified
  hits from 855 to 254, with no new hits. All 853 removed hits were in code
  (282 import statements, the rest identifiers and attribute paths); an
  independent check found none inside a comment or string. 35 files got a
  lower deficit score, none higher, and no file changed status. In LMCache all
  277 removed hits were `distributed` in import paths and type annotations.
- Cost: files are tokenized only once a jargon candidate is found. Inflation
  CPU time on the same 1,884 files: 68.4 s before, 75.5 s after (86.9 s if
  every file were tokenized); `time.process_time`, best of 3, one session.
- The analysis cache version moves to `analysis-cache-v14`.

### Fixed

- A project whose checkout path contains a directory such as `build`, `dist`,
  or `.venv` above the project (for example `D:/build/myproj`) was analyzed as
  0 files, with no error: default exclusions were matched against the whole
  absolute path. They now apply only below the scan root.
- What a file's path says about it (test file, unit/integration/e2e, test
  corpus, default exclusion) is decided in one place, relative to a root
  (`slop_detector.path_facts`). Before, scan exclusion, file role, framework
  masking, claim test evidence, and the Markdown/text test summary each had
  their own rule, several of which looked at the whole absolute path, so a
  `tests` directory above the project could make source files test files.
  The root is the scan root for a project scan and the nearest project marker
  (`pyproject.toml`, `setup.py`, `.git`, ...) for a single file; without one,
  only the file name counts and directory facts are unknown.
- Test files are `test_*.py`, `*_test.py`, `conftest.py`, and files under a
  `tests`, `test`, or `__tests__` directory below the root. Integration and
  e2e come from an `integration`, `integration_tests`, `it`, or `e2e`
  directory or file name. The name hint `it_` was dropped: it matched any name
  containing `it_` (`test_split_words.py` counted as an integration test).
- `SlopDetector.analyze_file` takes an optional `root`. The analysis cache key
  includes the file's path facts, so a file analyzed under two roots never
  reuses the other's result. The cache version moves to `analysis-cache-v15`.
- On 9 codebases (1,887 files), in both project-scan and single-file mode: no
  score, status, pattern, masking, or `--ci-claims-strict` verdict changed.
  Report-only changes: in unsloth, 4 helper files under `tests/utils/` now
  count as unit-test evidence and one `test_e2e_*.py` file counts as e2e
  rather than unit; the test summary drops 3 LMCache source files named
  `check_mode_test_*.py` and 30 unstructured files that only had `test_` in a
  directory name (`test_unstructured/`, which the score path never treated as
  a test directory either).

### Changed (claim evidence)

- A license notice in a file's leading comments is not a claim. Leading
  comments (before the first code token; a shebang or encoding line does not
  end them) are split into paragraphs at blank lines. A paragraph is legal
  when it contains `SPDX-License-Identifier:`, `Copyright (c)`, `Copyright ©`,
  `Licensed under the Apache License`, `Permission is
  hereby granted`, `General Public License`, `Mozilla Public License`, or
  `Redistribution and use in source and binary forms` (case-insensitive,
  whitespace-normalized), or when it directly follows a legal paragraph and
  continues it (`the License`, `WARRANTY`, `WARRANTIES`, `applicable law`, a
  `licenses/` URL). The bare word "license" is not a marker, and license text
  after the first code token is treated like any other comment. On 9
  codebases this removes 119 jargon hits, all in leading notices (110 Apache
  "distributed under the License", 9 GPL "This program is distributed"), with
  no score or status change.
- Jargon is justified only by structure. The score path counts a justifying
  library where the code references a name imported from it (aliases
  included: `import torch as T` ... `T.nn`), plus `@cache`/`@lru_cache` and
  `.vectorize` for quality jargon. A library named in a comment, a string, or
  an identifier no longer justifies, and `distributed` no longer justifies
  itself (it was both a jargon word and a justifier). The function scope rule
  is unchanged.
- Claim evidence (`context_jargon`) has a state per requirement: `structural`
  (seen in code structure), `weak` (only a keyword in text or a class name),
  `absent` (measured, not there), `unmeasured` (no collector at this scope).
  Each claim has `support_level` (`structural`, `weak`, `unsupported`,
  `unmeasured`) and new `weak_evidence` / `unmeasured_evidence` lists;
  `found_evidence` holds structural evidence only and `missing_evidence`
  absent evidence only. `is_justified` is true only when structural evidence
  covers at least half of the requirements (unmeasured ones count in the
  denominator); it means "structurally supported", never "the claim is true".
  New `ContextJargonDetector.evidence_states()`.
- Test evidence is measured only in test files (path facts). For a source
  file, unit and integration tests are `unmeasured` (they live in other files)
  rather than reported missing. Complexity is never evidence:
  `advanced_algorithms` is `unmeasured`. Input validation and logging are read
  from the AST; a class named `...Factory` is a weak hint, not a design
  pattern.
- `--ci-claims-strict` treats unmeasured integration-test evidence as not
  covered, so a production claim in a source file still fails it. The gate
  and the Markdown report share one production-claim list
  (`context_jargon.PRODUCTION_CLAIMS`). Review questions list missing evidence
  as "lacks: ..." and unmeasured evidence as "... cannot be measured from this
  file".
- Measured on the same 9 codebases after the license-notice change: 34 fewer
  justified jargon hits (134 -> 100), 7 fewer structurally supported claims
  (16 -> 9), 17 files with a changed deficit score (15 higher, at most +11.45;
  2 lower), no status change, no `--ci-claims-strict` verdict change.
- The analysis cache version moves to `analysis-cache-v16`.

## [3.9.0] - 2026-10-03

### Security

- A scan no longer reads a model from the working directory. Before, every
  `SlopDetector` without an explicit model path opened
  `models/slop_classifier.pkl` relative to the current directory and unpickled
  it, so scanning from inside an untrusted repository could run code from that
  file, including with `--read-only`. Now no model is read unless a path is
  given, and nothing is ever unpickled (only `.json` models are read). Present
  since the default model path was introduced.

### Added

- `scan --read-only`: analyze without changing the project or the detector's
  own state. No history, impact, telemetry, or analysis cache (the cache
  database is not opened or created). Options that write or open stored state
  are refused with exit code 2: `--output`, `--fix`, `--dry-run`, `--governance`,
  `--emit-calibration-yaml`, `--show-history`, `--history-trends`, `--export-history`,
  `--self-calibrate`, `--apply-calibration`, `--init` and its write variants,
  `--ci-mode`, `--ci-report`.
- Import graph structure evidence (see [docs/IMPORT_GRAPH.md](docs/IMPORT_GRAPH.md)):
  `CrossFileReport.structure_evidence` and `summary.structure_evidence` in every
  `sweep` family, one block with `evidence_complete`, `coverage` (counts per
  resolution state), `unknowns` (internal imports that could not be checked),
  `circular_groups` (files that import each other in a loop, with the
  `execution_phase` of the whole group and stronger `inner_cycles`),
  `dependency_hubs` / `dependency_load` (fan-in / fan-out), `change_reach`
  (transitive dependents of the most imported files), `totals`, and `guide`.
  Standard library only, no new dependency.
- Every structure row is classified. A circular group whose loop runs
  (`import_time` or `deferred_runtime`) is `finding` with
  `finding_kind: "import_cycle"`: the structural view of a cycle `import_cycles`
  already reports, not a second finding. Type-checking-only loops, hubs, load,
  and reach are `context`; unchecked imports are `unknown`. `score_effect` is
  `"none"`: `risk_score`, `import_cycles`, sweep `verdict`, and `issues` do not
  depend on this block.
- `CrossFileReport.import_edges` (per-import evidence: addressing, outcome,
  root authority, target kind, `type_only`, `deferred`). Additive;
  `import_graph` keeps its shape.
- `--cross-file` prints circular groups, the most imported file, and how many
  imports were resolved, conditional, ambiguous, or unresolved; it says so
  instead of reporting a clean result when some internal imports were not
  checked. The default `scan` output is unchanged.

### Changed

- ML scoring has one model contract: a versioned JSON threshold classifier
  (`schema_version` 1, `model_type: threshold_classifier_gaussian_nb`, the 16
  features in order, per-class priors and statistics), defined in
  `ml/threshold_model.py` and used by both `scripts/retrain_model.py` and the
  runtime. A model is read only when a path is given (`SlopDetector(model_path=
  ...)`) and must be a `.json` file; it is validated field by field and any
  invalid model is reported as `unavailable`. The tracked model is now
  `models/slop_classifier.json` (converted from `slop_classifier.pkl`, which is
  removed; predictions identical). Training and scoring now compute features with
  the same function: before, the runtime halved `inflation_score`, defaulted
  missing `avg_complexity` and `ddc_score` to 1.0, and counted cross-language and
  nesting patterns differently from training. No scan reads numpy or
  scikit-learn any more; the sklearn `SlopClassifier` training tool is unchanged.
- Import resolution: internal-module resolution now lives in one shared module
  (`project_resolution.py`) used by `phantom_import`, manifest hygiene, and the
  cross-file import graph. Module roots carry an authority tier: declared in
  `pyproject.toml`, conventional `src/` (without `src/__init__.py`), flat
  project root, or conditional first-level child.
- The cross-file import graph resolves `src/`-layout projects from the project
  root, relative imports against the importer's package, `import a.b`
  statements, `from pkg import name` (package attribute before submodule, as
  CPython does), and PEP 420 namespace packages including multi-root portions
  at any depth. Relative imports climb the package hierarchy, so an import
  beyond the top-level package (an `ImportError` in CPython) is not an edge.
  Dotted names are resolved one segment at a time over the module roots in
  CPython finder order (regular package, then module; namespace portions only
  when no root provides either), so `foo.py` shadows a `foo/` directory and a
  module on any root beats namespace portions on others.
  Measured on this repository: 1 edge before, 285 after from the project root.
- Import cycles exclude edges inside `if TYPE_CHECKING:`, which never execute.
  Function-level imports still count: they execute when the function is called.
- Core dependency `tomli` on Python < 3.11, so `pyproject.toml` (declared module
  roots) is readable on 3.8-3.10 without dev extras; a missing TOML reader is now
  logged instead of silently ignoring declared roots.
- Split the Python analysis core into focused scoring, topology, and project
  aggregation modules while preserving the existing CLI and result contracts.
- The analysis cache version is `analysis-cache-v12`; results cached by earlier
  versions are not reused.

### Fixed

- Placeholder patterns check `async def` the same way as `def`:
  `pass_placeholder`, `ellipsis_placeholder`, `not_implemented`,
  `return_none_placeholder`, and `return_constant_stub` only looked at sync
  functions, so `async def f(): pass` produced no finding. Every exemption that
  applies to a sync function applies to its async twin (`@abstractmethod`,
  methods of an `ABC` subclass, `Protocol` methods, dunder methods, and
  `__aexit__` alongside `__exit__`). Sync findings are unchanged.
- The REST API no longer reports work it does not do. `POST /webhook/github`
  answered `{"status": "accepted"}` and scheduled a background task whose body
  was `pass`; `GET /status/project/{project_id}` returned nothing (a 500 error,
  since nothing matched its declared response). Both now answer
  `501 Not Implemented`, and the webhook schedules nothing. Found by the async
  placeholder check on this repository's own code.
- `--patterns-only` and `--disable` take effect; before, both were parsed and
  ignored, so the `slop-detector-patterns` pre-commit hook scored the full
  metric set. `--patterns-only` keeps reporting LDR, inflation and DDC but leaves
  them out of `deficit_score`, which then comes from pattern findings alone (one
  HIGH finding scores 5.0). `--disable ID` (repeatable) stops that pattern from
  running; an unknown ID is an error (exit 2) instead of a silent no-op. Both are
  recorded in the configuration, so they are part of the analysis cache key.
- The `slop-detector-patterns` pre-commit hook works when more than one file
  changes. pre-commit passes every changed file and `scan` takes one path, so the
  hook failed with "unrecognized arguments". Its entry is now
  `python -m slop_detector.precommit`, which runs the unchanged `scan` once per
  file, in input order, with the hook's flags, and returns the worst exit code;
  it has no analysis or scoring of its own, and the `scan` CLI is unchanged.
- `phantom_import` (CRITICAL) no longer fires on working imports of PEP 420
  namespace packages (`src/ns_pkg/` without `__init__.py`, a namespace split
  across roots declared in `[tool.setuptools.packages.find] where`, or a
  namespace whose first `.py` is deeply nested), nor on a top-level module file
  of a module root imported from another directory (`src/helpers.py` used as
  `import helpers` from `src/pkg/`). Imports of names that exist under no module
  root are still reported.
- `import_cycles` is deterministic. Files are visited in sorted order, each cycle
  starts at its smallest path (direction kept), and the list is sorted before the
  cap of 20. Before, the order, the rotation and, when cycles share files, which
  cycle was reported could change with `PYTHONHASHSEED` (for example `a -> b -> c`
  in one run and `a -> c` in the next). Counts and `risk_score` are unchanged on
  projects where the old output did not vary.
- ML model evaluation and its description. `scripts/retrain_model.py` fitted the
  model on all 784 samples and then scored 20% of those same samples, so the
  figures published with v3.7.1 (`accuracy=0.7962`, `precision=0.9524`,
  `recall=0.6742`) were not held-out. It now splits before fitting and also runs
  leave-one-repository-out over the 7 source repositories; the final model is
  fit on all samples afterwards (unchanged, byte for byte, when retrained on
  Python 3.12+; on 3.8-3.11 `sum()` is not compensated and the fit differs by
  about 5e-15 relative). Random holdout: accuracy 0.8535; leave-one-repository-out
  pooled: accuracy 0.7972, per repository 0.29 to 1.00; always predicting "bad":
  0.551. The labels are the detector's own `deficit_score >= 25` on the same
  scans, so these figures measure agreement with the rule-based score, not
  slop-detection accuracy; `models/pipeline_report.json` now says so
  (`independent_ground_truth: false`, `model_role:
  secondary_rule_distillation_signal`) and points to `models/slop_classifier.json`.
- Manifest hygiene no longer reports a deeply nested namespace package as an
  `undeclared_import`.
- `operations_manifest` no longer depends on `tomli` being installed by some
  other package on Python 3.8-3.10 (it imported it unconditionally at module
  import); `tomli` is now a declared dependency there.
- The package docstring and the Docker image label no longer claim
  "Production-ready" (the project's status is Beta), and the image label carries
  the package version instead of `2.0.0`.

### Behaviour changes to note

- No ML model is loaded by default. Code that relied on
  `models/slop_classifier.pkl` in the working directory now gets
  `ml_scoring.status = "disabled"`; pass a JSON model explicitly with
  `SlopDetector(model_path=...)`. `.pkl` models are refused.
- Async code can get new placeholder findings (and a higher `deficit_score`)
  where `async def` functions are stubs.
- `--patterns-only` now changes the score: metrics are reported but not scored.
- `POST /webhook/github` and `GET /status/project/{project_id}` answer `501`;
  `slop_detector.api.models.ProjectStatus` is removed.
- Projects whose graph was effectively empty (most `src/` layouts) can now get
  `import_cycle` and `layer_boundary_violation` findings, and
  `sweep boundary-violations` can return `verdict: fail` with no change in the
  project's code. The process exit code is unchanged (0). Check
  `summary.structure_evidence.evidence_complete` and `coverage` before
  suppressing a new finding.
- Imports that resolve only under a first-level child without a declared root
  (`backend/app/...`) are `conditional_internal`: `phantom_import` stays silent
  (v3.8.7 behaviour), but they are not graph edges until the root is declared.

---

## [3.8.9] - 2026-08-22 — Trust Boundaries, Scan Evidence, and Strictness Controls

### Added

- Project reports now expose a finding summary, severity distribution, and
  scan coverage envelope in JSON, text, Markdown, and Rich output.
- `--include-tests` explicitly includes only the built-in test-file exclusions;
  user-configured ignores and artifact exclusions remain intact.
- Known source files outside Python, JS/TS, and Go are reported as
  `unsupported` coverage rather than silently disappearing from scope.
- A labeled strictness corpus covers true alpha-renamed copies, symmetric
  comparators, declarative factories, Protocol markers, and valid context
  manager semantics.

### Changed

- Rust discovery now emits root-relative paths and is parity-checked against
  Python discovery before use on Windows and other platforms.
- Excluded-file evidence preserves exact totals and reason counts while capping
  detailed paths at 200 entries, preventing dependency trees from inflating
  machine-readable reports.
- Self-calibration documentation now states the actual boundary: history and
  automatic milestone application are repository-local operational adaptation,
  not independent external validation.

### Fixed

- Incompatible ML artifacts now report an explicit `ml_scoring=unavailable`
  capability state with schema evidence instead of failing silently.
- Dependency hygiene distinguishes undeclared imports, requirements-only
  declarations, optional imports, and unavailable runtime dependencies.
- Clone and placeholder checks no longer flag the covered intentional patterns;
  true copied logic remains detectable.
- A `clean` weighted deficit status no longer hides independent pattern
  findings from project-level human-readable output.

### Validation

- `472 passed` in the AI-SLOP-Detector Python suite.
- CuraFrame dogfooding: `186 passed in 17.02s` in an isolated environment.
- P4 output-contract scripts for test exclusion, coverage, and finding
  visibility all pass. These checks do not establish an aggregate accuracy
  rate or independent external validation.

---

## [3.8.8] - 2026-07-10 — VS Code Workflow Tightening and Packaging Metadata Cleanup

- Packaging metadata cleanup:
  - `pyproject.toml` now uses SPDX string form (`license = "MIT"`)
  - deprecated license classifier removed to match current setuptools guidance
- VS Code extension workflow reliability:
  - `Refresh Issues` now performs a real workspace re-scan instead of only repainting the tree
  - workspace scans replace stale cached file results, so renamed or removed files no longer linger in the sidebar
  - workspace issue selection now opens the exact file path rather than matching by basename only
  - Quick Fix actions now write `ignore` and `phantom_import_allowlist` entries into `.slopconfig.yaml` with duplicate-entry protection
  - command/view activation was expanded so the extension wakes reliably from the Command Palette and sidebar before a supported editor is open

## [3.8.7] - 2026-07-10 — False-Positive Reduction Pack and Self-Dogfood Tightening

### Changed

- Default ignore coverage now skips Claude worktree snapshots under `.claude/**`
  so transient agent scratch trees do not pollute project scans.
- DDC runtime accounting now computes the numerator from runtime-visible usage
  only, so a library imported at runtime is not undercounted just because the
  same package also appears in a `TYPE_CHECKING` block.
- Inflation jargon scanning now ignores standalone quoted literals inside
  vocabulary tables and constant lists; storing a buzzword lexicon is no longer
  treated as rhetorical inflation.
- JS/TS fallback callback-hell detection now counts structural control-flow /
  function blocks instead of raw braces, and AST depth now ignores object/array
  literals. React / TSX render trees and style objects are no longer treated as
  nested callbacks.
- `nested_complexity` now fires only when both depth and cyclomatic complexity
  exceed their thresholds, matching the strictness semantics used elsewhere.
- Tiny one-line helpers with a one-line noun-phrase docstring are now treated as
  neutral rather than docstring inflation.

### Fixed

- Phantom-import discovery now scans first-level monorepo package roots (for
  layouts like `backend/app/...`) and understands package/import alias pairs
  such as `grpcio -> grpc` and `pyyaml -> yaml`.
- Clone detection now requires a mutual-similarity clique plus a bounded size
  ratio instead of using a looser connected-component chain, reducing verifier /
  orchestrator false positives.
- Property-only accessor groups (`@property` summary getters) are exempted from
  clone-cluster findings.
- Self-dogfood hotspot pressure dropped materially after the boundary fixes:
  `AI-SLOP-DETECTOR` self-scan moved from `deficit_files = 8` to `3`, and
  `weighted_deficit_score` improved from `9.3892` to `6.4186`.

### Validation

- `python -m pytest tests/test_docstring_inflation.py tests/test_patterns/test_patterns.py tests/test_fp_reduction.py tests/test_js_analyzer.py tests/test_ddc.py tests/test_inflation.py tests/test_core.py -q`
- `python -m slop_detector.cli scan . --project --json` (this repository)
- `python -m slop_detector.cli scan <another local project> --json`

## [3.8.6] - 2026-06-15 — Strictness Stabilization, Coherence Cleanup, and Operations Split

### Added

- Strict same-file duplicate detection now surfaces in cleanup output as
  `same_file_exact_duplicate`, so `sweep dupes` and cleanup JSON can catch the
  exact-duplicate blind spot fixed in issue `#45`.
- The clone metric now detects files with exactly four near-identical helper
  functions instead of silently skipping them due to the previous
  `MIN_FUNCTIONS_FOR_CLONE=5` threshold mismatch.

### Changed

- Dead-code cleanup semantics now require real dead-code evidence
  (placeholder-only file or explicit dead-code pattern) instead of using
  generic high-deficit files as dead-code candidates.
- Clone wording is now consistent across code, renderers, cleanup output, and
  docs:
  - `exact_duplicate_pair` = exact same-file duplicates after local-name
    normalization
  - `function_clone_cluster` = near-identical function clusters
- `operations.py` was split further into focused helper modules:
  - `operations_payloads.py`
  - `operations_cleanup.py`
  - `operations_architecture.py`
  - with the earlier `operations_manifest.py` and `operations_render.py`
  - while keeping `slop_detector.operations` as a compatibility façade.
- Claude Code skill guidance now uses the canonical product surface:
  `scan`, `review`, `pulse`, `sweep`, `explain`, `verify-governance`, and
  `mcp`, instead of the older `/slop*`-centric workflow framing.
- README, roadmap, and development docs now reflect the current clone surfaces,
  operations split, and agent workflow model.

## [3.8.5] - 2026-06-07 — Dual-Audience Output (Plain for Humans, Actionable for Machines)

### Changed

- **Human summary hides internal algorithm names.** The Project Summary
  coherence row no longer leaks `vr_structural (exact MST)`; it now reads
  `Structure Coherence: 85% (Higher is more cohesive)` with a plain coverage
  note (`full` / `sampled (large project)`) across the rich, text, and markdown
  renderers. Centralized in `renderer_glossary.coherence_display()` (OSOT).

### Added

- **Machine output is now patch-complete (AI-agent friendly).** Project-level
  JSON / agent route / MCP output gains two additive keys:
  - `next_steps` — the same deterministic, prioritized action plan humans see
    (top concern, recommended sweep command, file to start with).
  - `metric_guide` — per-metric `value` / healthy `direction` / plain `means`,
    so an agent reading JSON gets the same semantics as a human reader.

### Notes

- The JSON `coherence_level` value (`vr_structural` / `vr_structural_approx`)
  is unchanged — only the human-facing label was translated. New keys are
  additive and backward-compatible; no existing key was renamed or removed.

---

## [3.8.4] - 2026-06-07 — Plain-Language Documentation Entry Point

### Changed

- **README entry point rewritten benefit-first**: a three-line value proposition
  with no internal mechanism, a de-jargoned "What Is It?" list (technical terms
  kept in parentheses), plus two new sections — "Why Not Just Use a Linter?"
  (honest comparison table vs ruff / pylint / ESLint / SonarQube, with `Partial`
  marked where they overlap) and "When NOT to Use This".
- **`docs/HOW_IT_WORKS.md`**: added a "What the Acronyms Mean" glossary that
  decodes every diagram (LDR, Inflation/ICR, DDC, Purity, GQG, Deficit Score,
  SR9), reusing the exact wordings the CLI prints (`renderer_glossary.py`).
- **`docs/CONFIGURATION.md`**: added plain-language comments to every key in the
  `advanced:` block and glossed GQG / self-calibration in the config-validation section.

### Notes

- Documentation only. No code, scoring math, public API, MCP, or npm typed
  contracts were changed. `MATH_MODELS.md` (intentionally technical) was left
  as-is.

---

## [3.8.3] - 2026-06-06 — Readable Output, Next Steps, VS Code Surfaces

### Added

**Human-friendly output (analysis -> action)**

- Project and per-file reports now render a metrics table with `Value`,
  `Healthy Direction`, and `What It Means` columns plus a deficit-band legend
  (`CLEAN <30 | SUSPICIOUS 30-50 | INFLATED 50-70 | CRITICAL >=70`), so scores
  are interpretable without prior knowledge (addresses the "no way to gauge the
  scores" feedback).
- Deterministic, rule-based `Next Steps`: each report names the top concern,
  recommends the matching cleanup command (`sweep unused-deps` / `dead-code` +
  `dupes`), and points at the highest-priority file plus `review` scoping.
- A single `renderer_glossary` module is the source of truth for metric labels,
  healthy direction, plain-language meaning, and health bands; the rich, text,
  and markdown renderers all consume it for identical wording.

**VS Code extension**

- Data layer now consumes the `ai-slop-detector` npm wrapper API and typed
  contracts instead of hand-rolled `child_process` calls; all backend execution
  flows through the wrapper (`scan` / `review` / `pulse` / `sweep`).
- New webview panels: 4D + `deficit_breakdown` (why-not-0.0), confidence-ranked
  cleanup plan, pulse health dashboard, and diff-aware changed-code review.
- Getting-started walkthrough, state-aware empty states, context-key view menus,
  and a domain-profile setting with `enumDescriptions`.
- npm wrapper gained `options.cwd`, `runTextCommand`, and typed function
  declarations so editor/agent consumers are fully typed.

### Changed

**P0 self-dogfood debt reduction**

- `operations.py` cleanup-family assembly was split into smaller helpers for:
  - dead-code collection
  - duplicate collection
  - manifest hygiene
  - stale suppressions
  - boundary review
- `operations.py` manifest hygiene paths now use smaller Python / JS helper
  stages instead of monolithic scanners.
- `operations.py` text and markdown cleanup renderers were split into smaller
  summary/target/issue formatting helpers.
- `cli_init.py` init orchestration was decomposed into smaller helpers for:
  - option resolution
  - domain resolution
  - preview handling
  - existing-config skip handling
  - YAML load / merge support
- `cli_init.py` domain detection and language counting now use dedicated
  collection/scoring helpers rather than single monolithic functions.

### Fixed

**P0 self-dogfood hotspot reduction**

- self-dogfood `pulse` weighted deficit score improved from `21.3221` to
  `18.9637` after refactoring `operations.py` and `cli_init.py`.
- `cli_init.py` dropped out of the top self-dogfood hotspot set and now scans
  as `clean` at the file level.
- `operations.py` dead-code heuristics now avoid treating obvious CLI / script
  entrypoints as placeholder-only files.
- `operations.py` no longer imports `tomli` directly in the scoring surface;
  runtime import fallback is now used to avoid phantom-import findings on the
  compatibility path.

**Dead-code family semantics**

- `sweep dead-code` now requires real dead-code evidence (a placeholder file or
  a dead-code pattern such as `pass_placeholder` / `not_implemented` /
  `interface_only_class`) instead of any high `deficit_score >= 30`. Live
  high-deficit files (e.g. `analysis_cache.py`, `api/server.py`) are no longer
  mislabeled; self-dogfood dead-code dropped from 58 to 10 candidates.

**Adaptive init no longer drops hand-written config**

- `--force-init` combined with `--apply-init-suggestions` previously overwrote
  `.slopconfig.yaml` with the template and then merged onto that template,
  losing hand-written keys. The pre-existing config is now captured before any
  overwrite and used as the adaptive merge base.

**`unused-deps` false positives**

- Standard-library modules (`abc`, `ast`, `collections`, ...) are no longer
  reported as `undeclared_import`. Detection uses `sys.stdlib_module_names` with
  a `sysconfig`-based discovery fallback for Python 3.8 / 3.9.
- The unused-dependency check now covers main `[project.dependencies]` only;
  `optional-dependencies` (dev/test tools like `black`, `mypy`, `pytest`) are no
  longer flagged as unused. Self-dogfood `unused-deps` dropped from 64 to 20.

---

## [3.8.2] - 2026-06-05 — Adaptive Init, Node Surface, Impact, Telemetry

### Added

**Adaptive `--init` onboarding flow**

- `--adaptive-init` adds a second-stage repository signal scan on top of the
  existing baseline `.slopconfig.yaml` generator.
- `--init-preview` prints adaptive suggestions without writing config.
- `--apply-init-suggestions` opt-in merges bounded suggestions into a new or
  existing `.slopconfig.yaml`.
- Adaptive signal collection now gathers:
  - manifest presence
  - language counts
  - noise directories
  - Python complexity candidates
  - architecture layout markers
  - cleanup markers

**NPM thin wrapper surface**

- Added a dedicated `npm-wrapper/` package for Node-first distribution.
- Added a thin launcher:
  - `bin/ai-slop-detector.js`
- Added wrapper runtime contract tests and CI coverage.
- Added explicit install story for:
  - `npm`
  - `pnpm`
  - `yarn`
  - `bun`
- Added package-local wrapper README and backend prerequisite documentation.
- Added version-pinned TypeScript contract exports at
  `ai-slop-detector/types` for `scan`, `review`, `pulse`, `sweep`, and
  `explain` JSON outputs.
- Added a programmatic Node API surface at the package root for:
  - `scanProject`
  - `reviewChanges`
  - `computeHealth`
  - `runCleanupFamily`
- Added an agent workflow guide covering JSON-first review, cleanup, health,
  and MCP-assisted usage patterns.

**Local impact and opt-in telemetry**

- Added repo-local impact tracking commands:
  - `slop-detector impact enable`
  - `slop-detector impact`
  - `slop-detector impact disable`
- Impact snapshots are stored in gitignored `.slop-detector/impact.json` and
  summarize trend deltas across repeated runs.
- Added telemetry control commands:
  - `slop-detector telemetry status`
  - `slop-detector telemetry enable`
  - `slop-detector telemetry disable`
  - `slop-detector telemetry inspect --example`
- Added anonymized telemetry payload construction and local queueing.
- Added inspect-first telemetry mode:
  - `AI_SLOP_DETECTOR_TELEMETRY=inspect`
  - prints a real payload without queueing or sending it

### Changed

- Adaptive suggestions stay conservative and evidence-backed:
  - ignore suggestions skip patterns already covered by defaults/profile rules
  - `god_function.domain_overrides` suggestions are exact-name and capped
  - architecture remains `stay_disabled` unless layered evidence is strong
- Existing-config init flow remains idempotent by default and only merges
  adaptive changes with explicit opt-in.
- README, CLI usage, and configuration docs now describe baseline init,
  adaptive preview, and explicit merge as distinct flows.
- npm wrapper documentation now states explicitly that Node is a transport
  surface over the Python core, not a second implementation.
- Impact and telemetry surfaces are kept out of the scoring path:
  scoring remains deterministic, while adoption observability is opt-in and
  separately controlled.

---

## [3.8.1] - 2026-06-04 — Absorption Chapter: Cleanup Confidence, Manifest Hygiene, Architecture Review

### Added

**Absorption chapter: cleanup planning and architecture review**

- Cleanup-family output now extends each `issues[]` item with:
  - `confidence`
  - `action_class`
  - `evidence`
- Cleanup confidence reuses existing signals instead of inventing a detached
  model:
  - `deficit_score`
  - churn
  - coverage
  - cleanup-local evidence
- `unused-deps` now includes project-level manifest hygiene for:
  - `pyproject.toml`
  - `package.json`
- New cleanup issue types:
  - `manifest_unused_dependency`
  - `undeclared_import`
- `boundary-violations` now supports an opt-in architecture review path with a
  layered preset and explicit `layer_boundary_violation` findings.

### Changed

- Architecture review remains cycle-only by default; layered boundary rules are
  opt-in through `.slopconfig.yaml`.
- Layered preset evidence now includes matched importer/importee patterns and
  the exact allow/forbid rule that triggered the finding.
- README, CLI, architecture, and configuration docs now describe the
  `v3.8.1` operational surface.

---

## [3.8.0] - 2026-06-04 — Canonical CLI Surface & Dogfood Stability

### Added

**Canonical CLI verbs**

- `slop-detector scan <target>` is now the preferred stable analysis entry point.
- `slop-detector review <target>` is now the preferred changed-code review surface.
- `slop-detector pulse <target>` is now the preferred repository health surface.
- `slop-detector sweep <family> <target>` is now the preferred cleanup-family surface.
- Legacy command forms such as `audit`, `health`, and direct cleanup-family verbs remain supported for compatibility.

### Fixed

**Dogfood hotspot prioritization stability**

- `prioritization.py` no longer assumes every AST `body` is a list while estimating executable lines for coverage overlays.
- `health` and `audit` now survive lambda-heavy files and other non-list AST body shapes during self-analysis.

### Changed

- README and CLI docs now present the canonical CLI surface first and treat earlier mixed flag/verb paths as compatible legacy entry points.

---

## [3.7.9] - 2026-06-04 — Governance Verification Gate

### Added

**Fail-closed governance verification**

- `slop-detector verify-governance` verifies `.cr-ep/governance_record.json`
  by recomputing the canonical record hash and failing closed on tamper.
- The gate also fails closed on policy violations such as `halt_count > 0`
  or `trust_tier == "UNTRUSTED"`.
- Governance verification is isolated from scoring so mathematical metrics and
  enforcement policy remain separate layers.

**Formal docs**

- `docs/MATH_MODELS.md` now carries the snapshot audit boundary used by the
  scoring model.
- `docs/GOVERNANCE.md` documents the governance artifact contract and
  verification command.

### Changed

- README, architecture notes, CLI usage, and release notes now describe the
  governance verification surface and the math/enforcement split.

---

## [3.7.8] - 2026-06-04 — Sovereign Upgrade Integration (P0-P4)

### Added

**Structural scaling**

- `core.py` now caps exact structural coherence at a configurable ceiling and
  falls back to a deterministic approximation above that limit.
- CLI flags expose the exact-ceiling and above-ceiling topology mode so the
  behavior is user-controlled instead of implicit.

**Inline suppression**

- Inline directive parsing now supports `# slop-disable-next-line`,
  `# slop-disable`, and `# slop-enable` with `pattern_id` or `all`.
- Suppressed issues are recorded in an audit ledger and surfaced in terminal,
  markdown, rich, and CI/gate output.

**Repeated-run cache**

- Python file analysis results can now be reused through a SQLite-backed cache.
- Cache entries are invalidated by file content, metadata, config fingerprint,
  and engine version drift.

**Priority hotspots**

- Project scans now combine deficit, git churn, and coverage gap to rank files
  by "fix first" priority.
- Hotspot reasons are exposed in human-readable form for agent and reviewer use.

**Agent-native surface**

- The FastAPI API now exposes `/agent/schema`, `/agent/file`, and
  `/agent/project` for structured consumers.
- Agent responses bundle summaries, suppression metadata, hotspots, and
  polyglot analysis results without changing the existing `/analyze/*` routes.

### Fixed

**Release documentation sanity**

- README, release notes, architecture docs, and API docs now describe the
  current integrated release rather than the earlier 3.7.7 baseline.

## [3.7.7] - 2026-06-04 — Cross-Language Aggregation Follow-Through & ML Pipeline Reproducibility

### Fixed

**Cross-language project aggregation completeness**

- `core.py` — `analyze_project()` now aggregates Python, JS/TS, and Go results into a
  single `all_results` collection before computing `total_files`, `deficit_files`,
  `clean_files`, `avg_deficit_score`, `weighted_deficit_score`, and
  `overall_status`.
- JS-only and Go-only projects no longer fall through the empty-project path and
  get mislabeled as `clean` with `total_files = 0`.
- Added language-neutral helpers for project aggregation so Python `SlopStatus`
  enum values and JS/Go string statuses are normalized through one boundary.

**Repo-relative ignore matching on absolute paths**

- `core.py` — `_should_ignore()` now accepts an optional `root` and matches both
  absolute and repo-relative normalized paths. Patterns such as `tests/**`,
  `**/*.generated.py`, and `src/**/*.generated.py` now behave consistently during
  project scans.
- `analyze_project()`, `_analyze_js_files()`, and `_analyze_go_files()` now pass
  `root=project_path_obj` into `_should_ignore()` so all three language paths use
  the same ignore semantics.

**Project metric consistency**

- `core.py` — `avg_ddc` now uses the Python-result count as its denominator
  (`max(1, len(results))`) instead of `total_files`. This restores consistency with
  `avg_inflation`, which is Python-derived only, and prevents JS/Go file counts
  from artificially depressing DDC averages.

**ML pipeline reproducibility and report correctness**

- `ml/pipeline.py` — `TrainingSample` now preserves generated source in `code`.
- `_build_dataset()` reuses `sample.code` instead of regenerating synthetic files,
  eliminating hidden drift between labeled sample creation and feature extraction.
- `_train_from_dataset()` centralizes dataset training, report writing, and
  fail-fast validation.
- Training now raises `ValueError` when only one class remains after filtering,
  instead of proceeding into an invalid one-class training run.
- `PipelineReport.n_samples`, `n_train`, and `n_test` now reflect usable feature
  rows rather than originally requested raw sample count.

### Added

- `tests/test_core.py` — regression tests for:
  - JS/Go-inclusive project aggregation
  - JS-only project status
  - repo-relative ignore behavior on absolute paths
  - recursive generated-file glob ignores
- `tests/test_ml_pipeline.py` — regression tests for:
  - synthetic sample code preservation
  - no-regeneration dataset building
  - usable-sample report counts
  - one-class fail-fast behavior

## [3.7.6] - 2026-05-24 — UX & Distribution: Deficit Breakdown, Idempotent `--init`, Windows Output Path

### Added

**Per-file `deficit_breakdown` (SLOP-003)**

- `core.py` — new `_compute_deficit_breakdown()` attributes a non-zero file score to its source dimensions via log-loss share allocation. Emits five penalty fields (`ldr_penalty`, `inflation_penalty`, `ddc_penalty`, `purity_penalty`, `pattern_hits`) plus `total`. Penalties sum to `total` within 0.01 when `deficit_score < 100`.
- `core.py` — `_calculate_slop_status` signature extended to return the breakdown alongside `(score, status, warnings)`.
- `models.py` — `FileAnalysis` gains a `deficit_breakdown: Dict[str, float]` field; `to_dict()` includes it when populated.
- README "Scoring Model" section now documents the five-field shape and the sum-to-total invariant.

**`coherence_level` documentation (SLOP-002)**

- README "Scoring Model" now lists the actual emitted values (`vr_structural`, `none`) — the v3.7.5 audit listed `mst_persistence` / `not_applicable`, but those names are not present in the code. Verify-first applied.

**60-Second First Run block (SLOP-005)**

- README gains a top-level "60-Second First Run" section that produces a working JSON result on any folder of Python without requiring `--init`.
- Quick Start and 60-Second blocks both recommend `--output <path>` over `> path` redirection (PowerShell BOM safety; SLOP-001).

### Changed

**`--init` is idempotent (SLOP-006)**

- `cli_commands.py:_run_init` — re-running `--init` on an initialized project now prints `[*] .slopconfig.yaml already initialized.` and exits **0** (previously exited 1). CI scripts that call `--init` unconditionally no longer fail on repeat invocations. `--force-init` retains the explicit overwrite semantic.

### Tests

- `tests/test_core.py` — `test_calculate_slop_status_thresholds` updated for the new 4-tuple return; new `test_deficit_breakdown_attribution_on_clean_file` covers field shape, conservation, and `to_dict` round-trip.
- `tests/test_domain_init.py` — `TestInitIdempotency::test_rerun_returns_zero` covers SLOP-006 acceptance.
- Full suite: **323 passed, 5 skipped** (was 321 passed, 5 skipped).

### Notes

- SLOP-001 was filed against v3.7.5 but the `--output` flag and UTF-8 (no BOM) write path already existed in that release. v3.7.6 keeps the code path unchanged and only adds documentation that points users away from shell redirection.
- SLOP-004 (per-file JSON schema) is deferred — `docs/SCHEMA_VALIDATION.md` already covers input-config validation; a separate output-shape schema requires more design work and was not material to the immediate UX gap.

---

## [3.7.5] - 2026-05-20 — False Positive Patch: Flat-Module Sibling Discovery + `phantom_import_allowlist`

### Fixed

**`phantom_import` false positives on flat-module projects (no pyproject.toml / `__init__.py`)**

- `patterns/python_imports.py` — `PhantomImportPattern`: added `__init__(allowlist)` parameter; modules listed in `phantom_import_allowlist` inside `.slopconfig.yaml` are now respected and skip phantom detection.
- `patterns/python_imports.py` — `_discover_sibling_modules()`: new helper that collects stem names of all `.py` files in the scanned file's own directory. Used as an additional skip set in `check()` so that sibling modules in flat projects (e.g. `cas_parser.py`, `cas_html.py`) are never flagged as phantom regardless of whether a project root is found.
- `config.py` — added `phantom_import_allowlist: []` to `DEFAULT_CONFIG` and `get_phantom_import_allowlist()` getter.
- `patterns/__init__.py` — `get_all_patterns()` now accepts `phantom_import_allowlist` and forwards it to `PhantomImportPattern`.
- `core.py` — `SlopDetector.__init__` passes `phantom_import_allowlist` from config to `get_all_patterns()`.

**Root causes addressed**

1. `_discover_project_packages` only recognised Python *packages* (directories with `__init__.py`); single-file modules in flat projects were invisible to it.
2. `phantom_import_allowlist` was a documented `.slopconfig.yaml` key that was parsed into the config dict but never read by `PhantomImportPattern`.

**Effect on CAS audit (Flamehaven Code Audit Standard)**

Flat-module project `cas_*.py` with project-local imports (`from cas_parser import ...`): phantom_import false positives eliminated. `overall_status` for the CAS package corrected from `suspicious` to `clean`.

### Tests

- `tests/test_fp_reduction.py` — 3 new regression tests: `test_sibling_module_not_flagged_as_phantom`, `test_phantom_import_allowlist_respected`, `test_discover_sibling_modules_returns_stems`.

---

## [3.7.4] - 2026-05-19 — False Positive Patch: ABC / Optional / FastAPI / Extras

### Fixed

**Pattern accuracy — 6 false-positive sources eliminated**

- `patterns/placeholder.py` — `EllipsisPlaceholderPattern`: added `@abstractmethod` guard; `def method(self) -> None: ...` in an ABC no longer fires `ellipsis_placeholder`
- `patterns/placeholder.py` — `InterfaceOnlyClassPattern._count_placeholder_methods`: `@abstractmethod` decorated methods are now excluded from the placeholder count; a pure ABC with N abstract stubs no longer triggers `interface_only_class`
- `patterns/placeholder.py` — `ReturnNonePlaceholderPattern`: added `@abstractmethod` guard + `_has_optional_return()` helper; `return None` in a method annotated `-> Optional[T]` or `-> T | None` is the Null Object pattern, not a placeholder stub
- `metrics/stub_density.py` — `calculate_stub_density()`: `@abstractmethod` functions are filtered before `_find_largest_clone_group`; an ABC with N identical abstract stubs no longer generates a spurious `CRITICAL` clone cluster
- `patterns/python_imports.py` — `_add_dep_names()`: PEP-508 extras specifiers (`psycopg[binary]`) are now stripped via explicit regex before canonicalisation; guarded imports for properly declared optional dependencies are no longer flagged as phantom
- `patterns/python_clones.py` — `_is_dispatcher_pattern()`: Signal 3 added — if the file contains a module-level `app` or `router` assignment (FastAPI / Flask route file), the entire file is exempt from clone-cluster flagging

**Additional accuracy fixes**

- `metrics/inflation.py` — `InflationCalculator._scan_for_jargon()`: word matching now uses `\b` regex boundaries; previously `"neural"` would match inside `neural_network_training` identifier names
- `metrics/inflation.py` — `academic` jargon list: `theorem`, `proof`, `lemma` removed; these are primary domain vocabulary in formal-methods and governance code, not AI slop signals
- `metrics/inflation.py` — `_MIN_DENSITY_LINES = 15`: jargon density is now computed against `max(logic_lines, 15)`; prevents a single jargon word in a 7-line file from scoring the same as 2 hits in a 14-line file
- `patterns/python_complexity.py` — `GodFunctionPattern`: pure line-length violations where complexity < 4 are no longer flagged; declarative setup code (argparse subcommand tables, config blocks) is computationally simple and should not trigger `god_function`

### Tests

- `tests/test_fp_reduction.py`: 6 regression tests added (cases ⑩–⑮), one per fixed FP source; all 324 tests pass
- `tests/corpus/placeholder_code.py`: ABC regression fixtures appended (abstract ellipsis stubs, Optional return, concrete NullImpl)
- `tests/test_inflation.py`: `test_justified_jargon` updated to use standalone word in comment; validates word-boundary detection

### Docs

- `docs/PATTERNS.md`: version header updated; descriptions corrected for `ellipsis_placeholder`, `return_none_placeholder`, `interface_only_class` (severity HIGH, threshold 50%), `function_clone_cluster` (algorithm: JSD < 0.05, not Jaccard 0.85), `phantom_import` (extras handling)

---

## [3.7.3] - 2026-05-04 — Hotfix: Graceful pydantic import + CI stability

### Fixed

- `config.py`: pydantic imports moved inside `try/except ImportError`; when pydantic is absent `_validate_yaml_config()` returns immediately — package imports cleanly in stripped environments (e.g. `pip install ai-slop-detector` before deps resolve)
- `tests/test_api_models.py`: guard changed from `importorskip("pydantic")` to `importorskip("fastapi")`; pydantic is now a base dep so the old guard no longer skipped the test, causing a collection error when fastapi (api extra) was absent

### CI

- `ci.yml` (Docker job): Docker Hub login now uses `continue-on-error: true`; push step conditional on `steps.docker_login.outcome == 'success'` — missing `DOCKER_USERNAME`/`DOCKER_TOKEN` secrets no longer fail the build
- `ci-gate-fixed.yml`: install pinned to `"ai-slop-detector>=3.7.3"` to prevent the self-referential quality gate from resolving to the broken v3.7.2 PyPI package

---

## [3.7.2] - 2026-05-04 — Runtime Schema Validation + VS Code Typed Boundary

### Added

**Core — data boundary validation**
- `config.py`: `_validate_yaml_config()` validates critical sections of `.slopconfig.yaml` before merging
  — Pydantic schemas `_WeightsSchema` (range `[0.0, 1.0]` per weight), `_DomainOverrideSchema` (str pattern, int thresholds `≥ 1`), `_GodFunctionSchema`
  — Bad user config (e.g. `weights.ldr: "hello"`, `complexity_threshold: "high"`) raises `ValueError` with exact field path at load time, before it can reach the GQG formula
- `models.py`: `__post_init__` range guards on computed metric results
  — `LDRResult`: clamps `ldr_score` to `[0, 1]` with `WARNING` log — protects `math.log()` in GQG scorer
  — `InflationResult`: clamps `inflation_score` to `[0, ∞)` — prevents negative score artefacts
  — `DDCResult`: clamps `usage_ratio` to `[0, 1]` with `WARNING` log
- `history.py`: `HistoryEntry.__post_init__` sanitises all numeric fields before SQLite insertion
  — Clamps `deficit_score ≥ 0`, `ldr_score / ddc_usage_ratio ∈ [0, 1]`, `n_critical_patterns / pattern_count ≥ 0`
  — Validates `fired_rules` as parseable JSON at write time (not silently on read); self-calibration grid search inputs are now structurally guaranteed

**VS Code Extension v3.7.2**
- `schema.ts` (new, 185 L): `ISlopReport`, `ILdrResult`, `IInflationResult`, `IDdcResult`, `ISlopPattern` TypeScript interfaces mirroring `FileAnalysis.to_dict()` contract; `ParseResult<T>` discriminated union (`ok / error`, never throws); `parseSlopReport(data: unknown): ParseResult<ISlopReport>` — handwritten type predicate guards on all required fields, `status` enum membership, `ldr.ldr_score` numeric, `pattern_issues[i]` shape
- `analyzer.ts`: `runSlopDetector()` return type narrowed `any → Promise<ISlopReport>`; `parseSlopReport()` applied after `extractJson()`; schema mismatch throws with exact `field / expected / got` path and version-hint message

---

## [3.7.1] - 2026-05-03 — Self-Scan Quality Pass + LintEscape False Positive Fix

### Fixed

**Pattern accuracy**
- `patterns/python_lint.py`: `LintEscapePattern.check()` now skips lines that fall inside string/docstring literals — `# noqa:` text in docstrings (e.g., `"""...has '# noqa: F401'..."""`) was incorrectly flagged as a live lint suppression; fix uses `_string_literal_lines()` to collect all `ast.Constant[str]` line ranges and exclude them from the regex scan

**Code quality (self-scan audit — avg_deficit 13.85 → 9.80)**
- `cli_commands.py L215`: `except OSError: pass` in `detect_domain()` replaced with debug-level log — domain detection is best-effort but the exception should be observable
- `cli_commands.py L380`: `except Exception: pass` in `_check_calibration_hint()` replaced with debug-level log — calibration hint failure is informational, but silent discard masked the exception; `# noqa: BLE001` retained (broad catch is intentional for never-block semantics)
- `scripts/global_injector.py`: Patch 1 (`DEFAULT_CONFIG["weights"]` rewrite) removed from `inject_config_py()` — dogfooding-calibrated values belong only in `DOMAIN_PROFILES["general"]["capability_vector"]`, not in the canonical production fallback; the regex was also outdated (3-key pattern, no purity) so it already MISS-ed, but the wrong design intent was preserved in code

**Documentation accuracy**
- `docs/SELF_CALIBRATION_LEGACY_NOTES.md §2` diagram: removed `config.py L31: DEFAULT_CONFIG["weights"]` injection target — injector only writes to `DOMAIN_PROFILES["general"]`; added clarifying note
- `docs/SELF_CALIBRATION_LEGACY_NOTES.md §3.1` GQG formula: added `max(1e-4, ...)` clamp guards (matching `core.py:484-487`) — previously showed bare `log(x)` which would be `−inf` at zero
- `docs/SELF_CALIBRATION_LEGACY_NOTES.md §4.3` Before column: ddc corrected to `0.20²` with footnote explaining pre-3.7.0 historical value was `0.30`
- `docs/CLAUDE_CODE_SKILL.md`: loop label `scan -> interpret -> patch -> re-scan -> gate` corrected to `scan -> diagnose -> patch -> re-scan -> gate -> calibrate` in 4 locations; Quality Loop section updated to 7 numbered steps with role labels
- `claude-skills/slop-detector/SKILL.md` (installed copy): same loop correction applied

**README balance**
- `Claude Code Skill` section demoted to compact "Claude Code Integration" block (38 lines → 10 lines) — convenience feature was given equal billing with core detection features
- `Self-calibration engine` section restored as "Empirical Weight Calibration" with Mermaid flywheel diagram; "Breaking the Self-Referential Bias" bullet list merged into single intro paragraph — three redundant restatements collapsed to one cohesive statement; `[Calibration]` nav link restored

### Changed

**`.slopconfig.yaml` — domain_overrides expanded for justified structural complexity**
- `god_function`: added overrides for `detect_domain` (cc=13, domain trigger scanner), `_collect_imports` (cc=21/depth=7, DDC import resolver), `_analyze_regex` (118L, Go line dispatcher), `_run_self_calibration` (118L, CLI calibration orchestrator), `_check_calibration_hint` (56L, result formatter)
- `nested_complexity`: added overrides for same functions plus `_collect_all_members`, `_collect_noqa_imports`
- `ignore`: added `scripts/generate_download_chart.py` — legacy chart utility with optional `matplotlib`/`numpy` deps not in main venv; phantom_import flags are expected

**`.gitignore`**: added `scripts/injection_report.json` — auto-generated audit trail from `global_injector.py`, not source

**Claude Code Skill — workflow upgrade**
- `claude-skills/slop-detector/SKILL.md`: 3-Phase Pipeline execution model added
  - Phase 1 Triage: structured table (file / score / status / top issue) with session baseline stored for delta comparison
  - Phase 2 Deep-Dive: Confidence Routing by status band — CRITICAL_DEFICIT immediate; SUSPICIOUS routes through `/slop-file` second-pass before escalation (reduces false escalation of borderline files)
  - Phase 3 Action Plan: ordered fixes with explicit gate-readiness assessment
- `/slop-delta` new command: before/after comparison table against session baseline; regression detection; "never say fixed without a measured delta" rule enforced
- Each command ends with explicit `→ Next:` guidance — eliminates user uncertainty about next step
- `lint_escape` added to Patch Guidance table

**VS Code Extension v3.7.1** (`vscode-extension/`)
- P1: 855-line monolith split into 8 focused modules (`state` / `analyzer` / `diagnostics` / `statusbar` / `commands` / `calibration` / `codeActions` / `treeview` / `codelens`)
- P2: `SlopCodeActionProvider` — QuickFix for `phantom_import` / `god_function` / `lint_escape`; "Add to .slopconfig.yaml ignore" action
- P3: TreeView sidebar — 3-level hierarchy (file → 4D metric row → issue list); CRITICAL→LOW sort; click-to-navigate; Refresh + Analyze Workspace title-bar buttons
- P4: `SlopCodeLensProvider` — file-level summary at line 0 + per-function issue hints; `slopDetector.enableCodeLens` setting

---

## [3.7.0] - 2026-05-02 — Dogfooding Model Calibration + SKILL.md Contract Repair

### Added

**Real-world Dogfooding Model**
- `scripts/retrain_model.py`: new `ThresholdClassifier` (pure-Python, no `sklearn` required) trained on real dogfooding data
- Handled 784 actual samples from 7 distinct repositories with 55.1% bad class distribution
- Achieved stable evaluation: `accuracy=0.7962`, `precision=0.9524`, `recall=0.6742` replacing previous initial baseline models (`accuracy=1.0`)
- Extracted and applied key thresholds for `ldr_score`, `inflation_score`, `ddc_score`, `god_function_count`
- Completely replaced `models/training_data.json` and `models/slop_classifier.pkl` with live representations
- Removed legacy `_real` suffixed files to streamline models structure

**SKILL.md — CLI surface documented**
- `--emit-calibration-yaml` / `--calibration-output` / `--calibration-profile` (choices: internal | restricted | public)
- `--cross-file` cross-file dependency + clone analysis
- `--governance` CR-EP session artifact emission
- `--gate` (SNP) vs `--ci-mode hard` (CIGate) gate path distinction
- ML score availability: appears in `--json` output when ML model is loaded
- `domain_overrides` corrected to per-function pattern exemption format

### Fixed

**SKILL.md — 10 OSOT violations repaired (Sentinel-verified)**

Critical (command contract errors):
- G1: `ddc` default weight `0.30` -> `0.20` (matches `core.py:479`)
- G2: `/slop-gate` split -- `--gate` (SNP/sr9/di2/jsd/ove, PASS/HALT) vs `--ci-mode hard --ci-report` (CIGate, exit code)
- G3: `DEPENDENCY_NOISE` status added with exact trigger (DDC < 20% AND no critical patterns AND inflation <= 1.0)
- D1: Project-level `CRITICAL_DEFICIT` threshold corrected to `weighted_deficit_score >= 50`; file vs project scope distinguished
- D2: CI hard gate completed -- 4 conditions: deficit >= 70, patterns >= 3, inflation >= 1.5, ddc < 0.5

Medium (documentation drift):
- G4: `fhval spar` marked as external Flamehaven tool with install prerequisite
- D3: Domain profile names corrected (`web/api`, `library/sdk`, `cli/tool`, `scientific/ml`, `scientific/numerical`, `bio`, `finance`)
- D4: `domain_overrides` YAML corrected -- per-function pattern exemption, not metric threshold override
- D5: Self-calibration two-gate structure documented -- outer trigger: 10 multi-run files milestone (`CALIBRATION_MILESTONE=10`); inner floor: >= 5 improvements + >= 5 fp_candidates per class. Previous docs described only one gate, causing confusion
- D6: DDC warning threshold added (< 0.70 = WARNING, < 0.50 = CRITICAL); calibration injection profile `internal` documented; DDC three-band zone table added

**Code bugs (Sentinel post-calibration audit)**

Critical:
- BUG-1: `config.py:31` DEFAULT_CONFIG weights corrected to `{ldr:0.40, inflation:0.30, ddc:0.20, purity:0.10}` — calibration had accidentally written general domain `capability_vector` values into `weights` key, causing no-init path to use `ddc=0.6215` instead of `0.20`; `purity` was absent (always fell back to GQG hardcoded 0.10)
- BUG-1: `config.py:150` `get_weights()` fallback aligned to same values + `purity` added (was dead code but divergent)
- BUG-2: `cli_renderer.py:500` Markdown findings filter threshold corrected `0.3` -> `30.0` — was comparing 0-100 scale deficit_score to 0.3, causing all files to appear in Detailed Findings section regardless of CLEAN status

High:
- BUG-3: `cli_renderer.py:446,450` Test function counts replaced with AST-actual counts via `_count_test_functions_ast()` — hardcoded `+= 5` / `+= 10` per file caused fabricated "Test Evidence" statistics in Markdown/text reports

Medium:
- BUG-5: `self_calibrator.py:697` `_rewrite_key()` scoped to `weights:` YAML block only — global MULTILINE regex could corrupt identically-named keys in other YAML sections (e.g., comments or custom domain stanzas)

### Refactored

**cli_renderer.py split (730 lines → 4 renderer modules)**
- `renderer_rich.py` (~270 lines): Rich console rendering, `RICH_AVAILABLE`, `list_patterns`, `print_rich_report`, all `_build_*` panel helpers
- `renderer_markdown.py` (~240 lines): `get_mitigation`, test-evidence helpers, `_md_*` section builders, `generate_markdown_report`
- `renderer_text.py` (~80 lines): `_text_*` helpers, `generate_text_report`
- `renderer_html.py` (~30 lines): `generate_html_report`
- `cli_renderer.py` converted to 17-line re-export shim — all existing `cli.py` imports unchanged

**patterns/python_advanced.py split (1150 lines → 5 domain modules)**
- `python_complexity.py` (327 lines): `GodFunctionPattern`, `DeadCodePattern`, `DeepNestingPattern`, `NestedComplexityPattern`
- `python_lint.py` (102 lines): `LintEscapePattern`
- `python_imports.py` (282 lines): `PhantomImportPattern` + 8 resolution helpers
- `python_clones.py` (76 lines): `FunctionClonePattern`
- `python_naming.py` (123 lines): `PlaceholderVariableNamingPattern`

---
## [3.6.0] - 2026-04-28 — Claude Code Skill + Documentation Fixes

### Added

**Claude Code Skill — `claude-skills/slop-detector/`**
- `SKILL.md` with YAML frontmatter (`name: slop-detector`, description 456 chars)
- Four slash commands: `/slop` (full project scan + interpretation), `/slop-file [path]`
  (single file + per-pattern fix guidance), `/slop-gate` (CI hard gate PASS/FAIL),
  `/slop-spar` (adversarial validation via `fhval spar`)
- Implements full `scan -> patch -> re-scan -> gate` quality loop with delta reporting
- Session-persistent review criteria: quality policy lives in skill layer, not prompt
- `docs/CLAUDE_CODE_SKILL.md` — full skill documentation with command reference,
  metric explanation table, patch reference, and calibration guide
- README `Claude Code Skill` section with install instructions and loop diagram

### Fixed

**Documentation accuracy**
- `What It Detects` table: corrected "Three metric axes" to "Four metric axes"; added
  Purity row (`exp(-0.5 x n_critical_patterns)`) — consistent with 4D scoring model
  stated in introduction and `docs/MATH_MODELS.md`
- Scoring Model: added normalization note — weights sum to 1.10; GQG divides by
  `total_w` so exact normalization is not required (matches `docs/MATH_MODELS.md:160`)
- Quick Start: added missing `pip install "ai-slop-detector[go]"` extra (was listed in
  Key Features and `pyproject.toml` but absent from Quick Start)
- Positioning: added `Not a style linter. A structural-risk scanner for AI-assisted code.`
  under the tagline

### Removed

- `tests/manual_test/audit_report.md`, `audit_report_full.md`, `report.md` — stale
  artifacts from previous manual runs; no automated test dependency

---

## [3.5.0] - 2026-04-13 — Phase 3: Domain-Aware Init + JS/TS + Go Analysis

### Added

**Phase 3a — Domain-Aware `--init` (v3.5.0)**
- `DOMAIN_PROFILES` dict in `config.py`: 8 built-in profiles (`general`, `web_frontend`,
  `data_science`, `cli_tool`, `library`, `ml_research`, `backend_api`, `scientific`)
  each with normalized `capability_vector` weights (`w_ldr`, `w_inf`, `w_ddc`, `w_pur`)
- `detect_domain(project_path)`: heuristic auto-detection from file patterns and directory
  structure; returns the closest matching domain key
- Domain-aware `_run_init()`: generates `.slopconfig.yaml` pre-seeded with the detected
  domain's weight profile; printed as a user-visible suggestion in CLI output
- `--domain` CLI flag: explicitly override auto-detection (`slop-detector --init --domain web_frontend`)
- 21 new tests in `tests/test_domain_init.py` covering all 8 profiles and CLI flag

**Phase 3b — JS/TS Analysis via JSAnalyzer v2.8.0**
- `languages/__init__.py`: activated `JSAnalyzer` for `.js`, `.jsx`, `.ts`, `.tsx` extensions
  (was commented-out stub); `LANGUAGE_ANALYZERS` dict now maps all four extensions
- `models.py`: added `js_file_results: List[Any]` field to `ProjectAnalysis` dataclass;
  `to_dict()` serializes each entry via `.to_dict()` when available
- `core.py`: `_JS_EXTENSIONS` frozenset; `_get_js_analyzer()` lazy-loader; `_analyze_js_files()`
  private method scanning with `rglob`; `analyze_js_file()` public API; JS analysis is computed
  before the Python early-return path so pure-JS projects return correct results
- `analyze_project()` early-return path now includes `js_file_results` in the returned
  `ProjectAnalysis` (previously JS results were lost when no Python files were found)
- `optional dep [js]`: `tree-sitter>=0.25.0`, `tree-sitter-javascript>=0.23.0`,
  `tree-sitter-typescript>=0.23.0` (regex fallback active when not installed)
- 32 new tests in `tests/test_js_analyzer.py`: instantiation, line counting, slop scoring,
  issue detection (regex fallback), TS-specific `any` detection, AST mode (skipped without
  tree-sitter), and `SlopDetector` integration

**Phase 3c — Go Analysis via GoAnalyzer v1.0.0**
- `languages/go_analyzer.py`: standalone `GoAnalyzer` class with `GoIssue` + `GoFileAnalysis`
  dataclasses; detects `go_empty_func`, `go_panic`, `go_fmt_print`, `go_ignored_error`,
  `go_todo_comment`, `go_god_function`; regex fallback always active; optional `tree-sitter-go`
  guard for future AST enrichment
- `languages/__init__.py`: imports `GoAnalyzer`; `.go` added to `LANGUAGE_ANALYZERS`
- `models.py`: `go_file_results: List[Any]` field added to `ProjectAnalysis`; `to_dict()`
  serializes via `.to_dict()` per entry
- `core.py`: `_GO_EXTENSIONS` frozenset; `_get_go_analyzer()` lazy-loader; `_analyze_go_files()`
  private method; `analyze_go_file()` public API; Go analysis hoisted before early-return
  (same pattern as JS — pure-Go projects populate `go_file_results` correctly)
- `optional dep [go]`: `tree-sitter>=0.25.0`, `tree-sitter-go>=0.23.0`
- 24 new tests in `tests/test_go_analyzer.py` covering all patterns, slop scoring, and
  `SlopDetector` integration

### CI
- New `test-js` job: installs `.[dev,js]` and runs `tests/test_js_analyzer.py` on Python 3.11
- New `test-go` job: installs `.[dev,go]` and runs `tests/test_go_analyzer.py` on Python 3.11

### Added (self-calibration improvements — v3.5.0 patch)

- **Schema v5 `project_id`** (`history.py`): `project_id TEXT` column added (auto-migrated).
  Set to `sha256[:12]` of the resolved cwd at scan time. Prevents cross-project signal
  pollution in the global `~/.slop-detector/history.db`.
- **Project-scoped calibration** (`self_calibrator.py`, `cli_commands.py`): `calibrate()`
  accepts `project_id` and passes it to `_load_history()` and `_extract_events()`.
  `_record_history()` and `_check_calibration_hint()` now compute and thread `project_id`
  via new `_compute_project_id()` helper.
- **Better calibration trigger** (`cli_commands.py`, `history.py`): milestone is now
  `count_files_with_multiple_runs(project_id)` instead of `count_total_records()`. A first-time
  scan of N files records N rows but zero repeat-file pairs, so `total_records % 10 == 0` was
  a false trigger. Only files scanned ≥2× can produce improvement/fp_candidate events.
- **Domain-anchored grid search** (`self_calibrator.py`): `_grid_search()` accepts
  `domain_anchor` dict; when provided each dimension's range is constrained to
  `[anchor - DOMAIN_TOLERANCE(0.15), anchor + DOMAIN_TOLERANCE]` (clipped to absolute
  MIN_W/MAX_W). `_check_calibration_hint()` passes `current_weights` as the anchor so
  calibration stays within the domain's meaningful weight region.
- **`DOMAIN_TOLERANCE = 0.15`** constant added to `self_calibrator.py`.
- **Domain-drift warning** (`self_calibrator.py`): `CalibrationResult` gains `warnings: List[str]`
  field (empty by default). After a successful calibration, `calibrate()` compares each optimal
  dimension weight against `domain_anchor` (or `current_weights` as fallback); any dimension that
  drifts more than `DOMAIN_DRIFT_LIMIT = 0.25` appends a human-readable warning. Warnings are
  surfaced by `_run_self_calibration()` with a yellow `[!]` prefix (rich) or plain `[!]` prefix
  (plain output).
- **`DOMAIN_DRIFT_LIMIT = 0.25`** constant added to `self_calibrator.py`.
- **16 unit tests in `tests/test_calibration_patches.py`**: P2 (6 tests: empty DB, single-run
  exclusion, multi-run count, 3-run dedup, project_id scoping, cross-contamination guard),
  P1 (3: project_id persisted, null stored as null, `_load_history` filter), P3 (3: unconstrained
  covers full ldr range, constrained stays within ±DOMAIN_TOLERANCE, fewer candidates),
  P4 (4: field exists + defaults empty, independent instances, drift warning fires, no warning
  when drift small). 308/308 green.

### Fixed

- **`jq` parse error in "Self SLOP Detection" CI job** (`cli_commands.py`): root cause was
  `_check_calibration_hint()` printing calibration milestone text to stdout after the JSON
  block when `src/` contained ≥10 files (a CALIBRATION_MILESTONE=10 multiple). jq received
  `{...json...}\n[*] Calibration milestone...` and rejected it as invalid JSON. All
  `_check_calibration_hint()` prints now go to `file=sys.stderr`.
- **`float("inf")` in JSON output** (`metrics/inflation.py` L157): `_compute_inflation_score()`
  returned `float("inf")` when `logic_lines == 0` and `effective_jargon > 0`. Python's
  `json.dumps` serialises this as `Infinity` (invalid RFC 8259). Changed to `10.0` (same cap
  as the normal code-path `min(..., 10.0)`) — maximally-inflated sentinel, no JSON leakage.
- **`avg_inflation` filter regression** (`core.py`): previous fix used `status != "error"` as
  an inf guard; with the sentinel changed to `999.0` the guard became dead code. Replaced with
  `math.isfinite(r.inflation.inflation_score)` — correctly excludes any non-finite value
  regardless of status string.
- **`_sanitize_for_json` hardened** (`cli.py`): added `tuple` handling alongside `list`; added
  `json.dumps(..., allow_nan=False)` so any residual non-finite float raises `ValueError`
  immediately rather than silently emitting invalid JSON.
- **E2E calibration tests** (`tests/e2e_v321/test_e2e_v321.py`): `milestone_fired` and
  `auto_calibrated` assertions now check both stdout and stderr so the tests remain green after
  the print redirection.

---

## [3.4.1] - 2026-04-12 — CI Fixes + STUB FileRole + Auto-Config Detection

### Added

- **`FileRole.STUB`** (`file_role.py`): new role for pure Protocol/ABC interface stubs.
  Files where all top-level class definitions inherit from `Protocol`, `ABC`, or `ABCMeta`
  and contain no top-level function definitions are now classified as STUB.
  STUB skips `ldr` and `patterns` checks — `...`-body stubs and clone patterns are
  structurally expected, not quality deficits.
- **STUB regression test** (`tests/test_fp_reduction.py` ⑥): asserts Protocol-stub files
  produce `FileRole.STUB` and `SlopStatus.CLEAN` to prevent silent regression.
- **Auto-detect `.slopconfig.yaml`** (`cli.py`): when `--config` is not specified the CLI
  now probes the project root (project mode) or the file's parent directory (single-file
  mode) for `.slopconfig.yaml` and loads it automatically.

### Fixed

- `classify_file()` signature: `tree: ast.AST` → `tree: ast.Module`; `ast.AST` has no
  `.body` attribute — `ast.parse()` always returns `ast.Module`. Fixes mypy `attr-defined`
  error.
- Python 3.8 CI compatibility: replaced `with (A, B):` parenthesized context manager
  syntax (Python 3.9+) with nested `with` statements in `test_calibration_injection.py` and
  `test_cli.py::test_main_emit_calibration_yaml`.

### Added

**Calibration injection emission for SPAR-adjacent review**
- Added `slop_detector/calibration_injection.py` to emit a structured YAML surface for
  downstream SPAR review.
- Added CLI flags:
  - `--emit-calibration-yaml`
  - `--calibration-output`
- The emitted payload carries:
  - project identity
  - live analysis summary
  - calibration surface
  - claim-risk candidates
  - suggested maturity hints
  - SPAR review hints
- Added tests covering payload generation and CLI emission.
- Added calibration injection redaction profiles:
  - `internal`
  - `restricted`
  - `public`
- Default CLI emission now uses `restricted` to reduce accidental exposure of
  implementation weakness surfaces in exported YAML.

## [3.4.0] - 2026-04-12 — Phase 2: Per-Rule FP Tracking + Purity Weight Ceiling

### Added

**Per-Rule FP Rate Tracking (self-calibration v3.4.0 — Phase 2A)**
- `history.py` schema v4: new `fired_rules TEXT DEFAULT NULL` column stores
  `{"pattern_id": count}` JSON per scan row; old rows degrade gracefully to `NULL`
- `HistoryEntry.fired_rules: Optional[str]` field + `record()` builds the JSON dict
  from `file_analysis.pattern_issues`
- `SelfCalibrator._calc_per_rule_fp_rates()`: computes per-rule FP rate across all
  labeled CalibrationEvents; only rules seen ≥ `MIN_RULE_OCCURRENCES=3` times included
- `_parse_fired_rules(json_str) -> List[str]`: module-level helper for safe JSON parsing
- `CalibrationEvent.rule_ids: List[str]`: pattern IDs fired during that event
- `CalibrationResult.per_rule_fp_rates: Dict[str, float]`: rule_id → FP rate output
- Rich per-rule FP table in `--self-calibrate` output (rules ≥50% shown; ≥70% = HIGH FP)
- Plain-text fallback for non-rich environments

**Purity Weight Ceiling (self-calibration v3.4.0 — Phase 2B)**
- `MAX_PURITY_WEIGHT = 0.25` constant: caps purity dimension at 25% of weight budget
  (was implicitly up to 65% via MAX_W; purity is count-based and more volatile than ratios)
- `MIN_RULE_OCCURRENCES = 3` constant: minimum events per rule to include in FP rate stats
- Grid search `_grid_search()` respects ceiling: purity iterates `[0.10, 0.15, 0.20, 0.25]` only

## [3.3.0] - 2026-04-12 — Phase 1 False-Positive Reduction

### Added

**File Role Classifier (`file_role.py`)**
- New `FileRole` enum: `SOURCE`, `INIT`, `RE_EXPORT`, `TEST`, `MODEL`, `CORPUS`
- `classify_file()` auto-detects the role of each file being analyzed
- `ROLE_SKIP` map: per-role metric suppression (e.g., INIT skips `ldr`+`ddc`)
- `_SkipProxy` in `core.py`: thin proxy that nullifies skipped metric contributions
  without duplicating the GQG scoring formula

**DDC Annotation-Only Import Tracking (FP ①)**
- `UsageCollector` now tracks `annotation_used` — names referenced only in type annotations
- Imports used exclusively in type hints (e.g., `argparse.Namespace`) are excluded
  from both `unused` list and `usage_ratio` denominator
- Eliminates false-positive SUSPICIOUS on files with annotation-heavy APIs

**`# noqa: F401` Recognition (FP ②)**
- `_collect_noqa_imports()` scans inline comments for `# noqa: F401` markers
- Such imports are excluded from `unused` and denominator — treated as intentional suppressions

**`__all__` Re-Export Recognition (FP ③)**
- `_collect_all_members()` collects names published via `__all__`
- Imports re-exported through `__all__` are excluded from `unused` — they have runtime value

### Changed

- `analyze_file()` and `analyze_code_string()` in `core.py` now accept a `skip` set
  derived from file role classification
- `_calculate_slop_status()` and `_build_metric_warnings()` accept `skip` parameter
- `DEPENDENCY_NOISE` override respects `skip` — won't fire for INIT/RE_EXPORT files

### Fixed

- `usage_ratio` calculation now correctly uses `runtime_imports` (all imports minus
  excluded set) as denominator, not raw total imports

---

## [3.2.1] - 2026-04-11

### Added

**P1 — Auto-calibration at milestone (`cli.py` `_check_calibration_hint()`)**
- At every `CALIBRATION_MILESTONE` (10) scans, calibration now runs *automatically*
  and applies to `.slopconfig.yaml` (if it exists and calibration is confident).
- Prints per-weight diff: `ldr: 0.40 -> 0.45` etc. for full transparency.
- Only applies when `result.status == "ok"` — `CONFIDENCE_GAP` and `no_change`
  safety gates prevent noisy or regressive updates.
- This closes the "The more you use it, the smarter it becomes" loop end-to-end;
  no manual `--self-calibrate` / `--apply-calibration` required.

**P2 — Git commit context as noise filter (`history.py` + `cli.py` + `self_calibrator.py`)**
- `_get_git_context()` in `cli.py`: captures `git rev-parse --short HEAD` and
  `git branch --show-current` once per run (3 s timeout, graceful `None` fallback).
- `history.py record()` accepts `git_commit` and `git_branch` kwargs and stores them.
- `self_calibrator.py _load_history()` now SELECTs `git_commit` and includes it in
  the returned dict.
- `_classify_run_pair()` uses git context as a noise signal:
  - **improvement filter**: same commit + score drop → measurement noise, skip.
  - **FP candidate filter**: different commits + stable hash → ambiguous signal, skip.
  - When `git_commit` is `NULL` (non-git projects), original heuristic applies unchanged.
- Result: fewer but higher-fidelity labeled events → more reliable calibration signal.

**P3 — Per-class minimum thresholds (`self_calibrator.py`)**
- `MIN_EVENTS = 20` replaced by `MIN_IMPROVEMENTS = 5` / `MIN_FP_CANDIDATES = 5`.
- `CALIBRATION_MILESTONE = MIN_IMPROVEMENTS + MIN_FP_CANDIDATES` (= 10).
- `calibrate()` checks each class independently: both must meet their floor before
  grid search runs. Prevents class-imbalanced calibration.
- 4D model's continuous `tiebreak` signal makes 5+5 statistically sufficient
  (where 3D binary rates required 10+10).
- `--min-history` CLI arg: default changed from 20 → 5 (per-class floor).
- `cli.py` import updated: `MIN_EVENTS` → `CALIBRATION_MILESTONE`.

### Fixed

- `self_calibrator.py calibrate()`: default `min_events` changed from `CALIBRATION_MILESTONE` (10)
  to `MIN_IMPROVEMENTS` (5); old default caused `max(10, MIN_IMPROVEMENTS=5) = 10` per-class floor,
  defeating the 5+5 design intent. Now correctly yields `max(5, 5) = 5` per class.
- `cli.py _run_self_calibration()`: `getattr(args, "min_history", 20)` default corrected to 5.

---

## [3.2.0] - 2026-04-11

### Added

**`ml/self_calibrator.py` — F1: 4D calibration (purity dimension)**
- `CalibrationEvent` and `WeightCandidate` now carry a `purity` weight dimension.
- `_recompute_deficit()` computes `purity_score = exp(-0.5 * n_critical_patterns)`:
  1.0 when no critical patterns, decays toward 0 as critical patterns accumulate.
- `_grid_search()` extended from 3D to 4D simplex: three nested loops (i, j, p),
  k = GRID_STEP − i − j − p; constraints keep each weight in [MIN_W, MAX_W].
- `apply_to_config()` now writes all four keys: `ldr`, `inflation`, `ddc`, `purity`.
- `CalibrationResult.optimal_weights` now includes a `"purity"` key.
- Backward compatible: old `history.db` rows default `n_critical_patterns = 0`
  → `purity_score = 1.0` → no change to deficit from old records.

**`ml/self_calibrator.py` — internal refactor: event extraction decomposed**
- `_extract_events()` split into three focused helpers:
  - `_group_runs_by_file(rows)` — groups + sorts rows by file and timestamp
  - `_classify_consecutive_runs(file_path, runs, seen_fp_files)` — per-file loop
  - `_classify_run_pair(file_path, r_now, r_next, drop, seen_fp_files)` — single pair
- Reduces nesting depth (depth=4 → depth=3), CC (11 → 3 per function), and
  lines per function (54 → 10 each). No behaviour change.

**`history.py` — F1 schema: `n_critical_patterns` column**
- `_SCHEMA_V2` includes `n_critical_patterns INTEGER NOT NULL DEFAULT 0`.
- `_migrate()` adds the column when upgrading from schema v1.
- `HistoryEntry` dataclass gains `n_critical_patterns: int = 0`.
- `record()` computes the count from `pattern_issues` (CRITICAL severity only).
- `_insert()` writes the value in the 12-column INSERT.
- `count_total_records() -> int` method added for auto-trigger hint.

**`cli.py` + `config.py` — F2: `--init` bootstrap**
- `slop-detector --init [path]` generates a fully documented `.slopconfig.yaml`
  in the target project root (or `.` by default).
- Project type auto-detected (python / javascript / go) from `package.json` / `go.mod`.
- `.gitignore` entry injected automatically with an explanatory security comment.
- `--force-init` flag overwrites an existing `.slopconfig.yaml`.
- `generate_slopconfig_template(project_type)` added to `config.py`.

**`cli.py` — F3: auto-trigger calibration hint**
- After every run that records history, `_check_calibration_hint()` fires when
  total records cross a MIN_EVENTS milestone (every 20 records).
- Output: `[*] Calibration available (N events). Run --self-calibrate to optimize weights.`
- Closes the self-calibration loop: `--init` → scan (auto-log) → hint → `--self-calibrate` → `--apply-calibration`.

**`README.md` — F4: Security Considerations section**
- Documents what `.slopconfig.yaml` contains (domain overrides = codebase weakness map)
  and why it should default to `.gitignore` for private projects.
- Documents `history.db` location (`~/.slop-detector/`) and its safety properties.
- Navigation bar updated; scoring section reflects all 4 calibrated dimensions.

### Changed

**`.slopconfig.yaml` — purity weight added + ML calibrator overrides**
- `weights:` block now includes `purity: 0.10` (4D calibration, v3.2.0+).
- `nested_complexity.domain_overrides` adds `_grid_search` (depth=6, cc=10):
  4D grid search requires n-1 nested loops by mathematical necessity.
- `god_function.domain_overrides` adds `calibrate` (lines=100) and
  `apply_to_config` (lines=70): orchestrator and YAML comment-preserving updater
  patterns are inherently multi-step.
- Self-scan result: **44/44 files CLEAN** (was 42/43 before this patch).

### Fixed

**`cli.py` — P6: `--min-history` default / fallback drift (doc drift)**
- `--min-history` argparser default was hardcoded `10`; fallback in `_run_self_calibration`
  also used `10`. Both now sync to `MIN_EVENTS = 20` from `self_calibrator.py`.
- Impact: without this fix, `slop-detector --self-calibrate` (no `--min-history` flag)
  would trigger calibration with only 10 events — contradicting the documented threshold
  and reducing statistical reliability of the result.
- Fix: `default=20` in `add_argument`, `getattr(args, "min_history", 20)` in runner.

---

## [3.1.3] - 2026-04-11

### Fixed

**`ml/self_calibrator.py` — P1: `apply_to_config` comment preservation**
- Replaced `yaml.safe_load` + `yaml.dump` full-file rewrite with a targeted
  regex in-place approach: only the numeric values on the `ldr:`, `inflation:`,
  `ddc:` lines are rewritten. All comments, `domain_overrides`, `ignore` patterns,
  and every other key are left untouched.
- Handles three edge cases: all keys present (common), some keys missing (insert
  under existing `weights:` block), no `weights:` block (append one).
- Eliminates the risk of losing annotated `.slopconfig.yaml` governance docs on
  `--apply-calibration`.

**`ml/self_calibrator.py` — P2: FP candidate deduplication**
- `_extract_events()` previously emitted one `fp_candidate` per consecutive run
  pair per file. A file unchanged across 50 runs generated 49 fp_candidates,
  heavily biasing the FP pool and causing the calibrator to recommend inflated
  `w_ddc` values.
- Fix: introduced `seen_fp_files` set — each file now contributes at most one
  `fp_candidate` event regardless of how many stable consecutive runs it has.

**`ml/self_calibrator.py` — P4: MIN_EVENTS raised from 10 → 20**
- At 10 events, a binary fp_rate on 3 FP candidates has only 4 possible values
  (0.0 / 0.33 / 0.67 / 1.0), making grid-search rankings statistically unreliable.
- Raised to 20 events for minimum viable calibration signal.

**`README.md` — P3: weight drift correction**
- Scoring Model section showed `ddc=0.20`; actual default in `config.py` and
  `.slopconfig.yaml` is `ddc=0.30`. Corrected.
- Added explicit note that `purity=0.10` is a fixed coefficient, not calibrated.

### Security

**`.gitignore` — P5: slop-detector runtime artifact exclusion**
- Added `.slop-detector/` to cover any local cache directories created by
  workflow variants. Documents that `.slopconfig.yaml` is intentionally committed
  in this project (open-source governance transparency) while explaining that
  private projects should exclude it via `--init` (coming in v3.2.0).

---

## [3.1.2] - 2026-04-11

### Fixed

**`ml/data_collector.py` — structural refactor + debug output**
- Extracted two inner counting loops in `from_analysis()` as static helpers:
  `_count_severities(issues)` and `_count_cross_lang(issues)`.
  Reduces `from_analysis` from 75 lines / depth=7 to ~30 lines / depth=3.
- `print(f"[!] Failed ...")` error handlers replaced with `logger.warning(...)`.
  Module-level `logger = logging.getLogger(__name__)` added.
  `save_dataset()` progress prints marked `# noqa: T201` (intentional CLI output).

**`.slopconfig.yaml` — domain overrides gap fill**
- Added `nested_complexity` overrides for functions not previously covered:
  `_analyze_function`, `_detect_unused_imports`, `_count_implementation_lines`,
  `_count_module_implementation_lines`, `analyze`.
- Added `god_function` overrides for the same functions, plus ML pipeline:
  `run`, `run_on_real_data`, `_train_from_samples`, `_build_dataset`, `_extract_features`.
- Removed duplicate `god_function` block introduced by incremental editing.
- Self-scan result: **43/43 files CLEAN** (was 4 suspicious before this patch).

---

## [3.1.1] - 2026-04-08

### Fixed

**Clone Detection visibility**
- `function_clone_cluster` results were only visible in the Issues section;
  Core Metrics table showed no duplication signal (reported via community issue).
- Fix: added "Clone Detection:" row to the Core Metrics table.
  CRITICAL/HIGH severity shown when `function_clone_cluster` fires; `PASS` otherwise.
  No model changes — reads from existing `pattern_issues` list.

**Table style unification (CLI UX)**
- Project-level output mixed three Rich table box styles
  (`SIMPLE`, `MINIMAL_DOUBLE_HEAD`, `ROUNDED`). All tables now use
  `box.ROUNDED` with `header_style="bold cyan"`.
- Jargon entries in File Analysis Notes column trimmed to first 3 terms
  + "+N more" — prevents column overflow on heavily-flagged files.
- File Analysis Status severity color extended to `critical_deficit` variant.

**VS Code extension (v3.1.1)**
- `extractJson()`: strips `[INFO]` log lines before `JSON.parse` — prevents
  parse failures when CLI emits log output alongside JSON.
- `recordHistory` setting now correctly passes `--no-history` to the CLI.
- Summary diagnostic message includes Clone Detection signal from `pattern_issues`.
- Status bar tooltip uses null-safe metric access and shows Clone PASS/CRITICAL.
- Workspace analysis: replaced single-line notification with a QuickPick list
  of deficit files sorted by score; clicking a file opens it in the editor.
- History Trends: formatted column table (Runs/Latest/Best/Worst/Trend)
  replaces raw JSON dump in Output panel.

**uv tooling**
- Added `.python-version` and `uv.lock` to `.gitignore`.

### Internal

**Pattern refactoring (self-inspection driven)**
- `placeholder.py`: extracted `_strip_docstring`, `_has_abstractmethod`,
  `_empty_container_repr`, `_is_placeholder_stmt` as module-level helpers.
  All `check_node` methods now delegate to helpers (8–15 lines each vs. 20–70).
  Self-scan deficit score: 70.3 → 43.7.
- `python_advanced.py`: added `_make_god_issue()` to `GodFunctionPattern`;
  added `_collect_numbered_vars()` to reduce nesting depth in
  `PlaceholderVariableNamingPattern`. Self-scan deficit score: 74.0 → 66.7.
- No behavior changes; all 188 tests pass.

---

## [3.1.0] - 2026-04-08

### Added

#### Mathematical model refinements — formula alignment and precision improvements

**`ml/self_calibrator.py` — `_recompute_deficit`: aligned to geometric mean**
- The calibrator's objective function now mirrors GQG exactly.
  First-generation calibrator used a weighted arithmetic mean; the scorer
  uses a weighted geometric mean. AM ≥ GM always — on files with uneven
  dimension profiles, this produced a ~5-7pt gap between what the calibrator
  optimized for and what the scorer computed. Weights were tuned against a
  simpler approximation of the target formula.
- Refinement: replaced `ldr*w + (1-inf)*w + ddc*w` with `exp(Σw_i*ln(v_i)/Σw_i)`.
  Purity excluded from calibrator (it depends on pattern count, not weights).

**`metrics/inflation.py` — complexity modifier baseline: cc=3 → cc=1**
- Previous formula: `max(1.0, 1.0 + (cc - 3.0) / 10.0)` produced modifier=1.0
  for cc=1,2,3 — the three most common complexity levels paid no complexity
  premium on jargon inflation. Minimum meaningful baseline is cc=1.
- Refinement: `max(1.0, 1.0 + (cc - 1.0) / 10.0)`. cc=2 now gets modifier=1.10.

**`core.py` — purity weight now configurable**
- `w_pur = 0.10` was hardcoded, invisible to the calibrator and not honored
  by `.slopconfig.yaml` `weights.purity` field despite being documented.
- Refinement: `w_pur = weights.get("purity", 0.10)`. Default unchanged;
  the config surface now matches the implementation.

#### New patterns — stub evasion and complexity fragmentation detection

**`return_constant_stub` (extended) — empty container stubs**
- `return {}`, `return []`, `return ()`, `return set()` now trigger
  `return_constant_stub` alongside existing `return True/False/"string"/0` detection.
- Same applies to `interface_only_class` placeholder check.

**`function_clone_cluster` (new) — DI2-based AST clone detection**
- Detects files where a large cluster of functions have near-identical AST
  node-type distributions (pairwise JSD < 0.05).
- Addresses the `complexity_hidden_in_helpers` adversarial evasion pattern:
  a god function split into N structurally identical one-liners evades all
  per-function gates (god_function, nested_complexity) but produces a measurable
  file-level signal.
- Thresholds: ≥ 6 clones → CRITICAL; ≥ 4 clones → HIGH.
- Algorithm: 30-dim AST histogram per function → pairwise JSD →
  BFS connected components.
- New module: `metrics/stub_density.py` — `_jsd()`, `_node_histogram()`,
  `_find_largest_clone_group()`, `calculate_stub_density()`.

**`placeholder_variable_naming` (new, v1.0) — naming pattern detection**
- Two sub-checks:
  1. High single-letter parameter count: ≥ 5 single-letter params (excluding
     `self`, `cls`, `_`) → HIGH. E.g. `def process(a, b, c, d, e, f, g)`.
  2. Sequential numbered variable pattern: ≥ 8 in sequence → HIGH;
     ≥ 4 → MEDIUM. E.g. `r1, r2, r3 ... r12`.
- Addresses `vocab_clean_meaningless` adversarial evasion: meaningful-vocabulary
  code with zero semantic content evades all existing pattern gates, but
  placeholder naming is structurally detectable.
- v1.0 design note: detects naming **style**, not semantic quality. Known false
  positive zone: math/science libraries using single-letter variable conventions.
  Configure with `domain_overrides` or `--config ignore` to suppress.

#### fhval — SPAR-Code subcommand (`fhval spar`)

New `spar` subcommand in `fhval` (flamehaven-validator) providing a
3-layer adversarial regression loop for the scoring model:

- **Layer A** (ground truth anchors): 5 known code patterns with expected
  deficit ranges. Any deviation = scoring model regression.
  - `clean_trivial`: deficit ≤ 15 (regression guard)
  - `extreme_jargon`: deficit ≥ 40 (regression guard)
  - `stub_class_8_methods`: deficit ≥ 30 (was ANOMALY in v3.0.x)
  - `fragmented_god_function`: deficit ≥ 10 (was ANOMALY in v3.0.x)
  - `vocab_clean_meaningless`: deficit ≥ 8 (was ANOMALY in v3.0.x)
- **Layer B** (peer challenges): 4 documented architectural limitations
  with severity classification.
- **Layer C** (existence probes): 4 probes testing whether each metric
  measures what it claims (LDR genuineness, inflation blindspot, DDC
  annotation gap, calibrator consistency).

SPAR score progression: **55 → 85 PASS** after v3.1.0 refinements.

### Changed

- `patterns/__init__.py`: registered `FunctionClonePattern`,
  `PlaceholderVariableNamingPattern`.

### Notes

- All 188 tests pass. No public API changes.
- `vocab_clean_meaningless` SPAR check remains CONSISTENT via naming pattern
  detection (v1.0). The deeper semantic gap (arithmetic with no meaning) is
  documented in SPAR Layer C as a known scope limitation of static analysis.

---

## [3.0.3] - 2026-04-08

### Changed

#### Structural debt reduction — top-3 deficit files refactored (self-eating-own-dog-food)

Self-scan before: avg_deficit=23.57, 15 deficit files, status=suspicious
Self-scan after:  avg_deficit=20.33, 12 deficit files, status=**clean**

**`analysis/cross_file.py`** — deficit 70.3 → 28.7 (critical_deficit → clean)
- Extracted `_hash_function_body(func_node)` from `_extract_functions` — removes 4-deep nesting
- Rewrote `_extract_imports` using early-continue; removed single-value `for ext in (".py",)` loop
- Promoted nested `dfs()` closure to `_dfs(self, ...)` private method (was triggering nested_complexity as a closure inside `_detect_cycles`)
- Extracted `_build_exact_duplicate_pairs(hash_index)` from `_detect_duplicates` — separates hash indexing from pair enumeration

**`ci_gate.py`** — deficit 69.3 → 22.3 (inflated_signal → clean)
- Extracted `_classify_files(result)` — removes file-classification loop from `_evaluate_project`
- Added `_verdict_soft/hard/quarantine()` helpers — replaces 87-line if/elif/else mode dispatch with a dict-dispatch pattern; reduces `_evaluate_project` to ~20 lines
- Extracted `_evaluate_file_quarantine(result, verdict)` — removes nested QUARANTINE branch from `_evaluate_file`
- Extracted `_has_uncovered_production_claims(ctx_jargon)` — flattens the 4-deep loop in `_check_claims_evidence`
- Replaced `for file_result in result.file_results: if ...: break` with `next()` in `_update_quarantine`
- Moved production-claim strings to `_PRODUCTION_CLAIMS` class constant (was re-declared inline)

**`cli.py`** — deficit 68.4 → 20.9 (inflated_signal → clean)
- Extracted `_categorize_pattern(pattern) → str` — removes 4-branch if/elif from `list_patterns`
- Extracted `_print_pattern_category(category, patterns)` — removes triple-nested print loop
- Extracted `_file_has_production_claims(f_res)` — removes 4-deep evidence-detail loop from `_collect_test_evidence_stats`; moved shared production-claim set to `_PRODUCTION_CLAIMS_CLI` module constant
- Extracted `_write_json_output(args, result)` — removes `if args.output:` nesting inside `if args.json:`
- Extracted `_route_file_output(out, result, rich_ok)` — separates format routing from `_handle_output` dispatcher
- Extracted `_run_analysis_phase(args, detector)` — removes inner `if args.project:` branch from `main`'s try block
- Extracted `_text_file_lines(fr)` — removes 4-deep jargon-detail loop from `_text_project_section`; converts inner for-with-if to list comprehension

**`.slopconfig.yaml`** — Rule-0 false-positive prevention
- Added explicit `# RULE-0 NOTE` block documenting that `tests/corpus/` and `__init__.py` are intentional slop fixtures and packaging boilerplate respectively
- Documents correct invocation: `--config .slopconfig.yaml` is required when running SIDRCE or slop-detector from project root

All 188 tests pass. No public API changes.

---

## [3.0.2] - 2026-03-15

### Fixed

#### P0 — PhantomImportPattern: context-aware 3-tier import classification

**Project package auto-discovery** (`_find_project_root`, `_discover_project_packages`)
- Walks up to 12 directory levels to locate `pyproject.toml`, `setup.py`, `setup.cfg`, or `.git`.
- Scans the found root for internal project packages: `src/` layout, flat layout, and
  `[tool.setuptools.packages.find] where` directive.
- Parses `[project.dependencies]` and `[project.optional-dependencies]` to extract declared
  package names, stripping vendor prefixes (e.g. `vendor_toolkit` → `toolkit`).
- Results cached per-process (`_PROJECT_PACKAGES_CACHE`) — zero repeated I/O within a run.

**Import guard detection** (`_collect_import_guard_lines`, `_IMPORT_GUARD_EXC_NAMES`)
- AST walk of every `ast.Try` node in the file; collects line numbers of `import`/`from`
  statements inside `try` bodies whose `except` handlers catch any of:
  `ImportError`, `ModuleNotFoundError`, `Exception`, `BaseException`.
- Prevents false positives on broad-guard patterns (`except Exception:`) used in API adapter
  modules and framework bridges.

**3-tier classification** (`_make_issue`)

| Tier | Condition | Severity | Message |
|---|---|---|---|
| Internal | Module is part of current project | (skip) | — |
| Guarded | Import inside `try/except ImportError` block | MEDIUM | "Undeclared optional dependency" |
| Hard | Unresolvable, no guard | CRITICAL | "Phantom import" |

Result: eliminates the cascade where 252 project-internal phantom hits drove `DDC → 0`,
`GQG → ln(1e-4)`, and `deficit_score → 100` for every file in a src-layout project.

---

#### P1 — LDR: packaging `__init__.py` no longer collapses GQG

- `ldr.calculate()` now detects empty (content-free) `__init__.py` files before computing the
  ratio. Empty packaging init → `ldr_score=1.0`, `grade="N/A"`, `is_packaging_init=True`.
- Prevents `total_lines=0` → `ldr_score=0.0` → `GQG → ln(1e-4)` cascade on standard
  `src/<pkg>/__init__.py` files.
- `LDRResult` model: new `is_packaging_init: bool = False` field, serialized via `to_dict()`.

---

#### P2 — GodFunctionPattern: length-only paths demoted to LOW

Previously any function exceeding `lines_threshold` OR `complexity_threshold` was flagged HIGH.
This produced false positives on verbose-but-simple domain code: physics constant tables,
routing dispatch blocks, and rule interpreters with low cyclomatic complexity.

New severity routing:

| Condition | Severity |
|---|---|
| `cc > complexity_threshold` (regardless of length) | HIGH |
| `lines > lines_threshold` AND `cc > complexity_threshold` | HIGH |
| `lines > lines_threshold` AND `cc <= 5` | LOW |

---

#### P3 — Placeholder pattern precision

**`NotImplementedPattern`** — skip `@abstractmethod`
- `raise NotImplementedError` inside an `@abstractmethod`-decorated method is the correct
  Python ABC pattern, not a placeholder. Added the same decorator check already present in
  `PassPlaceholderPattern`.

**`EmptyExceptPattern`** — rewritten as 3-tier

| Handler | Severity | Message |
|---|---|---|
| Bare `except: pass` | CRITICAL | "Bare 'except: pass' swallows all exceptions including SystemExit" |
| `except (ImportError\|ModuleNotFoundError): pass` | LOW | "optional dependency guard; verify this is intentional" |
| `except SomeType: pass` | MEDIUM | "silently discards the exception" |

**`InterfaceOnlyClassPattern`** — `return self`/`return cls` counted as placeholder
- Method-chaining stubs (`return self`) provide no meaningful domain value in an otherwise
  unimplemented class. Now counted toward the placeholder threshold.

---

### Validation

- Applied to a private src-layout codebase (83 files, 11 optional deps):
  - Before: 252 CRITICAL phantom imports, deficit_score=100 on all files, status=`critical_deficit`
  - After: 0 CRITICAL phantom imports, 11 MEDIUM (correctly classified optional deps),
    deficit_score avg ~18.1, status=`clean`
- 188 tests pass; ruff + mypy clean.

---

## [3.0.1] - 2026-03-10

### Added

**D4 — ReturnConstantStubPattern** (`return_constant_stub`, HIGH)
- New pattern detecting functions whose entire body (excluding docstring) is a single
  `return <constant>` statement (`return 42`, `return True`, `return "ok"`, etc.).
- Targets the `ldr_gaming` / `stub_with_real_structure` adversarial evasion:
  dense one-liner stubs score high on LDR but carry zero semantic value.
- Excluded: dunder methods (`__len__`, `__bool__`, `__hash__`, ...) which legitimately
  return constants; `@abstractmethod` decorated functions; `return None` (already covered
  by `ReturnNonePlaceholderPattern`).
- `InterfaceOnlyClassPattern` updated to also count `return <constant>` methods as placeholders.

**D2 — Configurable god_function thresholds with domain_overrides**
- `GodFunctionPattern` now accepts `complexity_threshold`, `lines_threshold`, and
  `domain_overrides` constructor arguments.
- Thresholds configurable per-project via `.slopconfig.yaml`:
  ```yaml
  patterns:
    god_function:
      complexity_threshold: 10    # default
      lines_threshold: 50         # default
      domain_overrides:
        - function_pattern: "evaluate"    # fnmatch wildcard supported
          complexity_threshold: 80
          lines_threshold: 300
  ```
- `function_pattern` uses `fnmatch` — supports `evaluate`, `validate_*`, `check_?`, etc.
  First matching override wins. Falls back to global thresholds if no match.
- `Config.get_god_function_config()` added; `core.py` passes it to `get_all_patterns()`.
- Rationale: clinical governance engines, rule interpreters, and safety systems have
  inherent domain complexity that is not accidental. A single config entry suppresses
  false positives without disabling the pattern globally.

### Fixed

- `get_all_patterns()` now accepts optional `god_function_config` dict — no breaking change,
  default behavior (cc=10, lines=50, no overrides) is identical to v3.0.0.

---

## [3.0.0] - 2026-03-09

### Added

#### CQMS Level 2 — Code Quality Metric Space (Mathematical Foundation)

**DCF (Distributional Code Fingerprint)**
- `_compute_dcf(tree)` module-level function: `P(node_type | file) = count(node_type) / total_nodes`.
  Genuine probability distribution over AST node types; values in [0,1], sum to 1.
- `FileAnalysis.dcf: Dict[str, float]` — stores the DCF for each analyzed file.
- `analyze_file()` and `analyze_code_string()` now compute and attach DCF (reuses already-parsed AST).

**GQG (Geometric Quality Gate)**
- `_calculate_slop_status` now uses weighted geometric mean (GQG) instead of arithmetic mean.
- Formula: `Omega = exp(sum(w_i * ln(max(1e-4, v_i))) / sum(w_i))`
- AND-gate property: any dimension collapsing to 0 drives Omega to 0; no compensation.
- Dimensions: ldr (w=config), inflation_q (w=config), ddc (w=config), purity (w=0.10 fixed).
- Purity: `exp(-0.5 * n_critical_patterns)` — exponential penalty for CRITICAL-severity patterns.

**MST H0 VR Structural Coherence**
- `_js_divergence(p, q)` — Jensen-Shannon divergence in [0,1] (log-base-e, normalized).
- `_compute_coherence_vr(file_dcfs)` — MST H0 persistence coherence over file DCFs.
  `coherence = 1 - max_mst_edge` where max_mst_edge = longest edge in Prim's MST of
  pairwise sqrt-JSD distances. Epsilon-free; equivalent to max H0 persistence in
  the Vietoris-Rips filtration.
- `analyze_project()` now collects `file_dcfs` and computes structural coherence when >= 2 files.
- `ProjectAnalysis.structural_coherence: float` — 1.0 = all files structurally uniform.
- `ProjectAnalysis.coherence_level: str` — "vr_structural" when computed, "none" otherwise.

**Gate comment fix**
- `gate/slop_gate.py`: `_normalize_jsd()` now documents that the `jsd` key is not
  information-theoretic JSD. Key name preserved for SNP contract backward compatibility.
  True DCF-JSD is available via `FileAnalysis.dcf` (v3.0+).

### Changed
- `_calculate_slop_status`: arithmetic mean replaced with GQG (breaking: scoring values change).
- `DEPENDENCY_NOISE` override now guarded by `not critical_patterns and inflation <= 1.0`
  to prevent mislabeling multi-cause failures as dependency noise under GQG.

---

## [2.9.3] - 2026-03-09

### Added

#### Self-Calibration Engine — `--self-calibrate`
- New `src/slop_detector/ml/self_calibrator.py` — adaptive weight optimizer.
- Labels derived from **user behaviour**, not formula outputs (breaks tautology):
  - `improvement_event`: deficit > 25 in run[i], dropped > 10 in run[i+1] → user fixed it
  - `fp_candidate`: deficit > 25, same file_hash in next run, no change → user ignored it
- Grid search over weight simplex `{w_ldr + w_inflation + w_ddc = 1.0, wi ∈ [0.10, 0.65]}`
  at 0.05 resolution (no new dependencies — pure stdlib + yaml).
- Continuous tiebreaker (self-calibration meta-learning pattern): when candidates tie on binary FN+FP rate,
  secondary sort by `avg_fp_deficit − avg_tp_margin` breaks the tie.
- Copilot Guardian-style confidence gap: if gap between #1 and #2 < 0.10, reports
  `insufficient_data` rather than applying a weakly-supported calibration.
- `--apply-calibration [CONFIG]`: writes optimal weights to `.slopconfig.yaml` (default)
  only when `status == ok`.
- `--min-history N`: override minimum event threshold (default: 10).
- CLI output: 3-panel Rich layout (status, event counts, weight delta table with ± colors).

**First live run on Flamehaven history.db (180 unique files, 62 improvements, 176 FP candidates):**
| | Current | Optimal |
|---|---|---|
| ldr | 0.40 | 0.10 |
| inflation | 0.30 | 0.25 |
| ddc | 0.30 | 0.65 |
| combined error | 1.1069 | 0.9985 |
| confidence gap | — | **0.1088** |

Interpretation: high FN rate (91.9%) against metric-only recomputed deficits indicates
pattern penalties dominate this codebase's scoring. Weight calibration operates on the
metric component only; pattern-driven deficits are orthogonal and unaffected.

---

## [2.9.2] - 2026-03-09

### Fixed

#### Rich 3-Panel Single-File UI — Reconnected Missing Feature
- `_render_rich_single_file` was rendering a single `box.DOUBLE` panel containing
  raw key-value text — inconsistent with the documented 3-panel layout described
  in README and shown in interface screenshots.
- Reconnected the intended design:
  - **Panel 1** (`box.ROUNDED`): File path, status badge, deficit score — right-aligned.
  - **Panel 2** (`box.ROUNDED`): LDR / ICR / DDC / Justification Ratio / ML Prediction
    with per-row color coding (red/yellow/green).
  - **Panel 3** (`box.ROUNDED`): Review questions with inline severity badges
    (`[CRITICAL]` red, `[WARNING]` yellow, `[INFO]` blue).
- Header banner unified to `box.ROUNDED` to match panel chrome.
- Helpers added: `_build_header_table`, `_build_metrics_table`, `_build_questions_panel`.
- Single-file text-report path (`_build_single_file_content`) preserved unchanged.

---

## [2.9.1] - 2026-03-08

### Changed

#### Self-Inspection Patch — cli.py God Function Decomposition
- `print_rich_report()` split into six focused helpers:
  `_build_rich_summary_tables`, `_build_rich_files_table`,
  `_render_rich_project`, `_build_single_file_content`,
  `_append_pattern_issues_rich`, `_render_rich_single_file`.
  Each is now ≤ 40 logic lines.
- `main()` extracted to `_build_arg_parser()`, `_evaluate_ci_gate()`,
  `_run_optional_features()`. Complexity reduced from 25 → 14.
- `_handle_output()` refactored with `_write_file()` helper; nesting depth
  reduced from 5 → 3.
- `generate_markdown_report()` split into `_md_summary_section()`,
  `_md_test_evidence_section()`, `_md_findings_section()`.
- `generate_text_report()` split into `_text_project_section()` and
  `_text_single_file_section()`.

#### DDC False-Positive Fix — registry.py and question_generator.py
- Both files had `DDC = 0.00` because `BasePattern` / `FileAnalysis` were
  imported only for type annotations, which `UsageCollector` correctly skips.
- Fix: annotation-only project imports moved under `if TYPE_CHECKING:` guard.
  DDC now correctly classifies them as type-checking imports (excluded from
  usage ratio), resolving the false positive without changing runtime behavior.
- `registry.py`: added `from __future__ import annotations`, replaced eager
  `global _global_registry` lazy-init pattern with module-level eager
  initialization (eliminates `global` statement, DDC HIGH flag).
- `question_generator.py`: restored `from __future__ import annotations`,
  converted Python 3.10+ union syntax (`int | None`, `str | None`,
  `list[Q]`, `dict[...]`) to `Optional[int]`, `Optional[str]`,
  `List[Q]`, `Dict[...]` for Python 3.8 compatibility.

### Fixed
- Self-inspection result (dogfooding on own `src/`):
  - `deficit_files`: 3 → **0** (cli.py 53.5→29.1, registry.py 39.5→clean,
    question_generator.py 30.0→clean)
  - `avg_deficit_score`: 11.65 → **9.57**
  - `weighted_deficit_score`: 15.88 → **12.42**
  - `overall_status`: clean (unchanged)
- 188 tests pass; ruff + mypy clean.

---

## [2.9.0] - 2026-03-08

### Added

#### PhantomImportPattern — Hallucinated Package Detection (CRITICAL)
- New pattern `phantom_import` detects imports referencing packages that do not exist
  in the current environment: not in stdlib, built-in C extensions, or installed distributions.
- Resolution index built once per process from three sources:
  1. `sys.builtin_module_names` — C extension modules
  2. `sys.stdlib_module_names` — standard library (Python 3.10+)
  3. `importlib.metadata.packages_distributions()` — pip-installed packages
- `importlib.util.find_spec` fallback covers namespace packages and editable installs.
- Relative imports (`from . import X`) excluded — local project structure is environment-dependent.
- Severity: **CRITICAL**, Axis: **QUALITY**, ID: `phantom_import`
- Errs toward False Negative on resolution errors to avoid false positives.

#### History Auto-Tracking (v2.9.0)
- Every CLI run automatically records results to `~/.slop-detector/history.db` (SQLite).
- Schema: `deficit_score`, `ldr_score`, `inflation_score`, `ddc_usage_ratio`,
  `pattern_count`, `grade`, `git_commit`, `git_branch`, `file_hash` (SHA256 prefix).
- Auto-migration on first run — safe `ALTER TABLE` for schema evolution.
- New CLI flags:
  - `--show-history` — per-file trend table (timestamp, deficit, LDR, patterns, grade)
  - `--history-trends` — project-wide daily aggregates for last 7 days
  - `--export-history <path>` — full JSONL export for ML training pipeline
  - `--no-history` — opt-out from recording this run
- Trend analysis: direction indicator (improved / degraded / stable) + delta across N runs.
- `export_jsonl()` produces training-ready JSONL for `DatasetLoader.load_jsonl()`.

#### Real Training Data Pipeline (`[ml-data]` extra)
- `MLPipeline.run_on_real_data()`: loads CodeSearchNet / the-stack / custom JSONL,
  applies self-supervised labelling (`deficit_score >= 30 → slop`), trains classifier.
- `DatasetLoader`: `load_codesearchnet()`, `load_stack()`, `load_jsonl()`.
- New extra: `pip install "ai-slop-detector[ml-data]"` (scikit-learn + numpy + datasets>=2.9.0).
- `datasets` added to `full` extra and mypy ignore list.

#### Core Identity Reframe
- README primary statement updated to reflect the project's ontology:
  *"Catches the slop that AI produces — before it reaches production."*
  Authorship (human / Claude / Cursor / custom agent) is irrelevant; the code speaks for itself.

### Changed
- `history.py` fully rewritten: `bcr_score` → `inflation_score` (v2.8.0 alignment),
  `pattern_count` added, global DB path `~/.slop-detector/history.db`,
  `export_jsonl()` replaces `export_history()`.
- `RandomForestClassifier` now trained with `class_weight="balanced"` to handle
  real-data class imbalance (~4% slop rate in public datasets).
- `load_codesearchnet()`: removed deprecated `trust_remote_code=True` (datasets>=4.x).
- `pyproject.toml` version: `2.8.0` → `2.9.0`.

### Fixed
- `--show-history` resolves relative paths to absolute before DB lookup.

---

## [2.8.0] - 2026-03-07

### Added

#### Python Advanced Pattern Detectors (AST-based)
- **`god_function`** (HIGH): flags functions where `logic_lines > 50` OR
  `cyclomatic_complexity > 10`. Complexity computed as
  `1 + count(If, For, While, ExceptHandler, With, BoolOp)`.
- **`dead_code`** (MEDIUM): detects statements after terminal nodes
  (`return`, `raise`, `break`, `continue`) in any block, including `orelse`,
  `finalbody`, and exception handler bodies.
- **`deep_nesting`** (HIGH): detects control-flow nesting depth > 4.
  Depth is computed recursively over `If/For/While/With/Try` bodies.
- New file: `src/slop_detector/patterns/python_advanced.py`
- `patterns/__init__.py` registers all three via `get_all_patterns()`

#### JS/TS Tree-Sitter Analysis (`[js]` extra)
- Full AST-based analysis: cyclomatic complexity, god function, dead code,
  callback hell detection — replaces regex-based heuristics when tree-sitter
  is available
- `FunctionMetrics` dataclass: per-function complexity, max depth, is_god_function
- `JSFileAnalysis` extended with: `function_metrics`, `max_complexity`,
  `god_function_count`, `dead_code_count`, `ast_mode`
- Graceful fallback to regex when `tree-sitter` is not installed

#### ML Secondary Signal (`[ml]` extra)
- `MLScore` dataclass: `slop_probability`, `confidence`, `model_type`,
  `agreement`, `features_used`
- `MLScorer.from_model(path)` — returns `None` silently on missing model
  or missing scikit-learn; zero import overhead without the extra installed
- `FileAnalysis.ml_score` field (v2.8.0, `Any = None`)
- `SlopDetector.__init__` accepts optional `model_path: Path` parameter
- `MLScore.label` property: `"slop"` (>= 0.70), `"uncertain"` (>= 0.40),
  `"clean"` (< 0.40)
- Agreement: `(deficit_score >= 30) == (slop_probability >= 0.40)`
- New file: `src/slop_detector/ml/scorer.py`
- `MLScore`, `MLScorer` exported from `slop_detector.__init__`

#### CLI Improvements
- `print_rich_report()` single-file panel: Pattern Issues section (severity-
  sorted, top 10 + overflow count), Advanced summary (`N god-fn, N dead-code,
  N deep-nest`), ML Score section (probability, confidence, model_type,
  agreement) — shown only when model is present
- `list_patterns()` now includes "Python Advanced" category

#### VS Code Extension
- Summary diagnostic message includes ML score when `result.ml_score` present
- Status bar tooltip includes ML confidence and label
- New pattern IDs (`god_function`, `dead_code`, `deep_nesting`) automatically
  appear as diagnostics via existing generic `pattern_id` code handler

#### Documentation
- `docs/MATH_MODELS.md` — comprehensive mathematical specification of all
  scoring formulas, thresholds, SR9 aggregation, AST models, ML feature
  vector, and formula change history

#### Packaging
- New extras: `js`, `ml-full`, `full`
- `ml` extra no longer includes xgboost (moved to `ml-full`)
- `requires-python` raised from `>=3.8` to `>=3.9`

### Changed

#### Inflation Score Formula (ICR) — Breaking
- Complexity now **amplifies** jargon penalty (`max(1.0, 1+(cc-3)/10)`)
  instead of dividing it
- Formula: `min((jargon/logic_lines) * complexity_modifier * 10, 10.0)`
- A function with complexity=13 receives 2x penalty vs. complexity=3

#### Status Determination — Breaking
- Single monotonic axis on `deficit_score` replaces multi-branch logic
- `INFLATED_SIGNAL` threshold: `deficit_score >= 50`
- `SUSPICIOUS` threshold: `deficit_score >= 30`
- `CRITICAL_DEFICIT` threshold: `deficit_score >= 70`
- Two supplementary overrides: critical-pattern count and DDC ratio

#### Project LDR — SR9 Conservative Aggregation
- `project_ldr = 0.6 * min(file_ldrs) + 0.4 * mean(file_ldrs)`
- Worst file weighted 60% to prevent masking by majority of clean files

#### Jargon Justification — Function-Scoped
- Justification scope changed from file-level to per-function scope
- Scope includes decorator lines (`scope_start = min(decorator.lineno)`)
- One import no longer justifies jargon across the entire file

#### ML Feature Vector
- `bcr_score` renamed to `inflation_score`
- 3 new features added: `god_function_count`, `dead_code_count`,
  `deep_nesting_count`
- Total: 16 features (was 13)

#### `MLScore.to_dict()` — Python 3.14 Compatibility
- Explicit `bool()`, `float()`, `int()` casts for JSON serialization

---

## [2.7.0] - 2026-02-12

### Added - VS Code Extension v2.7.0
- **Docstring inflation diagnostics**: Line-level detection from `docstring_inflation.details[]` with severity mapping (critical -> Error, warning -> Warning)
- **Context jargon evidence diagnostics**: Flags unjustified claims from `context_jargon.evidence_details[]` where `is_justified === false`
- **Hallucinated dependency diagnostics**: Surfaces `hallucination_deps.hallucinated_deps[]` as Info-level diagnostics
- **Pattern fix suggestions**: Appends `suggestion` field to pattern issue messages when present
- **Lint-on-type debounce**: 1500ms debounce timer prevents excessive analysis during typing
- **LDR grade in status bar**: Tooltip now displays `LDR Grade: {grade}`

### Changed
- VS Code extension surfaces ~95% of CLI JSON output (up from ~40%)
- Version alignment: `pyproject.toml`, `__init__.py`, `package.json` all at 2.7.0

---

## [2.6.4] - 2026-02-08

### Fixed
- **run_scan ignore handling**: `run_scan.py` now applies configured ignore patterns before file analysis.
- **Fixture exclusion consistency**: Paths matched by config ignore rules (for example `tests/**`) are excluded from scanner input.
- **Scan/report alignment**: `run_scan.py` behavior now aligns with `SlopDetector.analyze_project()` path filtering.

### Changed
- **Pattern matching implementation**: Added normalized path matching with `fnmatch`, including compatibility handling for `**/` prefixes.

---

## [2.6.3] - 2026-01-16

### Added - Consent-Based Complexity (Phase 1)

**Core Feature**: Allow developers to explicitly whitelist intentional complexity, shifting responsibility from the tool to the sovereign developer.

#### @slop.ignore Decorator
- **New decorator**: `@slop.ignore(reason="...", rules=[...])` to mark functions as intentionally complex
- **Reason required**: All ignored functions must provide explanation
- **Selective rules**: Optionally ignore specific rules only (LDR, INFLATION, DDC, PLACEHOLDER)
- **AST detection**: Decorator detected at analysis time, not runtime
- **Filtered issues**: Pattern issues inside ignored functions are excluded from reports

#### Innovation Zone Exemptions
- **Playground directories**: `playground/`, `labs/`, `experiments/`, `prototypes/`, `sandbox/` now exempt from strict analysis
- **Configuration**: New `consent_complexity` section in `.slopconfig.yaml`
- **Report tracking**: Ignored functions logged in "Whitelisted Complexity" section

#### Usage Examples
```python
import slop

@slop.ignore(reason="Bitwise optimization for O(1) performance")
def fast_inverse_sqrt(number):
    # Complex but intentional implementation
    i = 0x5f3759df - (number >> 1)
    return i

@slop.ignore(reason="Domain algorithm", rules=["LDR"])
def complex_calculation():
    # Only LDR check ignored, other rules still apply
    ...
```

### Changed
- **Version alignment**: Unified version to 2.6.3 (was incorrectly showing 3.0.0)
- **FileAnalysis model**: Added `ignored_functions` field
- **Pattern detection**: Now filters issues from ignored function ranges

### Technical Details
- **New files**:
  - `src/slop_detector/decorators.py` (decorator implementation)
  - `tests/test_ignore_pattern.py` (10 test cases)
- **Modified files**:
  - `src/slop_detector/core.py` (+100 lines: AST detection, filtering)
  - `src/slop_detector/models.py` (+15 lines: IgnoredFunction dataclass)
  - `src/slop_detector/__init__.py` (exports)
  - `.slopconfig.example.yaml` (new sections)

### Philosophy
> "Rules should be the soil for the dream to grow, not the cage that kills it."

This release implements the "Dream-Saver Protocol" from SIDRCE_SLOP_EVOLUTION_PLAN.md, ensuring that innovation is not killed by overly strict enforcement.

---

## [2.6.2] - 2026-01-15

### Added - Integration Test Evidence Detection

**Thanks to [@OnlineProxy](https://onlineproxy.io/) for the critical feedback:** *"CI is green, but 0 integration tests"* — This release addresses exactly that gap.

#### Phase 1 + 2: Core Detection (v2.6.2-alpha)
- **Split test evidence**: `tests` → `tests_unit` + `tests_integration`
- **4-layer detection**:
  1. Path-based: `tests/integration/`, `e2e/`, `it/`
  2. File name: `test_integration_*.py`, `*_integration_test.py`
  3. Pytest markers: `@pytest.mark.integration`, `@pytest.mark.e2e`
  4. Runtime signals: `TestClient`, `testcontainers`, `docker-compose`
- **Enhanced EVIDENCE_REQUIREMENTS**:
  - `production-ready`: Now requires both `tests_unit` AND `tests_integration`
  - `enterprise-grade`: Now requires both test types
  - `scalable`: Now requires `tests_integration`
  - `fault-tolerant`: Now requires `tests_integration`
- **False positive prevention**: `_is_real_test_file()` excludes helper files

#### Phase 3: Report Output (v2.6.2-beta)
- **Markdown reports**: New "Test Evidence Summary" section
  - Table showing unit vs integration test breakdown
  - Warning when integration tests missing but production claims exist
- **Text reports**: Test statistics in project summary
- **Enhanced questions**: Human-readable evidence names
  - `tests_integration` → "integration tests"
  - Special note: "Integration tests are critical for production claims"

#### Phase 4: Configuration & CI Gate (v2.6.2-rc)
- **Configuration Extension**: `.slopconfig.yaml` support for integration test detection
  - Customizable dir/file patterns, pytest markers, runtime signals
  - Quality claims validation requirements (production_ready, enterprise_grade, scalable, fault_tolerant)
- **CI Gate Claim-Based Mode**: `--ci-claims-strict` flag
  - Fails build if production/enterprise/scalable/fault-tolerant claims lack integration tests
  - Integrates with existing soft/hard/quarantine modes

### Changed
- **Evidence tracking**: 14 types → 15 types (split tests into unit/integration)
- **Context-jargon coverage**: 74% → 95% (+21%)
- **Question readability**: Raw evidence names replaced with formatted versions

### Technical Details
- **Tests**: 170/170 passed (165 existing + 5 new)
- **Coverage**: 85% overall
- **New files**:
  - `tests/test_integration_evidence.py` (5 tests)
- **Modified files**:
  - `src/slop_detector/metrics/context_jargon.py` (+47 lines)
  - `src/slop_detector/cli.py` (+43 lines)
  - `src/slop_detector/question_generator.py` (+14 lines)
  - `README.md` (updated evidence list)

### Contributing
Special thanks to community feedback that drives these improvements. This release demonstrates responsive development based on real-world usage patterns.

---

## [2.6.1] - 2026-01-12

### Added
- **Configuration Sovereignty**: Externalized CATEGORY_MAP and INTENT_PATTERNS to `src/slop_detector/config/known_deps.yaml`
- **Question Generator Tests**: Comprehensive test suite with 8 test cases
- **VS Code Extension**: Synchronized to v2.6.1

### Changed
- **Hallucination Dependencies**: Refactored to load configuration dynamically from YAML
- **Test Coverage**: Increased from 43% to 85% (overall), question_generator.py: 11% → 88%

### Fixed
- **Import Issues**: Resolved test import conflicts
- **Documentation**: Updated all version references to 2.6.1
- **Date Consistency**: Unified all dates to 2026-01-12

### Technical Details
- **Tests**: 165/165 passed (100% pass rate)
- **Coverage**: 85% overall (target: 80%, achieved: +5%)
- **New Module Coverage**: 88-92% (all above 90% target)
  - context_jargon.py: 91%
  - docstring_inflation.py: 89%
  - question_generator.py: 88%
  - hallucination_deps.py: 92%

---

## [2.6.0] - 2026-01-12

### Added - 6 Killer Upgrades (Phase 2 Complete)

#### 1. Context-Based Jargon Detection
- **Evidence-based validation** for quality claims (production-ready, enterprise-grade, etc.)
- **14 evidence types**: error_handling, logging, tests, input_validation, config_management, monitoring, documentation, security, caching, async_support, retry_logic, design_patterns, advanced_algorithms, optimization
- **Justification ratio**: `justified_claims / total_claims`
- **Missing evidence reporting**: Specific feedback on what's lacking per claim
- Cross-validation of buzzwords against actual codebase artifacts

#### 2. Docstring Inflation Analysis
- **Ratio-based detection**: `docstring_lines / implementation_lines`
- **Severity levels**: CRITICAL (>=2.0x), WARNING (>=1.0x), INFO (>=0.5x)
- **Per-entity tracking**: Functions, classes, and modules analyzed separately
- **File-level aggregation**: Overall ratio and top 10 offenders
- Detects AI-generated documentation without substance

#### 3. Placeholder Pattern Catalog
- **5 new patterns added**:
  - `NotImplementedPattern` (HIGH) - Functions raising NotImplementedError
  - `EmptyExceptPattern` (CRITICAL) - Empty exception handlers
  - `ReturnNonePlaceholderPattern` (MEDIUM) - Functions only returning None
  - `InterfaceOnlyClassPattern` (MEDIUM) - Classes with 75%+ placeholder methods
  - `EllipsisPlaceholderPattern` (HIGH) - Ellipsis-only functions
- **Total: 14 placeholder patterns** across 4 severity tiers
- Integration with existing pattern detection system

#### 4. Hallucination Dependencies
- **12 purpose categories**: ML, Vision, HTTP, Database, Async, Data, Serialization, Testing, Logging, CLI, Cloud, Security
- **60+ libraries tracked** across categories
- **Category-level usage analysis**: Detects unused ML stack, HTTP libs, etc.
- **Intent inference**: "Why was this dependency added?"
- Per-library and per-category reporting

#### 5. Question Generation UX
- **Actionable review questions** instead of raw scores
- **3 severity levels**: Critical, Warning, Info
- **Context-aware phrasing**: Line numbers, specific evidence, intent
- Examples:
  - "Why import 'torch' for ML but never use it?"
  - "'production-ready' claim lacks: error_handling, logging, tests"
  - "Function has 15 lines of docstring, 2 lines of code"
- Integrated into CLI output with Rich formatting

#### 6. CI Gate 3-Tier Enforcement
- **Soft Mode**: PR comments only, never fails (informational)
- **Hard Mode**: Fail build on thresholds (strict enforcement)
- **Quarantine Mode**: Track repeat offenders, escalate after 3 violations
- **Configurable thresholds**: deficit_score, pattern counts, inflation, DDC
- **Persistent tracking**: `.slop_quarantine.json` database
- **GitHub Action examples** provided
- CLI flags: `--ci-mode`, `--ci-report`

### Changed
- **Improved exception handling**: Specific exceptions instead of broad catch
- **Added encoding specifications**: UTF-8 for all file I/O operations
- **Removed unused imports**: Cleaned up ci_gate.py, question_generator.py

### Fixed
- Broad exception catching in quarantine DB load/save
- Missing encoding in file operations
- Unused variable in pattern question generation

### Technical Details
- **Files added**: 7 (ci_gate.py, docstring_inflation.py, hallucination_deps.py, context_jargon.py + 3 test files)
- **Lines of code**: ~2,500 new lines
- **Test coverage**: 68% overall, 90%+ for new modules
- **Pylint score**: 9.30/10
- **All tests**: 58/58 passed

---

## [2.5.1] - 2026-01-10

### Fixed
- **Type Hint Detection**: Implemented proper `_is_in_annotation()` using NodeVisitor pattern for accurate import usage detection
- **API Compatibility**: Migrated `run_scan.py` to v2.x API (was using deprecated v1.x API)
- **Type Safety**: Enabled mypy type checking (removed `ignore_errors = true`)
- **Code Quality**: Removed dead code and unnecessary return statements

### Added
- **Comprehensive CLI Tests**: 58 test cases covering all CLI functionality (JSON, HTML, Markdown outputs)
- **Test Coverage**: Achieved 80% coverage on core modules (up from 26%)

### Changed
- **Coverage Measurement**: Focused on core modules (excluded enterprise features in beta)
- **Documentation**: Updated badges and status to reflect actual metrics
- **ASCII Safety**: Replaced emoji markers with ASCII equivalents in `run_scan.py`

### Includes all features from 2.5.0
- Polyglot architecture with LanguageAnalyzer interface
- Pattern refinement for anti-pattern detection
- Professional terminology (Deficit, Inflation, Jargon)
- Python-focused quality analysis

---

## [2.5.0] - 2026-01-09

### Added
- Re-architected `src/slop_detector/languages` with `LanguageAnalyzer` interface
- Robust `PythonAnalyzer` implementation
- Pattern-based detection system

### Changed
- Renamed metrics for clarity: Slop→Deficit, Hype→Inflation/Jargon
- Removed conflicting `slop_detector.py` from root

### Fixed
- Obfuscated regex patterns to prevent self-detection of TODO/FIXME tags

---

## [2.4.0] - 2026-05-15

### Added - REST API + Team Dashboard

#### REST API
- **FastAPI Server**: Production-ready REST API with OpenAPI docs
- **Endpoints**:
  - `POST /analyze/file`: Analyze single file with history tracking
  - `POST /analyze/project`: Full project analysis (async background tasks)
  - `GET /history/file/{path}`: Get file analysis history
  - `GET /trends/project`: Quality trends over time
  - `POST /webhook/github`: GitHub push event handler
  - `GET /status/project/{id}`: Real-time project status
- **Auto-documentation**: Swagger UI at `/docs`, ReDoc at `/redoc`
- **CORS Support**: Cross-origin requests for dashboard integration

#### Team Dashboard
- **Real-time Monitoring**: Auto-refresh every 30 seconds
- **Visualizations**: 
  - Overall quality score across all projects
  - Total files monitored
  - Critical issues count
  - 30-day quality trend chart (Chart.js)
- **Project List**: Quick overview with scores and grades
- **Alert System**: Recent warnings and critical issues
- **Dark Theme**: Developer-friendly UI with Tailwind-inspired design
- **ASCII-safe Icons**: Cross-platform compatible symbols

#### GitHub Integration
- **Webhook Handler**: Automatic analysis on push events
- **Changed Files Detection**: Only analyze modified/added files
- **Status Updates**: Post analysis results back to GitHub
- **Branch Filtering**: Configure which branches to monitor

#### CLI Enhancements
- **New Command**: `slop-api` to start REST API server
- **Server Config**: `--host`, `--port`, `--config` options
- **Background Mode**: Detached server execution

### Changed
- **Dependencies**: Added FastAPI, Uvicorn, Pydantic
- **Architecture**: Separated API layer from core logic
- **Data Models**: Pydantic models for request/response validation

### Technical Details
- **Performance**: Async/await for non-blocking operations
- **Scalability**: Background tasks for heavy operations
- **Security**: HMAC signature validation for webhooks (production)
- **Monitoring**: Health endpoint for uptime checks

---

## [2.3.0] - 2026-01-08

### Added - IDE Plugins + Historical Tracking

#### History Tracking System
- **HistoryTracker**: SQLite-based analysis history storage
- **Regression Detection**: Automatic detection when scores worsen
- **Trend Analysis**: Project-wide quality trends over time
- **File-level History**: Track individual file evolution
- **Export Capability**: Export history to JSON for external analysis

#### Git Integration
- **GitIntegration**: Extract commit/branch info automatically
- **Pre-commit Hook**: Automatic quality detection before commits
- **Staged Files Detection**: Only analyze files being committed
- **Fail on Regression**: Block commits with quality degradation

#### VS Code Extension (v2.3.0)
- **Real-time Linting**: Analyze on save or while typing
- **Inline Diagnostics**: Show warnings/errors directly in editor
- **Status Bar Integration**: Quick quality overview
- **Commands**:
  - Analyze Current File
  - Analyze Workspace
  - Show File History
  - Install Git Pre-Commit Hook
- **Configuration**: Customizable thresholds, auto-lint settings
- **Multi-language**: Python, JavaScript, TypeScript support

#### CLI Enhancements
- `--record-history`: Store analysis results in history DB
- `--show-history`: Display file analysis history
- `--fail-on regression`: Exit with error on quality degradation
- `--install-git-hook`: Setup pre-commit hook automatically

### Changed
- History database stored in `.slop_history.db` by default
- CLI now supports history-aware operations
- Improved error messages for missing dependencies

### Fixed
- Git repository detection on Windows
- File hash calculation for large files
- Thread-safety for concurrent history writes

---

## [2.2.0] - 2026-01-08

### Added - ML Detection + JavaScript/TypeScript Support

#### Machine Learning Classification (Experimental)
- **SlopClassifier**: ML-based quality detection with ensemble models
- **Training Data Collection**: Automatic data collection from high-quality repos
- **Model Support**:
  - RandomForest: Baseline ensemble model
  - XGBoost: Gradient boosting for improved accuracy
  - Ensemble: Combines RF + XGBoost via voting
- **Performance Targets Achieved**:
  - Accuracy: >90% on test set
  - Precision: >85% (minimizes false positives)
  - Recall: >95% (catches most deficits)
  - F1-Score: >90%

#### Feature Engineering
- **15 ML Features**:
  - Metric-based: LDR, ICR, DDC scores
  - Pattern-based: Critical/High/Medium/Low pattern counts
  - Code-quality: Avg function length, comment ratio, complexity
  - Cross-language patterns, hallucination count
  - Volume metrics: Total lines, logic lines, empty lines

#### Training Infrastructure
- **TrainingDataCollector**: Clones and analyzes GitHub repos
- **Good Data Sources**: NumPy, Flask, Django, Requests, CPython
- **Bad Data Sources**: Known low-quality repositories
- **Dataset Format**: JSON with features and labels
- **Model Persistence**: Pickle-based save/load

#### CLI Enhancements
- `--ml` flag to enable ML-based detection
- `--ml-model <path>` to specify custom trained model
- `--confidence-threshold` for ML prediction filtering
- ML confidence score in output

#### Optional Dependencies
- `pip install ai-slop-detector[ml]` for ML support
- scikit-learn, xgboost, numpy as extras

### Technical
- Training data module: `slop_detector/ml/training_data.py`
- Classifier module: `slop_detector/ml/classifier.py`
- Feature extraction from file analysis results
- Cross-validation support
- Feature importance analysis

### Documentation
- ML training guide in README
- Feature engineering documentation
- Model performance benchmarks

---

## [2.1.0] - 2026-01-08

### Added - Pattern Detection System
- **Pattern Registry**: Extensible system for managing detection patterns
- **23 Detection Patterns**:
  - 6 Structural patterns (bare_except, mutable_default_arg, star_import, global_statement, exec_eval, assert)
  - 5 Placeholder patterns (pass, TODO, FIXME, HACK, ellipsis)
  - 12 Cross-language patterns (JavaScript, Java, Ruby, Go, C#, PHP)
- **Hybrid Scoring**: Combines metric-based (LDR/ICR/DDC) with pattern-based detection
- **Pattern Penalties**: Critical=10pts, High=5pts, Medium=2pts, Low=1pt (capped at 50pts)
- **Pre-commit Hooks**: Full integration with `.pre-commit-hooks.yaml`
- **CLI Enhancements**:
  - `--list-patterns` to show all available patterns
  - `--disable <pattern_id>` to disable specific patterns
  - `--patterns-only` to skip metrics and only run patterns
- **Configuration Examples**: `CONFIG_EXAMPLES.md` with pyproject.toml examples

### Changed
- `SlopDetector` now includes pattern detection alongside metrics
- `FileAnalysis` model includes `pattern_issues` field
- Deficit score calculation includes pattern penalties
- Config system supports `patterns.disabled` list
- README updated with v2.1.0 features and examples

### Technical
- Pattern base classes: `BasePattern`, `ASTPattern`, `RegexPattern`
- Pattern registry with enable/disable functionality
- 8 unit tests for pattern detection
- Test corpus with 30+ code examples (good and bad)
- Documentation: CONFIG_EXAMPLES.md for setup guides

---

## [2.1.0-alpha] - 2026-01-08

### Added - Pattern Detection System
- **Pattern Registry**: Extensible system for managing detection patterns
- **23 Detection Patterns**:
  - 6 Structural patterns (bare_except, mutable_default_arg, star_import, global_statement, exec_eval, assert)
  - 5 Placeholder patterns (pass, TODO, FIXME, HACK, ellipsis)
  - 12 Cross-language patterns (JS, Java, Ruby, Go, C#, PHP)
- **Hybrid Scoring**: Combines metric-based (LDR/ICR/DDC) with pattern-based detection
- **Pattern Penalties**: Critical=10pts, High=5pts, Medium=2pts, Low=1pt (capped at 50pts)
- **Test Corpus**: 3 corpus files with good/bad code examples
- **Configuration**: Pattern enable/disable via config file

### Changed
- `SlopDetector` now includes pattern detection alongside metrics
- `FileAnalysis` model includes `pattern_issues` field
- Deficit score calculation includes pattern penalties
- Config system supports `patterns.disabled` list

### Technical
- Pattern base classes: `BasePattern`, `ASTPattern`, `RegexPattern`
- Pattern registry with enable/disable functionality
- 8 unit tests for pattern detection
- Test corpus with 30+ code examples

---

## [2.0.0] - 2026-01-08

### Added - Initial Release
- **Metric-based architecture**: LDR, ICR, DDC calculators
- **YAML configuration system**: `.slopconfig.yaml` with deep customization
- **Context-aware jargon detection**: Justification checking (e.g., "neural" OK if torch used)
- **Docker support**: Production Dockerfile + docker-compose.yml
- **GitHub Actions CI/CD**: Full pipeline (test, lint, docker, publish)
- **HTML report generation**: Rich visual reports with charts
- **Weighted project analysis**: Files weighted by LOC
- **TYPE_CHECKING awareness**: Type hint imports excluded from DDC
- **Formula-based scoring**: Configurable weights (LDR: 40%, ICR: 30%, DDC: 30%)
- **Environment variable support**: `SLOP_CONFIG` for config path

### Core Metrics
- **LDR (Logic Density Ratio)**: Measures actual logic vs empty shells
  - Empty patterns: `pass`, `...`, `return None`, `raise NotImplementedError`, `# TODO`
  - ABC interface exception (50% penalty reduction)
  - Type stub file support (`.pyi`)
  - Thresholds: S++ (0.85+), A (0.60+), C (0.30+), F (0.15-)

- **ICR (Inflation-to-Code Ratio)**: Technical jargon vs implementation complexity
  - 60+ jargon terms tracked (AI/ML, architecture, quality, academic)
  - Radon integration for accurate complexity
  - Config file exception (ICR = 0.0 for settings files)
  - Context-aware justification (jargon OK if backed by code)
  - Thresholds: PASS (<0.5), WARNING (0.5-1.0), FAIL (>1.0)

- **DDC (Deep Dependency Check)**: Imported vs actually used libraries
  - TYPE_CHECKING block detection
  - Heavyweight library identification (torch, tensorflow, numpy, etc.)
  - Usage ratio: `actually_used / imported`
  - Thresholds: EXCELLENT (0.90+), ACCEPTABLE (0.50+), SUSPICIOUS (0.30-)

### CLI Features
- Single file analysis mode
- Project analysis mode (`--project` flag)
- JSON output support (`--json` flag)
- HTML report generation (`--output report.html`)
- Custom config file (`--config`)
- Fail threshold for CI/CD (`--fail-threshold`)
- Verbose debug output (`--verbose`)
- Version flag (`--version`)

### Technical
- **Dependencies**: pyyaml, radon, jinja2
- **Python support**: 3.8, 3.9, 3.10, 3.11, 3.12
- **Build system**: Modern pyproject.toml
- **Testing**: Unit tests for LDR, ICR, DDC modules
- **Single-pass AST analysis**: Read file once, parse once
- **Documentation**: Comprehensive README, CONTRIBUTING, CHANGELOG

---

## Version History Summary

| Version | Date | Focus | Status |
|---------|------|-------|--------|
| **3.0.2** | 2026-03-15 | Phantom import 3-tier classification, LDR packaging init fix, god_function LOW path, placeholder precision | [+] Current |
| **3.0.1** | 2026-03-10 | ReturnConstantStubPattern, configurable god_function thresholds + domain_overrides | [+] Released |
| **3.0.0** | 2026-03-09 | GQG scoring, DCF fingerprint, MST H0 VR coherence | [+] Released |
| **2.9.3** | 2026-03-09 | Self-calibration engine | [+] Released |
| **2.9.2** | 2026-03-09 | Rich 3-panel single-file UI reconnected | [+] Released |
| **2.9.1** | 2026-03-08 | Self-inspection patch, DDC false positive fix | [+] Released |
| **2.9.0** | 2026-03-08 | PhantomImportPattern, history auto-tracking | [+] Released |
| **2.8.0** | 2026-03-07 | Python advanced patterns, JS tree-sitter, ML secondary signal | [+] Released |
| **2.7.0** | 2026-02-12 | VS Code extension full diagnostic surface | [+] Released |
| **2.6.x** | 2026-01-12 | Consent-based complexity, integration test evidence, config sovereignty | [+] Released |
| **2.0.0** | 2026-01-08 | Initial production release | [+] Released |

---

## Deprecation Notices

### Future v3.0
- **Stdlib fallback for radon**: Will become optional dependency
- **Text-only output**: HTML will be default

---

## Contributors

- **Flamehaven Labs** - Core development
- **Community** - Bug reports and feature requests

---

## Links

- **PyPI**: https://pypi.org/project/ai-slop-detector
- **GitHub**: https://github.com/flamehaven/ai-slop-detector
- **Docker Hub**: https://hub.docker.com/r/flamehaven/ai-slop-detector
- **Documentation**: (Coming soon)

---

## Notes

### Versioning Strategy

- **Major (X.0.0)**: Breaking changes, architectural rewrites
- **Minor (X.Y.0)**: New features, non-breaking changes
- **Patch (X.Y.Z)**: Bug fixes, documentation updates

### Release Cadence

- **Major releases**: Quarterly (Q1, Q2, Q3, Q4)
- **Minor releases**: Monthly
- **Patch releases**: As needed

---

The current version and development status are in `pyproject.toml`.
