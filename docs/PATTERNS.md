# AI-SLOP Detector - Pattern Catalog

**Last updated:** 2026-12-09 (for 3.23.0). The Quick Reference table below is checked
against the analyzers by a test, so it is current for the code it ships with.

Complete reference of all anti-patterns detected by AI-SLOP Detector.

---

## Pattern Categories

1. [Structural Issues](#structural-issues)
2. [Placeholder Indicators](#placeholder-indicators)
3. [Cross-Language Mistakes](#cross-language-mistakes)
4. [Python Advanced (v2.8.0+)](#python-advanced)
5. [Phantom Import (v2.9.0)](#phantom-import)
6. [Clone Detection (v3.1.0)](#clone-detection)
7. [JavaScript / TypeScript (v3.4.0)](#javascript--typescript)
8. [Go (v3.5.0)](#go)
9. [Rust (v3.16.1)](#rust)

---

## Quick Reference

Every rule the detectors currently report. This table is the current-state contract:
`tests/test_patterns_doc_consistency.py` checks it against the Python pattern registry,
the ids the Python patterns emit, the JS/TS, Go and Rust analyzers, and the autofix registry.
Severity shows the default first; other severities a rule can emit follow it.
The detailed sections below explain the main rules and may not cover every id.

<!-- ACTIVE_PATTERN_REGISTRY:START -->
| ID | Language | Severity | Category | Auto-Fix | Description |
|---|---|---|---|---|---|
| `bare_except` | Python | Critical | Structural | No | Catches all exceptions including SystemExit (one finding per bare handler; says when it only passes) |
| `mutable_default_arg` | Python | Critical with mutation or escape evidence, else High | Structural | No | Mutable default argument (list/dict/set) |
| `star_import` | Python | High | Structural | No | `from module import *` |
| `global_statement` | Python | High | Structural | No | `global` keyword usage |
| `empty_except` | Python | Medium (Low for an import guard) | Placeholder | No | Typed exception handler with only `pass` (a bare handler is `bare_except`'s) |
| `not_implemented` | Python | High | Placeholder | No | `raise NotImplementedError` stub |
| `pass_placeholder` | Python | High | Placeholder | No | Function/class body is only `pass` |
| `ellipsis_placeholder` | Python | High | Placeholder | No | Function body is only `...` (skips `@abstractmethod`, `Protocol` methods and `@overload` / `@typing.overload` signatures) |
| `return_none_placeholder` | Python | Medium | Placeholder | No | `return None` as only statement (skips `Optional[T]` annotations) |
| `return_constant_stub` | Python | High | Placeholder | No | Function returns a constant with nothing but logging in front of it |
| `return_input_stub` | Python | Medium | Placeholder | No | Function only logs and returns an argument unchanged |
| `ignored_parameter` | Python | Medium | Structural | No | Parameter the function never reads: an option (with a default), or any input of a module function answering with a literal |
| `failure_as_success` | Python | High | Structural | No | Catch-all handler returns the same result as the success path, so a failure cannot be told apart |
| `interface_only_class` | Python | High | Placeholder | No | Class with only abstract or placeholder methods |
| `todo_comment` | Python | Medium | Placeholder | No | `# TODO` comment |
| `fixme_comment` | Python | Medium | Placeholder | No | `# FIXME` comment |
| `hack_comment` | Python | High | Placeholder | No | `# HACK` comment |
| `xxx_comment` | Python | Low | Placeholder | No | `# XXX` comment |
| `js_push` | Python | High | Cross-Language | Yes | `.push()` on a value proven to be a built-in (`items = []; items.push(x)`) |
| `java_equals` | Python | High | Cross-Language | No | `.equals()` on a value proven to be a built-in |
| `ruby_each` | Python | High | Cross-Language | No | `.each()` on a value proven to be a built-in |
| `csharp_length` | Python | High | Cross-Language | Yes | `.Length` on a value proven to be a built-in |
| `go_println` | Python | Medium | Cross-Language | No | `fmt.Println()` (Go print) |
| `php_strlen` | Python | High | Cross-Language | No | `strlen()` (PHP function) |
| `god_function` | Python | High (Medium or Low when only long) | Complexity | No | Function over the logic-line or complexity limit |
| `dead_code` | Python | Medium | Complexity | No | Unreachable statements after return/raise |
| `deep_nesting` | Python | High | Complexity | No | Control-flow depth over the limit |
| `nested_complexity` | Python | Critical | Complexity | No | Control-flow depth and cyclomatic complexity both over their limits |
| `lint_escape` | Python | High (bare `# noqa`); Medium or Low for narrower suppressions | Lint | No | `# noqa`, `# type: ignore`, `# pylint: disable` |
| `phantom_import` | Python | High | Imports | No | No installed distribution, declaration or known provider supplies the import (observed; not proof that no package exists) |
| `undeclared_optional_dependency` | Python | Medium | Imports | No | ImportError-guarded import not listed in optional dependencies |
| `runtime_unavailable_dependency` | Python | Medium | Imports | No | Declared dependency unavailable in the analyzer runtime (environment evidence) |
| `declared_outside_primary_metadata` | Python | Low | Imports | No | Dependency declared outside pyproject.toml project metadata |
| `undeclared_dependency` | Python | Medium; High when the target environment's own files identify the one provider | Imports | No | Import whose provider is known (target environment, installed metadata or the shipped mapping), or a well-known import name (`config/known_deps.yaml`) whose distribution was not identified, but not declared on the file's path |
| `provider_conflict` | Python | Medium | Imports | No | The installed module comes from a different distribution than the one declared; its names are not checked (environment evidence) |
| `phantom_member` | Python | High | Imports | No | Imported name that the installed package does not define |
| `placeholder_variable_naming` | Python | High | Naming | No | Variables named `x`, `tmp`, `dummy`, `foo` in production code |
| `exact_duplicate_pair` | Python | High (Critical for 4 or more functions) | Clones | No | Same-file functions with identical bodies after normalizing local names |
| `function_clone_cluster` | Python | High (Critical for 6 or more functions) | Clones | No | Near-identical function clusters via AST JSD |
| `js_var_usage` | JS/TS | Medium | JS/TS | No | `var` declaration |
| `js_console_log` | JS/TS | Low | JS/TS | No | `console.log` / `warn` / `error` / `info` |
| `js_any_type` | JS/TS | High | JS/TS | No | TypeScript `any` type |
| `js_empty_arrow` | JS/TS | Medium | JS/TS | No | Empty arrow function body |
| `js_double_equals` | JS/TS | Medium | JS/TS | No | Loose equality (`==` instead of `===`) |
| `js_god_function` | JS/TS | High | JS/TS | No | Function over the size or complexity threshold |
| `js_dead_code` | JS/TS | Medium | JS/TS | No | Unreachable statement after return/throw/break |
| `js_callback_hell` | JS/TS | High | JS/TS | No | Callback nesting over the depth threshold (at the deepest function, or the deepest line in regex mode) |
| `go_empty_func` | Go | High | Go | No | Function or method with no statements (stub) |
| `go_panic` | Go | Medium / Critical (from the 3rd panic in a file) | Go | No | `panic()` used as the error path |
| `go_fmt_print` | Go | Medium | Go | No | Print to standard output via `fmt.Println` / `Printf` / `Print` |
| `go_ignored_error` | Go | High | Go | No | Call result discarded with the blank identifier (`_ = f()`, `v, _ := f()`) |
| `go_todo_comment` | Go | Low | Go | No | `// TODO` / `FIXME` / `HACK` comment |
| `go_god_function` | Go | High | Go | No | Function over the line limit |
| `rust_todo_macro` | Rust | High | Rust | No | `todo!()` call outside test code: panics when reached |
| `rust_unimplemented_macro` | Rust | High | Rust | No | `unimplemented!()` call outside test code: panics when reached |
| `rust_dbg_macro` | Rust | Medium | Rust | No | `dbg!()` debug print outside test code |
| `rust_todo_comment` | Rust | Low | Rust | No | `TODO` / `FIXME` / `HACK` / `XXX` comment outside test code |
<!-- ACTIVE_PATTERN_REGISTRY:END -->

---

## Structural Issues

### 1. Bare Except

**ID:** `bare_except`  
**Severity:** CRITICAL  
**Category:** Error Handling

**Description:**  
Catches all exceptions including SystemExit and KeyboardInterrupt, which should never be caught.
A bare handler is reported once, here; when its body is only `pass` the message
says so (`empty_except` leaves bare handlers alone since v3.10).

**Bad Example:**
```python
try:
    risky_operation()
except:  # ← Catches everything!
    pass
```

**Good Example:**
```python
try:
    risky_operation()
except ValueError as e:  # ← Specific exception
    logger.error(f"Invalid value: {e}")
except IOError as e:
    logger.error(f"I/O error: {e}")
```

**Why It's Bad:**
- Masks critical system signals (Ctrl+C)
- Hides programming errors
- Makes debugging impossible
- Violates Python best practices

**Fix:**
```python
# Catch specific exceptions
except (ValueError, IOError) as e:
    handle_error(e)

# If you must catch all, at least log it
except Exception as e:  # Better than bare except
    logger.exception("Unexpected error")
    raise
```

---

### 2. Mutable Default Arguments

**ID:** `mutable_default_arg`  
**Severity:** CRITICAL when the function mutates the default or lets it escape; otherwise HIGH  
**Category:** Function Definition

**Description:**  
Using mutable objects (list, dict, set) as default arguments creates shared state bugs.
The bug needs the default to be changed or kept: the finding is CRITICAL when the
function mutates the default (a mutating method such as `append` / `update` /
`add`, item or attribute assignment, augmented assignment, deletion) or lets it
escape (returns or yields it, or binds it to another name). A default that is
only read is HIGH ("not mutated here"): still a trap for the next edit.

**Bad Example:**
```python
def add_item(item, items=[]):  # ← Bug!
    items.append(item)
    return items

add_item(1)  # [1]
add_item(2)  # [1, 2] ← Unexpected!
```

**Good Example:**
```python
def add_item(item, items=None):
    if items is None:
        items = []
    items.append(item)
    return items
```

**Why It's Bad:**
- Default argument created once at function definition
- Shared across all calls
- Leads to subtle, hard-to-debug bugs
- Common AI code generation mistake

**Fix:**
```python
def func(arg=None):
    if arg is None:
        arg = []  # Fresh list each call
```

---

### 3. Star Imports

**ID:** `star_import`  
**Severity:** HIGH  
**Category:** Import Statement

**Description:**  
Imports all names from a module, polluting namespace and hiding dependencies.

**Bad Example:**
```python
from os import *
from sys import *

path = "test"  # Which path? os.path or local?
```

**Good Example:**
```python
import os
import sys

path = os.path.join("test", "file.txt")
```

**Why It's Bad:**
- Namespace pollution
- Name conflicts
- Unclear dependencies
- Makes refactoring difficult

**Fix:**
```python
# Specific imports
from os import path, environ

# Or import module
import os
```

---

## Placeholder Indicators

**Declared intent (v3.10).** A one-line body is unfinished only when nothing in
the module says it is meant to be that way. The placeholder patterns read the
same module-level evidence:

- methods of a declared interface and base methods that a subclass in the
  module overrides are contracts, not stubs. An interface is a `Protocol`, or a
  class with an `ABC` base (subscripted or qualified) or `metaclass=ABCMeta` that
  declares at least one method: marked abstract, or raising
  `NotImplementedError`;
- naming `ABC` alone declares nothing (since 3.25.0): when no method of such a
  class has code (`__init__` and other dunder methods aside), its empty methods
  are read as if the base were not there, unless a docstring or comment says that
  doing nothing is meant. **Limit:** beside a method with code, an empty one is
  not reported, because an optional hook (`setup`, `teardown`) and a forgotten
  method look the same in one file;
- an `@overload` line is a signature, also as `t.overload` after
  `import typing as t` (since 3.25.0);
- an override of a module base that returns a constant or `None` is a hook
  implementation; an override that is `pass` or raises is still reported;
- a `property` / `cached_property` / `classmethod` / `staticmethod` returning a
  constant is a declared accessor; a `...` body under another decorator is
  implemented by the decorator;
- `interface_only_class` skips declared interfaces and classes the module
  subclasses.

Only the module is read, so a hierarchy split across modules is not seen.

### 4. Pass Placeholder

**ID:** `pass_placeholder`  
**Severity:** HIGH  
**Category:** Empty Implementation

**Description:**  
Function contains only `pass` statement, indicating incomplete implementation.

**Bad Example:**
```python
def quantum_encode(data):
    """Advanced quantum encoding algorithm."""
    pass  # ← Not implemented!
```

**Good Example:**
```python
def quantum_encode(data):
    """Encode data using quantum algorithm."""
    # Actual implementation
    encoded = apply_quantum_transform(data)
    return encoded
```

**Why It's Bad:**
- Promises functionality that doesn't exist
- Creates false sense of completeness
- Common AI code generation pattern
- Misleading documentation

**Fix:**
```python
# Either implement it:
def quantum_encode(data):
    return actual_implementation(data)

# Or make it explicitly abstract:
from abc import ABC, abstractmethod

class QuantumEncoder(ABC):
    @abstractmethod
    def encode(self, data):
        """Subclasses must implement."""
        pass  # OK in abstract methods
```

---

### 5. Not Implemented Error (v2.6+)

**ID:** `not_implemented`
**Severity:** HIGH
**Category:** Empty Implementation

**Description:**
Function raises `NotImplementedError`, indicating incomplete or interface-only implementation.

**Bad Example:**
```python
def advanced_algorithm(data):
    """State-of-the-art processing."""
    raise NotImplementedError  # ← Not implemented!
```

**Good Example:**
```python
# Either implement it:
def advanced_algorithm(data):
    """Process data using XYZ algorithm."""
    result = actual_processing(data)
    return result

# Or use ABC for interfaces:
from abc import ABC, abstractmethod

class DataProcessor(ABC):
    @abstractmethod
    def process(self, data):
        """Subclasses must implement."""
        raise NotImplementedError  # OK in abstract methods
```

**Why It's Bad:**
- Promises functionality without delivering
- Crashes at runtime if called
- Common AI code generation placeholder
- Should use ABC for proper interfaces

---

### 6. Empty Exception Handler (v2.6+)

**ID:** `empty_except`
**Severity:** MEDIUM (LOW for an `ImportError` / `ModuleNotFoundError` optional-dependency guard)
**Category:** Error Handling

**Description:**
A typed exception handler catches errors but does nothing (`except ValueError: pass`),
silently swallowing them. A bare `except: pass` is reported once, by `bare_except`.

**Bad Example:**
```python
try:
    critical_operation()
except ValueError:
    pass  # ← Errors silently ignored!
except IOError:
    pass  # ← No logging, no handling!
```

**Good Example:**
```python
try:
    critical_operation()
except ValueError as e:
    logger.warning(f"Invalid value: {e}")
    use_default_value()
except IOError as e:
    logger.error(f"I/O error: {e}")
    raise  # Re-raise if can't handle
```

**Why It's Bad:**
- Silently ignores errors
- Makes debugging impossible
- Hides critical failures
- Violates error handling best practices
- Even worse than bare except

**Fix:**
```python
except ValueError as e:
    logger.error(f"Error: {e}")
    # Take corrective action
```

---

### 7. Return None Placeholder (v2.6+)

**ID:** `return_none_placeholder`
**Severity:** MEDIUM
**Category:** Empty Implementation

**Description:**
Function only returns `None` with no other logic, indicating placeholder implementation.

**Bad Example:**
```python
def calculate_result(x, y):
    """Compute advanced calculation."""
    return None  # ← Not implemented!
```

**Good Example:**
```python
def calculate_result(x, y):
    """Compute sum of x and y."""
    return x + y
```

**Why It's Concerning:**
- Indicates incomplete implementation
- Misleading function signature
- May cause None-related errors downstream
- Common AI placeholder pattern

**Exclusions (v3.7.4):**
- `@abstractmethod` decorated methods — skipped (correct ABC contract)
- Return annotation is `Optional[T]` or `T | None` — skipped (intentional Null Object pattern)

---

### 8. Interface-Only Class (v2.6+)

**ID:** `interface_only_class`
**Severity:** HIGH
**Category:** Empty Implementation

**Description:**
Class where ≥50% of non-dunder, non-abstract methods have placeholder bodies (`pass`, `...`, `return None`, `raise`), indicating an incomplete implementation masquerading as a class.

**Bad Example:**
```python
class DataProcessor:
    """Advanced data processing system."""

    def load(self):
        pass

    def validate(self):
        pass

    def process(self):
        pass

    def save(self):
        pass
    # 4/4 methods are placeholders = 100% placeholder class!
```

**Good Example:**
```python
# Option 1: Implement the methods
class DataProcessor:
    def load(self):
        self.data = read_file()

    def process(self):
        return transform(self.data)

# Option 2: Declare an interface: mark the methods, naming ABC alone is not enough
from abc import ABC, abstractmethod

class DataProcessor(ABC):
    @abstractmethod
    def load(self):
        """Load data from source."""
        pass  # OK in abstract methods

    @abstractmethod
    def process(self):
        """Process loaded data."""
        pass  # OK in abstract methods
```

**Why It's Bad:**
- Fake implementation with no functionality
- Misleads about class capabilities
- Common AI code scaffolding pattern

**Exclusions (v3.7.4):** `@abstractmethod` decorated methods are not counted as placeholders — a pure ABC with all abstract methods is a valid interface definition and will not trigger this pattern.

---

### 9. Ellipsis Placeholder

**ID:** `ellipsis_placeholder`  
**Severity:** HIGH  
**Category:** Empty Implementation

**Description:**  
Function contains only `...` (ellipsis), another form of incomplete implementation.

**Bad Example:**
```python
def transform(x):
    """Transform data."""
    ...  # ← Not implemented!
```

**Good Example:**
```python
def transform(x):
    """Transform data by doubling."""
    return x * 2
```

**Why It's Bad:**
- Same issues as `pass` placeholder
- Valid in type stubs (.pyi) but not in implementation
- AI generators use this for "to be implemented" code

**Exclusion (v3.7.4):** `@abstractmethod` decorated methods are skipped — `def method(self) -> None: ...` in an ABC is the correct Python interface idiom.

---

### 6. TODO Comment

**ID:** `todo_comment`  
**Severity:** MEDIUM  
**Category:** Technical Debt

**Description:**  
Comment indicating incomplete work.

**Example:**
```python
def process_data(data):
    # TODO: implement validation
    return data
```

**Why It's Concerning:**
- Indicates unfinished work
- May hide missing functionality
- Should be tracked in issue tracker instead

**Fix:**
- Implement the TODO
- Or create a ticket and reference it:
  ```python
  # See issue #123 for validation requirements
  ```

---

### 7. FIXME Comment

**ID:** `fixme_comment`  
**Severity:** MEDIUM  
**Category:** Technical Debt

**Description:**  
Comment indicating known issues that need fixing.

**Example:**
```python
def calculate():
    # FIXME: This breaks on negative numbers
    return value / 2
```

**Why It's Concerning:**
- Acknowledges bugs but doesn't fix them
- Technical debt marker
- May indicate rushed AI-generated code

---

### 8. XXX Comment

**ID:** `xxx_comment`  
**Severity:** LOW  
**Category:** Code Smell

**Description:**  
Comment indicating problematic code that needs attention.

**Example:**
```python
def process():
    # XXX: This is hacky, find better solution
    return quick_fix()
```

---

### 9. HACK Comment

**ID:** `hack_comment`  
**Severity:** HIGH  
**Category:** Technical Debt

**Description:**  
Comment explicitly marking code as a hack or workaround.

**Example:**
```python
def workaround():
    # HACK: Temporary fix for production
    return dirty_solution()
```

**Why It's Concerning:**
- Explicitly acknowledges poor quality
- Should be refactored properly
- May indicate AI taking shortcuts

---

## Cross-Language Mistakes

`js_push`, `java_equals`, `ruby_each`, and `csharp_length` are reported only when the
receiver is proven to be a Python built-in: a built-in literal, or a name bound exactly
once in the same scope, by a top-level statement before the use, to a built-in literal
or an unshadowed built-in constructor (`list()`, `str()`, ...). On a built-in these
members do not exist, so the call fails at run time. A parameter, an attribute
(`self.pool.push(x)`), a factory result, or a name bound in a branch or rebound is not
proven and is not reported: many real APIs are called `push` or `equals`
(pandas `DataFrame.equals`, SymPy). `go_println` and `php_strlen` match the call itself.

### 10. JavaScript Array Push

**ID:** `js_push`  
**Severity:** HIGH  
**Category:** Cross-Language Contamination

**Description:**  
Using JavaScript's `.push()` method instead of Python's `.append()`.

**Bad Example:**
```python
items = []
items.push(1)  # ← This is JavaScript!
```

**Good Example:**
```python
items = []
items.append(1)  # ← Python way
```

**Why It Happens:**
- AI trained on multiple languages
- Copy-paste from JavaScript examples
- Lack of language-specific validation

**Not reported:**
```python
self.pool.push(item)   # an attribute: its type is not proven
def add(stack, x):
    stack.push(x)      # a parameter: its type is not proven
```

**Auto-fix:** `--fix` rewrites the reported `.push(` to `.append(` (that occurrence only).

---

### 11. Java Equals Method

**ID:** `java_equals`  
**Severity:** HIGH  
**Category:** Cross-Language Contamination

**Description:**  
Using Java's `.equals()` method instead of Python's `==` operator.

**Bad Example:**
```python
name = "slop"
if name.equals(other):  # ← Java! str has no .equals()
    print("equal")
```

**Good Example:**
```python
name = "slop"
if name == other:  # ← Python way
    print("equal")
```

---

## Pattern Detection Process

### 1. AST Walking
```python
for node in ast.walk(tree):
    if isinstance(node, ast.ExceptHandler):
        if node.type is None:  # Bare except
            report_issue()
```

### 2. Content Scanning
```python
if re.search(r'#\s*TODO', content):
    report_issue()
```

### 3. Context Analysis
```python
# Check if in abstract method
if has_decorator(node, 'abstractmethod'):
    skip_pass_placeholder()  # OK in ABC
```

---

## Configuration

### Disabling Patterns

```yaml
# .slopconfig.yaml
patterns:
  disabled:
    - "todo_comment"      # Allow TODO comments
    - "fixme_comment"     # Allow FIXME comments
    - "xxx_comment"       # Allow XXX comments
```

The same ids work on the command line (`--disable todo_comment`); an unknown id there is
an error (exit code 2), and `--list-patterns` prints the Python ids.

---

## Pattern Scoring

### Severity Weights

```python
severity_weights = {
    "critical": 10.0,  # Bare except, mutable defaults
    "high": 5.0,       # Empty functions, cross-language
    "medium": 2.0,     # TODO/FIXME comments
    "low": 1.0         # Minor issues
}
```

### Penalty Calculation

```python
pattern_penalty = sum(
    severity_weights[issue.severity]
    for issue in issues
)
pattern_penalty = min(pattern_penalty, 50)  # Cap at 50 points
```

A `deep_nesting` finding at the same function location as a `nested_complexity`
finding adds no penalty: `nested_complexity` is that deep nesting plus a
complexity condition, so the construct is charged once (10, not 15). Both
findings are reported, and `nested_complexity` still counts as CRITICAL for
purity. `god_function` (length or its own complexity limit) keeps its penalty.
Import findings are reported on every line but do not all add:
`provider_conflict` and `runtime_unavailable_dependency` seen only in the
analyzer's own environment add nothing, and each import rule adds once per file
and package, however many lines import it (since 3.24;
[MATH_MODELS.md](MATH_MODELS.md#pattern-severity-penalties-added-after-the-0-100-base-deficit)).

---

## Adding Custom Patterns

### Example: Custom Pattern

```python
import ast

from slop_detector.patterns.base import ASTPattern, Axis, Severity


class PrintCallPattern(ASTPattern):
    id = "print_call"
    severity = Severity.LOW
    axis = Axis.NOISE
    message = "print() call left in library code"

    def check_node(self, node, file, content):
        # Called for every AST node; return an Issue, a list of Issues, or None.
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print":
            return self.create_issue_from_node(node, file, suggestion="Use logging instead")
        return None
```

### Register Pattern

```python
detector = SlopDetector()
detector.pattern_registry.register(PrintCallPattern())
```

---

## Pattern Summary Table

The current table, with severity, language, and auto-fix for every active rule, is the
[Quick Reference](#quick-reference) at the top of this page.

`--fix` is deprecated (3.19): its line edits are never verified. `--fix --dry-run`
shows which findings have a registered patcher. An edit set that does not parse,
or a file that is not UTF-8, is left as it was. For a fix that is checked, use
`snapshot` before it and `prove` after it ([AI_WORK_ORDER.md](AI_WORK_ORDER.md)).

---

## References

- [Python AST Documentation](https://docs.python.org/3/library/ast.html)
- [PEP 8 - Style Guide](https://pep8.org/)
- [Architecture Documentation](ARCHITECTURE.md)

---

## Python Advanced

Patterns added in v2.8.0, using Python `ast` module for structural analysis.

### god_function

**Severity:** HIGH when too complex; a long function that is not: LOW (complexity 4-5) or MEDIUM (6-10) | **Axis:** STYLE

Reported when `cyclomatic_complexity > 10`, or when `logic_lines > 50` and
`cyclomatic_complexity >= 4`: a long function with complexity 1-3 (argparse
tables, config blocks) is declarative setup and is not reported. Both limits can
be changed per function with `patterns.god_function.domain_overrides`.
Logic lines are Python logical lines: one per statement (and `except` clause),
so a dict literal, SQL string or call spread over many physical lines counts
once; docstrings are excluded. 50 is pylint's too-many-statements default.
Cyclomatic complexity = `1 + count(If, For, While, AsyncFor, ExceptHandler, With, AsyncWith)`
plus one for each extra operand of an `and` / `or`.
God functions are primary carriers of slop: they combine unrelated responsibilities
and resist meaningful testing.

```python
# Flagged:
def do_everything(data, config, user, db, cache, logger):  # 200 lines, complexity 15
    ...

# Fix: break into single-responsibility functions
```

---

### dead_code

**Severity:** MEDIUM | **Axis:** QUALITY

Statements following a terminal node (`return`, `raise`, `break`, `continue`) in any
block — including `orelse`, `finalbody`, and exception handler bodies.

```python
# Flagged:
def process(x):
    return x * 2
    print("done")  # never reached
```

---

### deep_nesting

**Severity:** HIGH | **Axis:** STYLE

Control-flow nesting depth > 4 within a single function.
Depth rises for `if`, `for`, `while`, `async for` and `except` blocks (SonarSource
Cognitive Complexity nesting rules); a `try` body or a `with` block is not a level.
An `elif` is part of its `if`, not a nested level (an `if` written under `else:` is
nested); `nested_complexity` uses the same depth.

```python
# Flagged (depth 5; the try and with add no level):
for item in data:
    if item:
        for sub in item:
            if sub:
                try:
                    with lock:
                        if sub.valid:  # depth 5
                            ...
```

---

### lint_escape

**Severity:** HIGH / MEDIUM / LOW | **Axis:** QUALITY

Detects lint and type suppression comments. Three sub-signals:

| Comment | Severity | Rationale |
|---|---|---|
| `# noqa` (bare) | HIGH | Silences ALL warnings — no documentation of what or why |
| `# noqa: CODE` | LOW | Targeted — legitimate in some cases |
| `# type: ignore` | MEDIUM | Hides real type errors from static analysis |
| `# pylint: disable=` | MEDIUM | Inline disables harder to audit than config entries |

Since 3.20 only real comments count: the rule reads Python's comment tokens,
so a suppression after code on the same line is found even when the line
contains a string, and the same text inside a string is not a comment. A file
that cannot be tokenized falls back to the line rule of 3.19.

---

## Phantom Import

*Full documentation: [PHANTOM_IMPORT.md](PHANTOM_IMPORT.md)*

### phantom_import

**Severity:** HIGH at most (3.18; CRITICAL before) | **Axis:** QUALITY | **Added:** v2.9.0

An import that no installed distribution, dependency declaration or known
provider supplies. That is what an invented package name looks like, and also
what a real package looks like that is new, private, or missing from the
declarations and the shipped mapping; the finding states what was observed,
not that the package does not exist or that an AI wrote the import. Its
suggestion asks which package was meant before anything is installed or
declared.

Since 3.18 an import is judged by the distribution that provides it and where
that evidence comes from: a declared `Pillow` provides `PIL`, the project's own
virtual environment (a directory with `pyvenv.cfg` directly in the project
root) is read as files, and every import finding carries `evidence`. A provider that is known
but not declared, or a well-known import name listed in `config/known_deps.yaml`
whose distribution was not identified (3.18.2), is `undeclared_dependency`, a declared one that is not
installed `runtime_unavailable_dependency` (or `declared_outside_primary_metadata`
when declared only outside `pyproject.toml`), and an installed module from a
different distribution than the declared one `provider_conflict`.
A well-known top-level name says nothing about a dotted submodule (3.19): a
missing submodule under a namespace marked in `known_deps.yaml` (`google`,
`azure`) is `phantom_import` HIGH again, other dotted imports of a well-known
name stay `undeclared_dependency`. An import whose provider could not be
identified says so ("Provider not identified ..."), not that it is absent (3.20).

Relative imports (`from . import x`) are not checked by this rule, and neither
are the names they ask for (`from .x import f` with no `f` in `x`).

```python
# HIGH (no provider known, not declared):
import tensorflow_magic
from requests_async_v2 import get

# OK:
import numpy                   # installed or declared
from os import path            # stdlib
from . import utils            # relative: not checked
```

The resolution order, the JSON evidence, the unverified imports and the limits
are in [PHANTOM_IMPORT.md](PHANTOM_IMPORT.md); the design is in
[IMPORT_PROVIDER_RESOLUTION.md](IMPORT_PROVIDER_RESOLUTION.md).

---

## Clone Detection

*Added: v3.1.0*

### exact_duplicate_pair

**Severity:** HIGH | **Axis:** STRUCTURE

Detects exact duplicate functions inside the same file. Two functions are
duplicates when their bodies are identical after normalizing local variable
names and parameter names. This catches copy-paste logic even when the
author renamed `tally` to `marker` or `readings` to `bucket`. The function name,
leading docstring, decorators and annotations are not part of the comparison;
operators, call targets, attributes and constants are, and `def` and
`async def` bodies are never the same. The cross-file duplicate report
(`--cross-file`) uses the same body identity and the same size floor
(`slop_detector.clone_identity`).

This is a strict detector. It does **not** try to infer semantic similarity.
A body needs at least 8 semantic AST nodes (context and operator nodes not
counted) to be a candidate, so `pass`, `raise NotImplementedError`,
`return <constant or name>` and a single delegating call such as
`return self._inner.get(key)` are not reported. The floor is a
precision-oriented value derived from the current multi-repository dogfood
corpus, not a universal constant.

`visit_*` methods of one class whose shared body is at most three call
statements including `generic_visit` (visitor protocol glue) are not reported.
Same bodies across classes, without the `visit_` prefix, or with other logic
are.

### function_clone_cluster

**Severity:** HIGH (CRITICAL for 6 or more functions) | **Axis:** QUALITY

Detects clusters of near-identical function bodies — the most common structural
sign of AI-generated code that was copy-pasted instead of abstracted.

Detection uses 30-dim normalized AST node-type histograms and Jensen-Shannon
Divergence (JSD). Functions with pairwise JSD < 0.05 are grouped into a clone
cluster via BFS connected components.

**Dispatcher exemptions** (not flagged):
- Functions dispatched via a dict lookup table (≥40% of group referenced)
- Functions sharing a naming prefix ≥3 chars at ≥80% uniformity (`cmd_*`, `handle_*`)
- FastAPI / Flask route files (module-level `app` or `router` assignment)
- `@abstractmethod` stubs (excluded from histogram before clustering)

**Not fragments** (left out before a group is sized, v3.10):
- dunder methods: their shape follows the protocol (`__and__` / `__or__` / `__xor__`)
- names the module defines more than once: one operation implemented per class
  (an override in each subclass) or per decorator closure

A group still at the threshold after that is reported with its remaining size
and members. Polymorphism across files (one provider class per file) is not
visible to a module rule and can still be reported. Exact copies are
`exact_duplicate_pair`'s.

```python
# Flagged: clone cluster (similarity 0.92)
def process_user(user):
    result = []
    for item in user.items:
        if item.active:
            result.append(item.value)
    return result

def process_order(order):
    result = []
    for item in order.items:    # Nearly identical body
        if item.active:
            result.append(item.value)
    return result

# Fix: extract the shared logic
def _collect_active_values(container):
    return [item.value for item in container.items if item.active]
```

---

### placeholder_variable_naming

**Severity:** HIGH | **Axis:** QUALITY | **Added:** v3.1.0

Detects placeholder variable names in production code: `x`, `y`, `z`, `tmp`,
`temp`, `dummy`, `foo`, `bar`, `baz`, `data2`, `result2`, etc. Single-letter
variables in loops are excluded (standard Python idiom).

```python
# Flagged:
tmp = fetch_user()
result2 = process(tmp)

# OK:
user = fetch_user()
processed = process(user)
```

---

### return_constant_stub

**Severity:** HIGH | **Axis:** QUALITY | **Added:** v3.1.0

Function always returns the same constant regardless of input — a classic stub
pattern. Statements in front of the return that only log, print or `pass` do
not count as an implementation; a log call whose arguments call anything but a
pure builtin (`len`, `str`, ...) does. Excludes dunder methods that answer with
a constant (`__bool__`, `__len__`, ...), abstract methods and declared intent
(contract methods, overrides of a module base, properties and other accessors).

```python
# Flagged:
def calculate_score(metrics):
    """Complex scoring algorithm."""
    return 42   # always 42 regardless of input


# Flagged (v3.12.0): logging does not make it an implementation
def score(self, charge):
    logger.debug("screening %s", charge.customer_id)
    return 0.0

# OK: an override of a module base answering a question
class Base:
    def enabled(self):
        return load_flag()

class Disabled(Base):
    def enabled(self):
        return False
```

---

### ignored_parameter

**Severity:** MEDIUM | **Axis:** QUALITY | **Added:** v3.12.0

A parameter the function never reads, so it cannot shape the result. Reported:
an option (a parameter with a default) that is never read, and any unused
parameter of a top-level function whose returned values are literals reading
no name (`return True`, `return {...}`). A log line, a nested function reading
the outer parameter, and `del name` count as uses; a nested scope that binds the
same name does not. A `locals()` / `vars()` snapshot that reaches the result, a
call or a stored value counts as a use of every parameter (3.18.2); a dropped
snapshot does not, and `eval` / `exec` leave every input undecided, so the
function is not reported.

Not reported: `self`/`cls`,
`_`-prefixed names, `*args`/`**kwargs`, dunder methods, stub bodies (reported
by the placeholder patterns), decorated functions, contracts and overrides,
callbacks registered by value, methods of a class with an outside base, sibling
methods taking the same parameters (handlers dispatched by name), parameters
the docstring says are kept (legacy, compatibility, unused, deprecated),
positional parameters of functions returning nothing, nested functions and
methods answering with a literal, and command handlers returning exit codes.

```python
# Flagged:
def find_seed_matches(mirna_seq, utr_seq, seed_type="7mer-m8"):
    """Seed types: 8mer, 7mer-m8, 7mer-A1, 6mer."""
    return scan(mirna_seq[1:8], utr_seq)   # seed_type is never read

# OK: kept on purpose, and said so
def get_all_assemblies(file_format=""):
    """file_format: a legacy parameter left to avoid breaking changes."""
    return fetch()
```

---

### failure_as_success

**Severity:** HIGH | **Axis:** QUALITY | **Added:** v3.12.0

A handler that catches everything (bare `except`, `Exception`, `BaseException`)
and, after nothing but logging, returns the same result as the `try` body's
only `return`: the same constant, the same expression over names the `try` body
neither rebinds nor fills (`x = ...`, `x[k] = ...`, `x.append(...)`), or a dict
with the same success status (`"up"`, `"ok"`, ...). The result then does not
depend on whether the work happened.

Not reported:
- a `try` body with several returns: its last is usually the default answer
  ("deny", "not found"), and answering an error with that default is a choice;
- `except Exception: return True` after a `try` that returns something else
  (fail-open or fail-closed decisions);
- a catch-all beside a handler that raises or returns a failure: the `try`
  classifies its errors;
- failure values (`False`, `None`, empty, `{"success": False, ...}`), narrow
  exceptions with a fallback, and re-raises.

```python
# Flagged:
def export_csv(records, path):
    try:
        write_rows(path, records)
        return len(records)
    except Exception:
        logger.error("export failed")
        return len(records)

# OK: a narrow exception with a documented fallback
def safe_predict(model, features):
    try:
        return model.predict(features)
    except (ValueError, OverflowError):
        return 0.5
```

---

### return_input_stub

**Severity:** MEDIUM | **Axis:** QUALITY | **Added:** v3.12.0

Function only logs (or prints) and then returns one of its arguments
unchanged, so none of the promised work happens. A bare `return value` with
nothing in front of it (an identity function, a default hook) is not reported,
and declared intent is honoured as for `return_constant_stub`.

```python
# Flagged:
def normalize(records):
    """Lower-case emails and convert timestamps to UTC."""
    logger.info("normalizing %d records", len(records))
    return records

# OK:
def identity(value):
    return value
```

---

## JavaScript / TypeScript

*Added: v3.4.0 — `.js`, `.ts`, `.jsx`, `.tsx` files. Uses tree-sitter when the `js` extra is
installed and a regex fallback otherwise. Both use the same ids and severities, but the
regex fallback cannot measure `js_god_function`, `js_dead_code` or complexity;
`scan_coverage.analysis_modes` lists them as `not_measured` and the reports say so.*

| ID | Severity | What it flags |
|---|---|---|
| `js_var_usage` | MEDIUM | `var` declaration (use `let` / `const`) |
| `js_console_log` | LOW | `console.log` / `warn` / `error` / `info` left in code |
| `js_any_type` | HIGH | TypeScript `any` type: erases type information |
| `js_empty_arrow` | MEDIUM | Arrow function with an empty body |
| `js_double_equals` | MEDIUM | Loose equality `==` instead of `===` |
| `js_god_function` | HIGH | Function over 50 lines or cyclomatic complexity 10 |
| `js_dead_code` | MEDIUM | Statement after `return` / `throw` / `break` |
| `js_callback_hell` | HIGH | Nesting deeper than 4 levels |

`js_callback_hell` is one finding per file. With tree-sitter it is placed at the
start of the first function (source order) that reaches the file's maximum
nesting; in regex mode at the first line where the counted nesting reaches its
maximum (the regex counts braces and does not know functions). Function names in
messages and `function_metrics` come from the function itself or, for a
function expression or arrow function assigned to a variable, from that
variable (`const run = () => {}` is `run`); otherwise `(anonymous)`.

---

## Go

*Added: v3.5.0 — `.go` files. Since 3.23.2 the `go` extra (Python 3.10+) reads
them from the tree-sitter-go syntax tree; without it, and for a file the parser
cannot read, a regex reader reports the same rules by text match, and the
result says which reader ran and why (`fallback_reason`). Rule ids, severities
and scores are the same for both readers; the regex reader's messages say that
they come from a text match.*

| ID | Severity | What it flags (syntax tree) |
|---|---|---|
| `go_empty_func` | HIGH | A function or method declaration with a body and no statements (comments allowed). Declarations without a body and function literals are not reported. |
| `go_panic` | MEDIUM, CRITICAL from the 3rd `panic()` in a file | A call to `panic(...)`, unless the function declares its own `panic` |
| `go_fmt_print` | MEDIUM | `fmt.Print` / `Println` / `Printf` through the file's `fmt` import (an alias too), or `fmt.Fprint*(os.Stdout, ...)`. Writes to another writer or to stderr are not reported. |
| `go_ignored_error` | HIGH | A call whose result goes to the blank identifier: `_ = f()`, `v, _ := f()`, `v, _ = f()`, `var _ = f()`. Not `_ = x`, `v, _ = m[k]`, `x.(T)`, `<-ch`, `(T)(x)`, or a typed `var _ T = ...` |
| `go_todo_comment` | LOW | `// TODO` / `FIXME` / `HACK` comment |
| `go_god_function` | HIGH | A function or method declaration over 60 lines, signature to closing brace |

What syntax alone does not establish, so the findings do not claim it:

- a discarded value is not necessarily an error (`go_ignored_error` keeps its name and severity);
- a call-shaped conversion (`io.Writer(nil)`) looks like a call; telling them apart needs types;
- an empty method may be an intentional no-op implementing an interface;
- output to standard output is not necessarily debugging (`package main` output is reported too);
- `panic` and the `fmt` and `os` names are checked against declarations in the enclosing
  function only: a local declaration anywhere in the function hides every use of the name in it
  (a missed finding, never an extra one), and package-level declarations are not resolved;
- a `panic` is critical from the third in a file, so its severity depends on the panics before it;
- syntax the parser does not support yet sends the whole file to the regex reader; what
  that covers depends on the tree-sitter-go version: the oldest the `go` extra allows
  (0.23.0) also does not read generic type aliases (`type A[T any] = B[T]`, Go 1.24),
  which 0.25.0 reads.

```go
// go_ignored_error:
_ = os.Remove(tmpFile)     // the call's result is discarded; it is an error here

// Fix:
if err := os.Remove(tmpFile); err != nil {
    log.Printf("failed to remove temp file: %v", err)
}
```

---

## Rust

*Added: v3.16.1 - `.rs` files. A token scanner reads them on any install and
measures every rule; the `rust` extra adds tree-sitter-rust on Python 3.10+
(it installs nothing on 3.8/3.9). Both readers report the same findings, and
`scan_coverage.analysis_modes` says which one ran.*

| ID | Severity | What it flags |
|---|---|---|
| `rust_todo_macro` | HIGH | `todo!()` left in the code: it panics when reached |
| `rust_unimplemented_macro` | HIGH | `unimplemented!()` left in the code: it panics when reached |
| `rust_dbg_macro` | MEDIUM | `dbg!()` debug print left in the code |
| `rust_todo_comment` | LOW | `TODO` / `FIXME` / `HACK` / `XXX` comment (reported, not scored) |

What is not reported:

- a call inside a string, a comment or a `macro_rules!` body (it is not a call);
- test code: items under `#[cfg(test)]`, `#[test]` or an attribute ending in `::test`;
- files under Cargo's `target/` (skipped for Rust files, listed as excluded in scan coverage).

File score: a stub call (`todo!()`, `unimplemented!()`) weighs 25 points and a
`dbg!()` call 5 per 100 lines, a file shorter than 100 lines counting as 100,
plus the logic density penalty. One stub call alone is 25 points in any file
and does not fail `--ci-mode hard`; three in a short file reach the critical band.

```rust
// rust_todo_macro:
pub fn parse(input: &str) -> Config {
    todo!()                      // panics when called
}

// Fix: implement the code path, or return an error the caller can handle
pub fn parse(input: &str) -> Result<Config, ParseError> {
    Err(ParseError::Unsupported)
}
```

---
**Contact:** info@flamehaven.space
