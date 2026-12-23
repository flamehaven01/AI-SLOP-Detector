# Runtime Schema Validation — Technical Reference

> **Version:** 3.23.0
> **Last Reviewed:** 2026-12-07 (checked against `config.py`, `models.py`, `history.py` and the extension's `schema.ts`)

Four independent validation layers protect the analysis pipeline from malformed data
propagating silently into the GQG scorer, the advisory self-calibration report, or the
VS Code extension UI.

---

## Why Runtime Validation

The GQG weighted geometric mean formula computes `log(max(1e-4, dim_i))` for each of the
four metric dimensions. If any dimension arrives as a wrong type or out-of-range value —
from a malformed `.slopconfig.yaml`, a calculation edge case, or a CLI version mismatch —
the formula either raises `TypeError` with no useful context or silently produces `NaN /
-inf`, which then corrupts every downstream output (deficit score, status classification,
history DB record, and the self-calibration report).

The guards described below ensure that **by the time any value reaches the formula,
its range and type are structurally guaranteed.**

---

## Layer 1 — Config Boundary (`config.py`)

**Trigger:** loading the config file named by `SLOP_CONFIG`, `--config`, or the
auto-detected `.slopconfig.yaml` (project root, or next to a single file).

**Order:** load YAML → validate every key the detector reads → merge the raw
values as written into the defaults. The validated models are not merged, so no
schema default is added to a partial config.

**Standard library only:** the check does not need pydantic, so it behaves the
same in every environment.

**Strict:** values are not coerced. `"10"` is not an integer and `true` is not a
number; an integer is accepted where a float is expected.

### Checked keys

| Section | Keys and constraints |
|---|---|
| `thresholds.ldr` | `excellent`, `good`, `acceptable`, `warning`, `critical`: float in `[0, 1]` |
| `weights` | `ldr`, `inflation`, `ddc`, `purity`: float in `[0, 1]` |
| `ignore`, `phantom_import_allowlist` | list of strings |
| `exceptions.abc_interface` | `enabled`: bool; `penalty_reduction`: float in `[0, 1]`, the share of a declaration line that counts as logic (default 1.0; 0.5 until 3.23.2) |
| `exceptions.config_files` | `enabled`: bool; `patterns`: list of strings |
| `advanced` | bools (`use_radon`, `weighted_analysis`, `analysis_cache_enabled`, `patterns_only`, `js_hollow_enabled`); ints (`exact_topology_ceiling`, `churn_commit_window`, `hotspot_limit`); strings (`analysis_cache_db`, `coverage_data_file`); `topology_mode_above_ceiling` is `deterministic_approximate` or `exact`; `hotspot_weights.*` float >= 0 |
| `architecture` | `enabled`: bool; `preset`: string; `layers`: list of `{name: str, patterns: [str], can_import?: [str], cannot_import?: [str]}` |
| `patterns.disabled` | list of strings |
| `patterns.god_function` | `complexity_threshold`, `lines_threshold`: int >= 1; each `domain_overrides` entry needs `function_pattern` (str) and both thresholds |
| `patterns.nested_complexity` | `depth_threshold`, `cc_threshold`: int >= 1; each `domain_overrides` entry needs `function_pattern` (str) |

Keys that never had an effect (`patterns.severity_threshold`, ...) are accepted
with a warning; unknown keys are accepted.

### Refused before any analysis

Each raises `ConfigError` (a `ValueError`):

- a named config file (`SLOP_CONFIG` or `--config`) that does not exist or cannot be read;
- text that is not valid YAML, or a top level that is not a mapping;
- any checked key with the wrong type, range or allowed value.

An empty file means defaults, and a null value leaves its key at the default.

### Error Output

The message names the file, each key path and the expected type; it does not
repeat the values (a config may hold paths or other private data):

```
.slopconfig.yaml: invalid configuration
  - thresholds.ldr.good: Input should be a valid number
  - patterns.god_function.complexity_threshold: Input should be a valid integer
```

All problems are reported at once.

### What it Protects

- A wrong-typed value used to fail every file at analysis time, so the run
  read as an empty, clean project; it now stops at startup.
- A mistyped `--config` path used to run silently on defaults.

---

## Layer 2 — Computed Metric Results (`models.py`)

**Trigger:** dataclass instantiation (`__post_init__`).

These guard *computed* values produced by the LDR, Inflation, and DDC calculators.
An out-of-range value here indicates a calculation bug — the guard clamps and logs
a `WARNING` so the analysis continues while the anomaly is observable.

### `LDRResult.__post_init__`

```
Condition:  ldr_score < 0.0 or ldr_score > 1.0
Action:     ldr_score = max(0.0, min(1.0, ldr_score))
Log:        WARNING  LDRResult.ldr_score 1.2300 out of [0,1] — clamped
```

**Why `[0, 1]`:** LDR is defined as `logic_lines / total_lines`. Values outside `[0, 1]`
are a calculation invariant violation. Unclamped, they produce `log(1.2) > 0`, which
makes GQG exceed 1.0 and drives `deficit_score` negative.

### `InflationResult.__post_init__`

```
Condition:  inflation_score < 0.0
Action:     inflation_score = 0.0
Log:        WARNING  InflationResult.inflation_score -0.0500 below 0 — clamped
```

**Why `[0, 10]`:** Inflation is `min(jargon_density × complexity_modifier × 10, 10)`
(see [MATH_MODELS.md](MATH_MODELS.md)). Negative values are impossible by definition;
the guard keeps an edge case from reaching the score.

### `DDCResult.__post_init__`

```
Condition:  usage_ratio < 0.0 or usage_ratio > 1.0
Action:     usage_ratio = max(0.0, min(1.0, usage_ratio))
Log:        WARNING  DDCResult.usage_ratio 1.0500 out of [0,1] — clamped
```

`scored_usage_ratio` is always derived here from `usage_ratio` and
`runtime_import_count` ([MATH_MODELS.md](MATH_MODELS.md#3-deep-dependency-check-ddc)).

**Why `[0, 1]`:** DDC is `actually_used / total_imported`. Values > 1 are impossible
(more used than imported) but can appear when annotation-only import accounting has a
rounding edge case. `log(1.05)` in GQG produces a positive contribution, distorting the
score upward.

---

## Layer 3 — History DB Insertion (`history.py`)

**Trigger:** `HistoryEntry.__post_init__` — fires before `_insert()` writes to SQLite.

The history database is the input of the advisory self-calibration report
(`--self-calibrate`). A single out-of-range record could shift the weight candidate it
recommends. The report never writes weights, but a person reading it should not be
misled by a corrupt row.

### Field-Level Guards

| Field | Guard | Rationale |
|---|---|---|
| `deficit_score` | `max(0.0, x)` | Score is always non-negative by GQG construction |
| `ldr_score` | `max(0.0, min(1.0, x))` | Same as Layer 2 |
| `inflation_score` | `max(0.0, x)` | Non-negative by definition |
| `ddc_usage_ratio` | `max(0.0, min(1.0, x))` | Ratio, always `[0, 1]` |

Since history schema v7 (3.16.2) a metric that was not measured (a JS/TS, Go or Rust
row has no LDR, inflation or DDC) is stored as NULL; the guards leave NULL as it is.
| `n_critical_patterns` | `max(0, x)` | Count cannot be negative |
| `pattern_count` | `max(0, x)` | Count cannot be negative |

### `fired_rules` JSON Validation

```python
# fired_rules: Optional[str] = None
# Format: '{"pattern_id": count, ...}'
```

`fired_rules` is stored as a JSON string and parsed on read by the per-rule FP rate
tracker of the self-calibration report. If the string is malformed (e.g., truncated by an earlier crash), silent
`None` on read would drop all FP candidate events for that file — skewing calibration.

**Guard:** `json.loads(self.fired_rules)` is called in `__post_init__`. Raises
`ValueError: HistoryEntry.fired_rules must be valid JSON: ...` at insertion time so the
problem is caught immediately, not silently swallowed on the next calibration run.

---

## Layer 4 — VS Code Extension Boundary (`schema.ts`)

**Trigger:** After `JSON.parse(stdout)` in `runSlopDetector()` — before any field access.

**Implementation:** `parseSlopReport(data: unknown): ParseResult<ISlopReport>`

Returns a discriminated union — never throws:

```typescript
type ParseResult<T> =
    | { ok: true;  value: T }
    | { ok: false; error: SchemaError };

interface SchemaError { field: string; expected: string; got: string; }
```

`runSlopDetector()` calls `parseSlopReport()` and throws a `Error` on `ok: false` with
the exact field path, expected type, and actual type — surfaced as a VS Code error
notification with a version-check hint.

### Validated Fields

| Field | Validation |
|---|---|
| `file_path` | `typeof === "string"` |
| `deficit_score` | `typeof === "number"` |
| `status` | membership in `Set<SlopStatus>` (5 known values) |
| `ldr` / `inflation` / `ddc` | non-null object |
| `ldr.ldr_score` | `typeof === "number"` (protects `.toFixed()` in UI) |
| `warnings` / `pattern_issues` | `Array.isArray()` |
| `pattern_issues[i].{pattern_id,severity,message}` | `typeof === "string"` |
| `pattern_issues[i].line` | `typeof === "number"` |

Optional fields (`docstring_inflation`, `ml_score`, `dcf`, etc.) are preserved as
`unknown` — the extension already accesses them with `?.` optional chaining.

### No External Library

`parseSlopReport()` uses only handwritten type predicate helpers (`checkString`,
`checkNumber`, `checkArray`, `checkObject`, `typeTag`). Zero new npm dependencies.

---

## Interaction with Self-Calibration

```
FileAnalysis produced
        │
        ▼
Layer 2 guards fire (LDR / DDC / Inflation __post_init__)
        │
        ▼
HistoryTracker.record(file_analysis) called
        │
        ▼
Layer 3 guard fires (HistoryEntry.__post_init__)
        │  all fields clamped; fired_rules validated
        ▼
_insert(entry) → SQLite history.db
        │
        ▼
SelfCalibrator.calibrate() reads history (Calibration v2)
  → v6 and v7 rows of one project root, grouped by measurement fingerprint
  → improvement / stable_flag_candidate labeling (metric-only deficit)
  → ldr / inflation / ddc grid search, purity held
  → confidence_gap >= 0.10 → advisory recommendation (nothing is written)
```

Layer 2 and 3 together guarantee that no record with impossible metric values (`ldr > 1`,
`ddc < 0`, malformed `fired_rules`) reaches the self-calibration grid search.

---

## Adding New Validated Fields

**Config additions** — add the key and its type to `_SCHEMA` in `config.py`. The raw
value is still what is merged.

**Model additions** — if a new metric result dataclass is added to `models.py`, add a
`__post_init__` method that clamps any float field that feeds into GQG or the history.

**VS Code additions** — add the new field to `ISlopReport` in `schema.ts`. Add a
`checkNumber` / `checkString` / `checkObject` call inside `parseSlopReport()` if the
field is required. Optional fields need no guard (they are `unknown` and accessed via
`?.`).
