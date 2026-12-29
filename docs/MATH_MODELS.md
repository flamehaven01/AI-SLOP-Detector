# Mathematical Models Reference — AI-SLOP Detector

**Current contract:** v3.25.0 (score contract `3.24`, `SCORE_CONTRACT_VERSION` in `core_scoring.py`:
which findings add to the penalty). 3.24.0 changed what LDR, DDC and the project metrics read and
which import findings add to the penalty, not the weights, the severity penalties or the bands; see
Appendix A. Historical rows below describe prior releases; current defaults and formulas are
identified explicitly.

> **Audience:** Contributors, researchers, and integrators who need to understand
> the precise scoring formulas and algorithmic decisions behind each metric.

---

## Table of Contents

1. [Logic Density Ratio (LDR)](#1-logic-density-ratio-ldr)
2. [Inflation-to-Code Ratio (ICR) — v2.8.0 Redesign](#2-inflation-to-code-ratio-icr)
3. [Deep Dependency Check (DDC)](#3-deep-dependency-check-ddc)
4. [Deficit Score Composition](#4-deficit-score-composition)
5. [Status Determination — Monotonic Axis](#5-status-determination)
6. [Project-Level Aggregation](#6-project-level-aggregation)
7. [Python Advanced Patterns — AST Models](#7-python-advanced-patterns)
8. [Function-Scoped Justification](#8-function-scoped-justification)
9. [ML Feature Vector](#9-ml-feature-vector)
10. [ML Secondary Signal (MLScore)](#10-ml-secondary-signal-mlscore)
11. [Snapshot Audit Boundary](#11-snapshot-audit-boundary)

---

## 1. Logic Density Ratio (LDR)

**Purpose:** Measures how much of a file is actual executable logic versus blank
lines, comments, and structural boilerplate.

### Formula

```
ldr_score = logic_lines / total_lines        (if total_lines > 0, else 0.0)
```

Where:
- `total_lines` = source lines that are not blank, not comments, and not
  docstrings (comments and docstrings are excluded from both counts)
- `logic_lines` = `total_lines` minus empty lines: every line of a `pass` or `...`
  statement that shares no line with other code (`pass; pass` does not), every line of a
  `raise NotImplementedError(...)` that is all a function or module does (log lines aside), and
  every line of an empty function. A raise that refuses one case of a function that
  works (`if x: raise NotImplementedError("...")`) is logic. A function is empty when
  its body, after an optional leading docstring, is only `pass`, `...`, a bare
  `return` / `return None`, or a name set to `None` and returned (`x = None; return x`).
  A body that calls something is implementation, not a stub.

Since 3.25.0 these are statements of the syntax tree. Until 3.24.2 they were found by
the text of the line, so `pass` inside a multi-line string counted as empty, `pass  # why`
counted as logic, only the first line of a multi-line `raise` was empty, and so was the
first line of a raise that refuses one case. A line of
a string that starts with `#` is a line of the string, not a comment, here and in the
`logic_lines` of Section 2 (until 3.24.2 it was left out).

### Grade Table

Grades come from the configured LDR thresholds (defaults shown):

| Grade      | Condition      |
|------------|----------------|
| excellent  | ldr >= 0.85    |
| good       | ldr >= 0.75    |
| acceptable | ldr >= 0.60    |
| warning    | ldr >= 0.45    |
| critical   | ldr >= 0.30    |
| F          | ldr < 0.30     |

The report warns below `acceptable` and marks it critical below `critical` (since
3.25.0 at the configured values; until 3.24.2 always at 0.60 and 0.30). The warnings
do not enter the score.

### Declarations

Some empty lines only declare an interface. With the `abc_interface` exception
enabled (the default) they count as logic:

```
ldr_score = (logic_lines + declaration_lines * penalty_reduction) / total_lines
# penalty_reduction = exceptions.abc_interface.penalty_reduction, default 1.0
# (0.5 until 3.23.2)
```

`declaration_lines` is the part of `empty_lines` that is:

- an abstract method with an empty body (`pass`, `...`, `return None`,
  `raise NotImplementedError`, or a docstring alone), decorated with
  `abstractmethod` from `abc` or one of its old spellings such as
  `abstractproperty` (an alias and `import *` count), in a class that can have
  `ABCMeta` as its metaclass, `@six.add_metaclass(...)` included. Without it the decorator has no effect and the
  empty body runs. A base or metaclass defined in the file is followed; builtins
  and `typing.Generic` do not give it; one imported from another module is taken
  to (since 3.24.1; 3.24.0 accepted any base);
- a method with an empty body in a class that names `Protocol` as a base (a
  class that implements a protocol is not one);
- an `overload` signature, whose body has to be empty;
- an empty line of a type stub (`.pyi`).

`Protocol` and `overload` must be those of `typing` or `typing_extensions`,
imported in module scope and not redefined there by a later statement of the
module (since 3.24.1). A fallback inside `try` or `if` does not redefine them.
The decision is made per function (since 3.24.0): an empty function next to an
abstract class stays empty. Until 3.23.2 one abstract class excused half of
every empty line of its file. `is_abc_interface` and `is_type_stub` describe
the file; they no longer decide the count.

**Limit:** a log line is a call to `print`, or to a method such as `info` of something named
`logger`, `log`, `logging`, `_logger`, `_log`, `LOGGER` or `LOG`. A raise after a call to
another logger (`app_logger.error(...)`) counts as logic.

**Limit:** an empty default hook in an ordinary class (`def on_start(self): pass`)
counts as empty: the file does not say it is meant to be.

`.pyi` files are also in the default `ignore` list, so they are not analyzed
unless a project config removes that entry.

---

## 2. Inflation-to-Code Ratio (ICR)

> **v2.8.0 major redesign.** Prior to v2.8.0, complexity *divided* the penalty
> (rewarding overly complex code). The new model treats complexity as an
> **amplifier** — a jargon-heavy complex function is penalized more than a
> jargon-heavy simple one.

### Formula

```
density             = unjustified_jargon_count / max(logic_lines, 15)
complexity_modifier = max(1.0, 1.0 + (avg_complexity - 1.0) / 10.0)
inflation_score     = min(density * complexity_modifier * 10.0, 10.0)

# logic_lines == 0: inflation_score = 10.0 if any unjustified jargon, else 0.0
# The floor of 15 lines keeps one hit in a tiny file from dominating.
```

Here `logic_lines` is the count of non-blank lines that are not `#` comments
(docstring lines count, unlike LDR). `avg_complexity` is radon's mean
cyclomatic complexity over the file's functions when radon is installed and
`advanced.use_radon` is on (the default); otherwise the AST count of Section 7.1
without `with` (if/for/while/except and boolean operators), 1.0 for a file with
no function. A configuration file (a name matching
`exceptions.config_files.patterns`, such as `settings.py`, with no function)
scores 0 while that exception is enabled (the default).

Jargon is counted only in prose: comments, docstrings, and string literals.
Code tokens (identifiers, import paths), a leading license notice, the entries of
a dict, list, tuple or set literal (tables of words, labels or descriptions), an
option name (`--fault-tolerant`), and argparse `help` / `description` / `epilog` /
`usage` text are not claims.

Since 3.25.0 this does not depend on the layout. Until 3.24.2 a string alone on its
line was skipped whatever it was, so a message wrapped over two lines claimed nothing,
and a table written on one line did. **Limit:** a real claim kept in such a table
(`{"summary": "a scalable service"}`) is not counted.

Since 3.25.0 a negated word is not a claim either ("not robust", "no robust way"):
a negation counts when it stands before the word in the same clause of the same comment
or string, also when the sentence goes on over a line break. "Not only robust" and "not
the fastest, but robust" still claim. A negation that denies something else in the
clause ("cannot fail because it is robust") is not told apart. Nor is a name a claim:
a string without a space (`mode = "optimized"`), a value in a sentence
(`mode='optimized'`), code in backticks, a URL, and a file
path that shows itself as one (`optimized/tools/build.py`, `optimized/models/`,
`C:\tools\optimized`).
**Limit:** when the next line opens with a capital letter, the sentence is read as going
on only after `not`, `n't`, `a`, `an` or `the`; "There is no" and "Scalable version" on
two lines still claim, because "Cached: no" can end a line. A `\n` written in a string
ends the clause except after those same words, and a written `\t` or `\r` reads like a blank.
In a raw string and in a comment they are only text.
**Limit:** a bare `optimized/tools` in a sentence reads like "fast/optimized" and counts. A docstring counts
however many lines it takes; until 3.24.2 one written on a single line was skipped.

### Complexity Modifier Behaviour

| avg_complexity | modifier | Effect                                    |
|---------------|----------|-------------------------------------------|
| 1             | 1.0x     | No amplification (simplest code baseline) |
| 6             | 1.5x     | Moderate amplification                    |
| 11            | 2.0x     | Double penalty                            |
| 21            | 3.0x     | Triple penalty                            |

**Key property:** `complexity_modifier` is clamped to `[1.0, +inf)`. Complexity
can only increase the penalty — never reduce it. This prevents a complex god
function from hiding behind its own algorithmic weight.

### Score Interpretation

| Range     | Report status | Warning                      |
|-----------|---------------|------------------------------|
| <= 0.5    | PASS          | none                         |
| 0.5–1.0   | WARNING       | "High inflation ratio"       |
| > 1.0     | FAIL          | "CRITICAL: Inflation ratio"  |

For the deficit score the inflation dimension is normalized as
`min(inflation_score, 2.0) / 2.0` (Section 4), so values above 2.0 add nothing
further to the base deficit.

### Prior Formula (deprecated v2.7.x)

```
# OLD — complexity wrongly divided the penalty:
inflation_score = jargon_count * weight / (avg_complexity + 1)
```

---

## 3. Deep Dependency Check (DDC)

**Purpose:** Measures what fraction of imported modules are actually used.

### Formula

```
usage_ratio = len(used_runtime_imports) / len(runtime_imports)    (if any, else 1.0)
```

Where `runtime_imports` are the imported libraries expected to have a runtime
footprint and `used_runtime_imports` are those whose imported names are used in
code. Imports under `TYPE_CHECKING`, libraries used only in type annotations,
annotation-only modules such as `__future__`, and imports marked as deliberate are
left out of both counts: they are not unused, they are not expected to run. The marks
are `# noqa` (bare, or naming `F401`), a name listed in `__all__`, and a name renamed
to itself (`from m import x as x`). A star import is left out as well: the file does
not show which names it brings in. Since 3.25.0 a marked import that the code does use
is counted as used.

A use is counted where the name appears in code that runs, default values and
decorators included. Since 3.25.0 a name in an annotation written as a string
(`p: "os.PathLike"`) counts as an annotation, also where `typing` takes a type as an
argument (`TypeVar("T", bound="os.PathLike")`, `cast("os.PathLike", p)`), by position or by
keyword. Inside a
function a parameter, type parameter or local variable with the name of an import is not a
use of the import, nor is a type parameter of a class or of a `type` statement, nor is a name a `match` captures or a class body has bound. An import inside a
function belongs to that function: it is used when that function (or one inside it)
reads the name, and it is no use of an import the module has under the same name. Where
a `try` or an `if` lets two imports supply one name (`import tomllib`, else
`import tomli as tomllib`), both count, and reading the name uses both. `# noqa` applies on any line of
its import statement, `__all__: list = [...]` and `__all__ += [...]` are read, and
only the `if` branch of `TYPE_CHECKING` (or `typing.TYPE_CHECKING`) is left out: its
`else` branch runs. A name the file only assigns, such as the `yaml = None` fallback
of an optional import, still counts as used, because other modules may import it; so
does a function or class that one branch of a `try` or `if` defines in place of the
import in another.
A `__all__` built from a sum of lists or with `.extend(...)` is not read.

### The value the score reads

`usage_ratio` is the measurement and is reported as measured. The score and
the file gates read `scored_usage_ratio` (since 3.24.0; a project `--gate` reads
the measured `avg_ddc`):

```
scored_usage_ratio = 1 / (n + 1)    if none of n > 0 runtime imports is used
                   = usage_ratio    otherwise
```

A geometric mean turns a 0 into its floor `1e-4`, so one unused import alone
scored 84.2 (`CRITICAL_DEFICIT`), the same as ten. With the other dimensions
clean the score is now:

| Unused, of all imports | Base deficit, 3.24.0 | Until 3.23.2 |
|---|---|---|
| 1 of 1 | 12.9 | 84.2 |
| 5 of 5 | 30.1 | 84.2 |
| 10 of 10 | 38.1 | 84.2 |

`1 / (n + 1)` stays below `1 / n`, the ratio with one import used, and falls as
unused imports are added. `runtime_import_count` is `n`. The `dependency_noise`
flag, reports and history keep `usage_ratio`.

### Grade Table

| Grade      | Condition      |
|------------|----------------|
| EXCELLENT  | ratio >= 0.90  |
| GOOD       | ratio >= 0.70  |
| ACCEPTABLE | ratio >= 0.50  |
| SUSPICIOUS | ratio < 0.50   |

**Supplementary signal:** `fake_imports` — heavyweight ML and data libraries
(`torch`, `tensorflow`, `numpy`, `pandas`, `PIL`, ...) that are imported and
never used. The `hallucination_deps` result reads
the unused imports of the DDC result separately; neither changes the formula
above.

---

## 4. Deficit Score Composition

**Purpose:** Single composite score [0, 100] summarising all signals.
Higher = more deficit (worse quality).

### Formula

```
base_deficit = 100 × (1 − GQG_4D)

GQG_4D = exp(
    (w_ldr    × log(max(1e-4, ldr))
   + w_inf    × log(max(1e-4, 1 − icr_norm))
   + w_ddc    × log(max(1e-4, ddc))
   + w_purity × log(max(1e-4, purity_score)))
   / total_w
)

# max(1e-4, ...) prevents log(0) = -inf collapsing the entire score.
# icr_norm = min(inflation_score, 2.0) / 2.0
# purity_score = exp(−0.5 × n_critical_patterns)
total_w = w_ldr + w_inflation + w_ddc + w_purity

pattern_penalty = min(Sigma(severity_weight[sev] * count[sev]), 50)
# over the scored findings (core_scoring._scored); every finding is still reported:
# - a deep_nesting finding at the location of a nested_complexity finding
#   (same function) adds 0 (v3.9.2);
# - provider_conflict (3.18) and runtime_unavailable_dependency (3.24) seen only in
#   the analyzer's environment add 0;
# - an import finding adds once per (rule, file, package) (3.24; 3.18 for
#   undeclared_dependency).

deficit_score = min(base_deficit + pattern_penalty, 100)
```

### Dimensions a file does not have

A skipped dimension is left out as neutral, not scored as 0: a skipped LDR or
DDC counts as 1.0 and a skipped inflation as 0 (`SkipProxy` in
`core_scoring.py`). Which dimensions are skipped depends on the file
(`file_role.py`, `core.py`):

| File | Skipped |
|---|---|
| `__init__.py` (INIT) | LDR, DDC |
| a module whose top-level statements are at least 70% imports and assignments, with no top-level function and (since 3.25.0) no class that has methods (RE_EXPORT) | DDC |
| a module whose top-level classes all derive from `Protocol` / `ABC` / `ABCMeta`, with no top-level function, where (since 3.25.0) each class that has methods is a `Protocol` or declares at least one method, marked abstract or raising `NotImplementedError` (STUB) | LDR (until 3.24.1 also the pattern checks) |
| no executable code (empty, comments or a docstring only) | LDR, DDC (flag `no_executable_code`) |
| any file under `--patterns-only` (`advanced.patterns_only`) | LDR, inflation, DDC |

`__init__.py` is also in the default `ignore` list, so it is analyzed only
when a project config removes that entry.

### Default Weights (v3.7.0+)

| Signal    | Weight (w) | Source                              |
|-----------|------------|-------------------------------------|
| ldr       | 0.40       | `.slopconfig.yaml` `weights.ldr`    |
| inflation | 0.30       | `.slopconfig.yaml` `weights.inflation` |
| ddc       | 0.20       | `.slopconfig.yaml` `weights.ddc`    |
| purity    | 0.10       | `.slopconfig.yaml` `weights.purity` |

`w_ldr + w_inflation + w_ddc + w_purity = 1.00`.
`total_w` normalises the geometric mean, so weights need not sum to any fixed value.
At least one has to be above 0: a config that sets all four to 0 is refused.
These are the `DEFAULT_CONFIG` canonical fallback values. Domain profiles are
shipped configuration defaults; they are not evidence that one global weight
set has been externally validated. The `--self-calibrate` report is advisory and
writes nothing; see [SELF_CALIBRATION.md](SELF_CALIBRATION.md).

### Pattern Severity Penalties (added after the 0-100 base deficit)

| Severity | Penalty per occurrence |
|----------|------------------------|
| critical | 10.0                   |
| high     | 5.0                    |
| medium   | 2.0                    |
| low      | 1.0                    |

The penalty sum is capped at 50 points, and the final deficit at 100. It adds
the scored findings only (`core_scoring._scored`, score contract `3.24`). The
others are still reported, and severities and the purity dimension do not
change:

- a `deep_nesting` finding where a `nested_complexity` finding is (the same
  function) adds nothing;
- `provider_conflict` and `runtime_unavailable_dependency` seen only in the
  analyzer's environment add nothing. A declared package that is not installed
  where the scan runs is not a defect of the code, and the same project would
  score differently on another machine. Seen in the project's own environment
  they add as before;
- `phantom_import`, `undeclared_dependency`, `undeclared_optional_dependency`,
  `runtime_unavailable_dependency` and `declared_outside_primary_metadata` add
  once per rule, file and package, however many lines import it. The package is
  the identified distribution, else the top-level import name; below a
  namespace such as `google`, where submodules come from different
  distributions, it is the full import name. The highest severity among them is
  charged.

---

## 5. Status Determination

> **v2.8.0 redesign.** Prior versions had multi-axis branching (separate LDR,
> DDC, pattern-count branches) that could produce inconsistent status for
> identical deficit scores. v2.8.0 introduced a **single monotonic axis** on
> `deficit_score`. On `main` after v3.9.1 a status is *only* the band of the score: the
> two supplementary overrides (5+ critical patterns on a clean file, and the
> `DEPENDENCY_NOISE` status) were removed.

### Bands (`diagnostic_bands.py`)

```
deficit_score >= 70  -->  CRITICAL_DEFICIT
deficit_score >= 50  -->  INFLATED_SIGNAL
deficit_score >= 30  -->  SUSPICIOUS
else                 -->  CLEAN
```

The same bands apply to files, the project (its line-weighted deficit), and
JS/TS, Go and Rust results. They are product semantics, not configuration.

### Flags (beside the band, never instead of it)

```
dependency_noise : DDC usage < 0.20, DDC not skipped, no critical pattern,
                   inflation_score <= 1.0
parse_error      : the file could not be parsed (deficit 100, excluded from
                   the project's metric averages)
```

### Status Semantics

| Status             | Meaning                                          |
|--------------------|--------------------------------------------------|
| CLEAN              | Deficit below 30 on the measured signals         |
| SUSPICIOUS         | Deficit 30 to below 50: review recommended       |
| INFLATED_SIGNAL    | Deficit 50 to below 70                           |
| CRITICAL_DEFICIT   | Deficit 70 or more                               |

A status is only the band of the score: it does not say which dimension or
finding produced it. Read `deficit_breakdown` and the findings for that.

---

## 6. Project-Level Aggregation

### Project LDR

```
avg_ldr = sum(file_ldr * file_lines) / sum(file_lines)
```

It covers the parsed files of every analyzed language that have executable
code (a JS/TS, Go or Rust result contributes its LDR equivalent); files that
could not be parsed and files flagged `no_executable_code` are left out. A file
moves the value by its share of the lines, and copying a project leaves it
unchanged. Until 3.23.2 it was `0.6 * min + 0.4 * mean` (SR9), where one file of
a few lines could set most of the project value.

A weighted mean alone would hide a hollow file in a large project, so two keys
name such files:

```
ldr_low_density_share = lines in files with ldr < thresholds.ldr.acceptable (0.60)
                        / sum(file_lines)
ldr_low_density_files = [{file, lines, ldr, share}]   (the shares add up to it)
```

The share says where to look first. It is not the share of empty code: a
listed file counts with all its lines, also its real ones.

### Other Project Aggregations

```
avg_deficit_score        = mean(file.deficit_score for file in project)
weighted_deficit_score   = sum(file.deficit_score * file.total_lines)
                           / sum(file.total_lines)   [line-weighted mean]
                           over files that are not literal_data_module (v3.10)
                           (= avg_deficit_score when advanced.weighted_analysis
                           is off or no file has lines)
avg_inflation            = sum(inflation_score * lines) / sum(lines)
                           over parsed Python files (v3.24)
avg_ddc                  = used runtime imports / runtime imports, summed over
                           parsed Python files with executable code (v3.24)
                           whose role keeps DDC (v3.24.1: not a module that
                           only re-exports, not __init__.py);
                           1.0 when none has a runtime import
```

`avg_ddc` counts an import once per file that imports it, and a file without
imports carries no weight in it. `avg_inflation` is a mean of file values, not
the inflation formula applied to the project as a whole.

The deficit averages cover the files of every analyzed language (Python,
JS/TS, Go, Rust); inflation and DDC exist only for Python files. The project
status is the band of `weighted_deficit_score`. A file that could
not be parsed counts in the deficit averages (score 100, weighted by its lines)
but not in the metric averages, which describe parsed code only. A
`literal_data_module` (a module with only a docstring, leading `from
__future__` directives and static literal assignments, no finding and no
pattern error) is analyzed and listed but carries no line weight: its 0 would
otherwise count as that many lines of defect-free code. When every file is
such a module, or aggregation is unweighted, nothing is excluded;
`scan_coverage.aggregation_exclusions` reports candidates and the decision.

---

## 7. Python Advanced Patterns

> New in v2.8.0. Uses Python `ast` module for precise scope-aware detection.

### 7.1 Cyclomatic Complexity

```
complexity(fn) = 1
    + count(If, For, While, ExceptHandler, With, AsyncWith, AsyncFor)
    + sum(len(values) - 1 for each BoolOp)
```

This is a simplified McCabe metric implemented over the AST. Each branching
node adds 1 to the base complexity of 1 (an `elif` is an `If` and adds 1), and
`a and b and c` adds 2. The walk includes nested functions and classes.

### 7.2 God Function

**Triggered when:** `complexity > 10 OR (logic_lines > 50 AND complexity >= 4)`

```
is_god_function = (
    cyclomatic_complexity(fn) > 10
    OR (count_logic_lines(fn) > 50 AND cyclomatic_complexity(fn) >= 4)
)
```

A long function with complexity below 4 is not reported: it is usually
declarative setup (argparse tables, config blocks), not logic. Logic lines
within a function are Python logical lines: one per statement (and `except`
clause), so a statement spread over many physical lines (a literal, an SQL
string, call arguments) counts once; docstrings are excluded. The limit 50 is
pylint's too-many-statements default. Both limits are configurable
(`patterns.god_function.complexity_threshold` / `lines_threshold`), and per
function name through `domain_overrides` entries with a `function_pattern`
glob.

**Severity:** HIGH when the complexity limit is exceeded; when only the length
limit is: LOW at complexity 4 or 5, MEDIUM at 6 to 10.

### 7.3 Deep Nesting

```
depth rises by 1 at: If, For, While, AsyncFor, ExceptHandler
                     (a try body or a with block is not a level)
an elif continues its if (same depth); an if written under else: is nested
depth(fn) = the deepest level inside the function
```

**Alert:** `depth(fn) > 4`

**Severity:** HIGH

Example — depth 5 (triggers):
```python
def f():
    for x in items:               # depth 1
        if x > 0:                 # depth 2
            while True:           # depth 3
                try:              # (not a level)
                    if cond:      # depth 4
                        for y in x:   # depth 5  <-- triggers
                            pass
```

### 7.4 Nested Complexity

**Triggered when:** `depth(fn) > 4 AND complexity(fn) > 5` (configurable as
`patterns.nested_complexity.depth_threshold` / `cc_threshold`, and per function
through `domain_overrides`).

**Severity:** CRITICAL. A `deep_nesting` finding in the same function is still
reported but adds nothing to the penalty (Section 4).

### 7.5 Dead Code (Unreachable Statements)

```
is_terminal(stmt) = isinstance(stmt, (Return, Raise, Break, Continue))

dead_in_block(stmts):
    terminal_seen = False
    for stmt in stmts:
        if terminal_seen: yield stmt  # unreachable
        elif is_terminal(stmt): terminal_seen = True

for every node in the file (module, class, function, loop, if, try, with,
except handler): dead_in_block(node.body), node.orelse, node.finalbody
```

**Scope:** every block of the file is read once, at module level too; each
unreachable statement is one finding. Since 3.22.1 a statement after `raise` or
`return` inside an `except` handler is reported once (it was reported, and
charged, twice).

**Severity:** MEDIUM

---

## 8. Function-Scoped Justification

> **v2.8.0 redesign.** Previously, a single library import at the top of a
> file would justify every claim word anywhere in the file. Now each function
> must contain (or be decorated by) its own justifier. Since v3.10 only claim
> words are counted (architecture and quality qualifiers such as scalable,
> production-ready, robust, optimized, state-of-the-art, and venue names); the
> AI/ML category and domain nouns (embedding, neural, distributed,
> optimization, equation, ...) are not inflation.

### Scope Definition

```
scope_start(fn) = min(decorator.lineno for decorator in fn.decorator_list,
                      default fn.lineno)
scope_end(fn)   = fn.end_lineno
```

The decorator's `lineno` is included so that `@numba.njit` above a function is
correctly counted as part of that function's justification scope.

### Justification Check

```
justified(jargon_at_line L, fn) =
    any(
        justifier_line in [scope_start(fn), scope_end(fn)]
        for justifier_line in justifier_lines_in_file
    )
```

Where `justifier_lines` are the lines where code *uses* a name imported from a
justifying library of the claim's category (architecture: multiprocessing,
concurrent, asyncio; quality: numba, cython; aliases included), plus cache
decorators and `.vectorize` for quality claims. An
import statement alone justifies nothing; comments, strings, identifier names,
and the claim word itself are never evidence. Jargon at module level (outside
any function) is justified when the library is used anywhere in the file.

Since 3.25.0 such a use supports only the claims it is evidence of: `scalable`,
`performant` and `optimized`. Until 3.24.2 one `asyncio` call also justified
"mission-critical", and one `@lru_cache` "state-of-the-art".

### Example

```python
import numba                       # line 1: an import alone justifies nothing


def rank(rows):                    # scope [4, 6]
    # Optimized ranking of rows.   # line 5: "optimized" is NOT justified
    return sorted(rows)            #   (numba is not used in this function)


@numba.njit                        # line 9: a use of numba, inside scope [9, 12]
def scale(t):
    # Optimized scaling.           # line 11: "optimized" IS justified
    return t * 2.0
```

---

## 9. ML Feature Vector

> ML scoring is an **optional secondary signal**. No model file = no scoring.
> The rule-based `deficit_score` remains the authoritative primary signal.

### Feature Vector (16 dimensions)

| # | Feature Name              | Source                                  | Range     |
|---|---------------------------|-----------------------------------------|-----------|
| 1 | `ldr_score`               | LDR result                              | [0, 1]    |
| 2 | `inflation_score`         | ICR result (raw score)                  | [0, 10]   |
| 3 | `ddc_score`               | DDC usage_ratio                         | [0, 1]    |
| 4 | `pattern_count_critical`  | pattern_issues count by severity        | [0, +inf) |
| 5 | `pattern_count_high`      | pattern_issues count by severity        | [0, +inf) |
| 6 | `pattern_count_medium`    | pattern_issues count by severity        | [0, +inf) |
| 7 | `pattern_count_low`       | pattern_issues count by severity        | [0, +inf) |
| 8 | `god_function_count`      | v2.8.0 pattern (Section 7.2)            | [0, +inf) |
| 9 | `dead_code_count`         | v2.8.0 pattern (Section 7.5)            | [0, +inf) |
|10 | `deep_nesting_count`      | `deep_nesting` and `nested_complexity` (Sections 7.3, 7.4) | [0, +inf) |
|11 | `avg_complexity`          | the ICR result's `avg_complexity` (Section 2) | [0, +inf) |
|12 | `cross_language_patterns` | pattern ids containing `cross` or `language` | [0, +inf) |
|13 | `hallucination_count`     | pattern_id contains "hallucin"          | [0, +inf) |
|14 | `total_lines`             | LDR result                              | [0, +inf) |
|15 | `logic_lines`             | LDR result                              | [0, +inf) |
|16 | `empty_lines`             | LDR result                              | [0, +inf) |

### Training Label

```
label = 1 (slop)   if deficit_score >= 30.0
label = 0 (clean)  if deficit_score <  30.0
```

The threshold of 30 corresponds to the SUSPICIOUS boundary on the primary
status axis (Section 5).

### Model

The runtime scorer reads one model type: a pure-Python threshold classifier
(`threshold_classifier_gaussian_nb`) stored as a JSON artifact. No pickled
model is read. The RandomForest/XGBoost `SlopClassifier` in `ml/classifier.py`
belongs to the legacy training pipeline (`ml/pipeline.py`) and is not used for
scoring.

---

## 10. ML Secondary Signal (MLScore)

### Output

```python
@dataclass
class MLScore:
    slop_probability: float   # [0, 1] — probability this file is slop
    confidence: float         # [0, 1] — max class probability (model certainty)
    model_type: str           # "threshold_classifier_gaussian_nb"
    agreement: bool           # True if rule-based and ML agree (see below)
    features_used: int        # len(FEATURES) = 16
```

### Label Thresholds

```
label = "slop"      if slop_probability >= 0.70
label = "uncertain" if slop_probability >= 0.40
label = "clean"     if slop_probability <  0.40
```

### Agreement Computation

```
rule_is_slop = (deficit_score >= 30.0)
ml_is_slop   = (slop_probability >= 0.40)
agreement    = (rule_is_slop == ml_is_slop)
```

Agreement is **informational only** — it does not affect the primary
`deficit_score` or `status`. When the two signals disagree, the rule-based
score takes precedence.

### Confidence Interpretation

| Confidence | Interpretation                                        |
|------------|-------------------------------------------------------|
| >= 0.90    | High certainty — model strongly separates this sample |
| 0.70–0.90  | Moderate certainty                                    |
| < 0.70     | Low certainty — borderline case, rule-based is primary|

### Historical Synthetic Training Data (Not a Product Accuracy Claim)

The built-in `synthetic_generator.py` produces labelled samples for bootstrap
training without requiring a real codebase:

**Slop sample construction:**
- 5–15 unused imports (hallucination pattern)
- 3–8 empty functions with jargon names and jargon docstrings
- 1 god function template (150+ lines, complexity > 12)
- `bare_except` and dead-code-after-return blocks
- mutable default argument

**Clean sample construction:**
- 12 diverse utility functions (clamp, deduplicate, truncate, chunk, retry, etc.)
- All imports used, meaningful docstrings only where warranted
- Complexity <= 5, nesting depth <= 3, no dead code

**Historical result on a synthetic set (600 samples, 70/30 split):**
- Random Forest: 1.000 train / ~0.98 test
- Top discriminating features: `deep_nesting_count` (#1), `ldr_score` (#2),
  `dead_code_count` (#5)

> **Boundary:** This result describes synthetic-data separation only. It is not
> an accuracy claim for real repositories, a validation result, or proof that
> the optional ML signal is available at runtime. Inspect `ml_scoring` in the
> report for the current capability state.

---

## Appendix A: Formula Change History

| Version | Signal    | Change                                                          |
|---------|-----------|-----------------------------------------------------------------|
| v3.25.0 | LDR | Empty lines come from statements of the syntax tree, not from the text of the line; a raise is empty only when it is all a function or module does; a class that only names `ABC` excuses nothing |
| v3.25.0 | ICR | Denied words, names, paths, URLs and entries of literals are not claims; one-line docstrings and wrapped strings are read; a library supports only `scalable`, `performant`, `optimized` |
| v3.25.0 | DDC | Types in strings, defaults, fallbacks and type parameters are uses; a local name that hides an import is not; a module with a class that has methods is scored |
| v3.25.0 | Weights | NaN and four zeros are refused; the defaults and the log floor are unchanged |
| v3.24.2 | Pattern | Files whose classes all name `Protocol` / `ABC` / `ABCMeta` as a base (STUB) are read by the pattern rules; LDR is still skipped |
| v3.24.1 | LDR | An abstract method declares only in a class that can have `ABCMeta`; `abstractmethod`, `Protocol` and `overload` are followed by module binding |
| v3.24.1 | Project | `avg_ddc` leaves out files whose role skips DDC (re-export modules, `__init__.py`) |
| v3.24.0 | LDR (proj) | Line-weighted mean instead of `0.6*min + 0.4*mean`; low-density share and files added |
| v3.24.0 | Penalty | Score contract `3.24`: `runtime_unavailable_dependency` seen only in the analyzer's environment adds 0; every import finding adds once per (rule, file, package) |
| v3.24.0 | LDR | Declarations decided per function: abstract methods, `Protocol` methods, `overload` signatures; `penalty_reduction` applies to declaration lines only, default 0.5 → 1.0 |
| v3.24.0 | DDC | Score and gates read `scored_usage_ratio`: `1/(n+1)` when none of n imports is used; `usage_ratio` unchanged |
| v3.24.0 | Project | `avg_inflation` line-weighted, `avg_ddc` over all runtime imports (both were plain means over files) |
| v3.22.1 | Patterns | `dead_code`: a statement after `raise` / `return` inside an `except` handler is one finding (it was reported and charged twice); formulas unchanged |
| v3.18.2 | Patterns | A well-known import name with no identified provider is `undeclared_dependency` MEDIUM (it was `phantom_import` HIGH); `ignored_parameter` counts a `locals()` / `vars()` snapshot that reaches the result as a use of every parameter; formulas unchanged |
| v3.18.0 | Penalty | Score contract `3.18`: an analyzer-only `provider_conflict` adds 0; `undeclared_dependency` adds once per (file, provider); `phantom_import` is HIGH at most (it was CRITICAL), so it no longer counts toward purity |
| v3.9.2  | Penalty | A `deep_nesting` finding at the location of a `nested_complexity` finding (same function) adds 0; both are reported |
| v3.10.1 | Patterns | `god_function` length = logical lines; nesting depth rises for if/for/while/async for/except only (try and with are not levels) |
| v3.10.0 | Project | `literal_data_module` files carry no line weight in `weighted_deficit_score` |
| v3.10.0 | ICR | Claim words only: AI/ML category and domain nouns (distributed, optimization, equation, ...) removed |
| v3.10.0 | Penalty | `bare_except` + `empty_except` on one bare handler counted once; `mutable_default_arg` HIGH without mutation evidence |
| v3.9.2  | Status    | Status is only the band of the score; overrides removed, `dependency_noise` and `parse_error` are flags |
| v3.9.2  | LDR       | Docstrings excluded like comments; call-only functions are not empty |
| v3.9.2  | ICR       | Dict keys and argparse help/description/epilog/usage text are not claims |
| v3.9.1  | ICR       | Jargon counted in prose only (not code tokens or license notices); justification needs structural use |
| v3.7.3  | Config    | Pydantic import made optional (try/except); package always loads |
| v3.7.2  | Config    | `_validate_yaml_config()` — Layer 1 guard at YAML load time     |
| v3.7.2  | Models    | `__post_init__` clamps on LDR/Inflation/DDC results (Layer 2)   |
| v3.7.2  | History   | `HistoryEntry.__post_init__` field clamps + fired_rules JSON (Layer 3) |
| v3.7.2  | VS Code   | `parseSlopReport()` typed boundary, `ISlopReport` interface      |
| v3.7.0  | Weights   | `DEFAULT_CONFIG["weights"].ddc` corrected 0.30 → 0.20           |
| v3.7.0  | ML        | `ThresholdClassifier` (pure-Python) replaces sklearn RandomForest |
| v3.5.0  | Calibr.   | P1: project_id scoping in history.db (Schema v5)                |
| v3.5.0  | Calibr.   | P2: milestone trigger = count_files_with_multiple_runs           |
| v3.5.0  | Calibr.   | P3: domain-anchored ±0.15 grid search bounds                    |
| v3.5.0  | Calibr.   | P4: DOMAIN_DRIFT_LIMIT=0.25 divergence warning                  |
| v3.4.0  | Pattern   | JS/TS 4 patterns + Go 4 patterns added                          |
| v3.1.0  | Pattern   | Clone/naming/stub patterns added                                |
| v3.0.0  | Scoring   | GQG weighted geometric mean replaces arithmetic mean            |
| v3.0.0  | Formula   | `max(1e-4, x)` clamp guards added to all log() arguments        |
| v2.9.0  | Pattern   | phantom_import (hallucinated package detection)                 |
| v2.8.0  | ICR       | Complexity now amplifies penalty (was: divided penalty)         |
| v2.8.0  | Status    | Single monotonic axis replaces multi-axis branching             |
| v2.8.0  | LDR (proj)| SR9 conservative aggregation: 0.6*min + 0.4*mean               |
| v2.8.0  | Justif.   | Function-scoped (was: file-scoped)                              |
| v2.6.3  | Pattern   | @slop.ignore decorator support                                  |

---

## Appendix B: Configured Weights

The four metric weights are configurable through `.slopconfig.yaml`:

```yaml
weights:
  ldr: 0.40
  inflation: 0.30
  ddc: 0.20
  purity: 0.10

```

The score-status bands and fixed pattern severity penalties are implementation
rules, not supported configuration fields. See [CONFIGURATION.md](CONFIGURATION.md)
for the complete configuration surface.

---

*This document reflects the implementation in `src/slop_detector/` at
v3.25.0. It documents deterministic mechanics, not independent validation
of the composite score.
For source-level detail see `metrics/ldr.py`, `metrics/inflation.py`,
`metrics/ddc.py`, `core_scoring.py`, `core_project.py`, `file_role.py`,
`patterns/python_complexity.py`, `ml/threshold_model.py`, `ml/scorer.py`, and
`docs/SCHEMA_VALIDATION.md` (runtime range guards for all metric result
dataclasses).*

---

## 11. Snapshot Audit Boundary

The repository keeps the scoring model and enforcement separate.
This section records the math that is safe to treat as part of the scoring
surface and the boundary around it.

### Temporal drift summary

Temporal drift is read-only summary data. It describes how a file's score moves
over time but does not alter the score itself.

```text
recent_average = mean(deficit_score of the file's last 5 history rows)
delta          = current_score - recent_average
direction      = "degraded" if delta > 0, "improved" if delta < 0, else "stable"
is_regression  = delta >= 10
```

(`history.py`, `get_file_drift_summary` / `detect_regression`.) This is used
for reporting and trend inspection only.

### Snapshot check

A snapshot (`slop-detector snapshot`) carries, for each Python file, the score
and the values it came from. `prove` computes the score again before it judges
anything:

```text
body         = JSON(snapshot without self_digest), keys sorted
self_digest  = SHA-256(body)
score_i      = the deficit of section 4 from the recorded LDR, inflation, DDC,
               weights and the severities of the recorded findings
refused when   self_digest differs, or |score_i - recorded score_i| > 1e-6
```

(`service/score_check.py`, a second copy of the formula that does not import
the scorer; a test binds the two.) It shows that the numbers agree with each
other, not that the scan found everything.

### Boundary rule

- Scoring math may include deficit composition, deterministic topology, and
  hotspot prioritization.
- `prove` may recompute a recorded score; it never changes one.
- Enforcement may fail closed, but it does not feed back into the deficit
  score.
