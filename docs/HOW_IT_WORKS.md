# AI-SLOP Detector - How It Works

Visual guide to understanding the AI-SLOP detection process.

---

## What the Acronyms Mean

Every diagram below uses the same short names. Here is what each one actually measures, in plain language — the technical name is kept so it lines up with the code and [docs/MATH_MODELS.md](MATH_MODELS.md). These wordings match what the CLI prints (`renderer_glossary.py`).

| Short name | What it measures (plain language) | Healthy direction |
|---|---|---|
| **LDR** (Logic Density Ratio) | Share of code lines that contain real implementation, not stubs / `pass` / `TODO`. | Higher |
| **Inflation / ICR** | How many unsupported claim words (scalable, robust, state-of-the-art, ...) the text carries relative to how complex the code actually is. Domain vocabulary is not counted. | Lower |
| **DDC** (Dependency Usage) | Of the libraries you import, how many are actually referenced by runtime code. When none of n is used, the score reads `1/(n+1)` instead of 0, so one forgotten import does not look like ten. | Higher |
| **Purity** | A penalty that drops sharply each time a *critical*-severity pattern is found. | Higher |
| **GQG** (weighted geometric mean) | How the four numbers above are blended: one very low score drags the whole result down, so a serious problem can't be averaged away. | combiner |
| **Deficit Score** | The final 0-100 risk number for a file. 0 is clean, 100 is severe. | Lower |
| **Project LDR** | The line-weighted average of the files' logic density. The low-density share next to it names the files below the acceptable LDR, so hollow files can't hide behind many dense ones. The project deficit score itself is the line-weighted average of file scores; modules that hold only static data carry no line weight (`scan_coverage.aggregation_exclusions`). | Higher |

Bands: **CLEAN < 30  |  SUSPICIOUS 30-50  |  INFLATED 50-70  |  CRITICAL >= 70**.

---

## System Overview

```mermaid
graph TB
    A[Input: Source File] --> B[File Reader]
    B --> R[FileRole Classifier<br/>SOURCE / INIT / STUB<br/>RE_EXPORT / TEST / MODEL / CORPUS]
    R --> C[AST Parser]
    C --> D{Parse Success?}
    D -->|No| E[Syntax Error Handler]
    D -->|Yes| F[Metric Analysis]

    E --> Z[Return CRITICAL_DEFICIT<br/>deficit=100.0, flag parse_error]

    F --> G[LDR Calculator]
    F --> H[Inflation Calculator<br/>v2.8.0 scoped formula]
    F --> I[DDC Calculator]
    F --> J[Pattern detectors<br/>registry + advanced checks]
    F --> OPT[Optional Metrics<br/>DocstringInflation<br/>HallucinationDeps<br/>ContextJargon<br/>MLScore]

    G --> K[GQG Scorer<br/>Weighted Geometric Mean]
    H --> K
    I --> K
    J --> K

    K --> L[Deficit Score<br/>= 100 × 1 - GQG + pattern_penalty]
    L --> M[Status Determination]
    M --> N[FileAnalysis Result]

    N --> HIST[History DB<br/>~/.slop-detector/history.db]
    HIST --> CAL[Self-Calibrator<br/>advisory report only]

    style A fill:#e1f5ff
    style N fill:#d4edda
    style Z fill:#f8d7da
    style F fill:#fff3cd
    style OPT fill:#f3e5f5
    style CAL fill:#e8f5e9
```

---

## Analysis Pipeline

```mermaid
flowchart LR
    A[Code Input] --> B[Read File]
    B --> RC[FileRole Classify]
    RC --> C[Parse AST]
    C --> D[Analysis]

    D --> E1[LDR<br/>Logic Density]
    D --> E2[Inflation<br/>scoped formula]
    D --> E3[DDC<br/>Dependencies]
    D --> E4[Pattern detectors<br/>Anti-patterns]

    E1 --> F[GQG Scorer<br/>Geometric Mean]
    E2 --> F
    E3 --> F
    E4 --> F

    F --> G[Deficit Score]
    G --> H{Score >= 70?}

    H -->|Yes| I[CRITICAL_DEFICIT]
    H -->|No| J{Score >= 50?}
    J -->|Yes| JJ[INFLATED_SIGNAL]
    J -->|No| K{Score >= 30?}
    K -->|Yes| KK[SUSPICIOUS]
    K -->|No| L[CLEAN]

    I --> M[Report]
    JJ --> M
    KK --> M
    L --> M

    style A fill:#e3f2fd
    style M fill:#c8e6c9
    style I fill:#ffcdd2
    style JJ fill:#ffccbc
    style KK fill:#fff9c4
    style L fill:#c8e6c9
```

---

## LDR (Logic Density Ratio) Calculation

```mermaid
flowchart TD
    A[Source Code] --> B[Parse AST]
    B --> C[Count Total Lines]
    B --> D[Identify Logic Lines]
    B --> E[Identify Empty Lines]
    
    D --> D1[Function Bodies]
    D --> D2[Control Flow]
    D --> D3[Assignments]
    
    E --> E1[pass statements]
    E --> E2[... ellipsis]
    E --> E4[Empty Functions]
    
    C --> F[Total Lines Count]
    D1 --> G[Logic Lines Count]
    D2 --> G
    D3 --> G
    
    G --> H{Calculate LDR}
    F --> H
    E1 --> I[Empty Lines Count]
    E2 --> I
    E4 --> I
    I --> H
    
    H --> J[LDR = Logic / Total]
    J --> K{LDR >= 0.75?}
    
    K -->|Yes| L[Grade: S++ >= 0.85<br/>or S >= 0.75]
    K -->|No| M{LDR >= 0.45?}
    M -->|Yes| N[Grade: A >= 0.60<br/>or B >= 0.45]
    M -->|No| O[Grade: C >= 0.30, D >= 0.15, else F]
    
    style J fill:#fff3cd
    style L fill:#d4edda
    style N fill:#fff9c4
    style O fill:#f8d7da
```

The grade cut-offs come from `thresholds.ldr` in the configuration: its keys
`excellent`, `good`, `acceptable`, `warning` and `critical` set S++, S, A, B and C;
D (0.15) is fixed. The grade is a label; the score uses the LDR value itself.

---

## Inflation Detection Process

```mermaid
flowchart TD
    A[Comments, docstrings, strings] --> B[Extract prose<br/>code tokens, license headers,<br/>and metadata strings excluded]
    B --> C[Scan for Buzzwords]
    
    C --> D{Buzzword Found?}
    D -->|Yes| E[Check Context]
    D -->|No| F[Continue Scan]
    
    E --> G{Justified by code in<br/>the same function scope?}
    G -->|Yes| H[Skip - Valid]
    G -->|No| I[Count as Inflation]
    
    H --> F
    I --> J[Increment Jargon Count]
    J --> F
    
    F --> K{All Text Scanned?}
    K -->|No| C
    K -->|Yes| L[Calculate Complexity]
    
    L --> M[Average cyclomatic complexity<br/>radon, else an AST count]
    M --> N[density = jargon / max of logic_lines and 15<br/>modifier = max of 1 and 1 + avg_cc - 1 / 10<br/>inflation = min of density x modifier x 10 and 10]
    
    N --> O{Inflation > 1.0?}
    O -->|Yes| P[FAIL]
    O -->|No| Q{Inflation > 0.5?}
    Q -->|Yes| R[WARNING]
    Q -->|No| S[PASS]
    
    style P fill:#ffcdd2
    style R fill:#fff9c4
    style S fill:#c8e6c9
    
    subgraph "Claim-word categories (v3.10)"
    T1[Architecture claims]
    T2[Quality claims]
    T3[Academic venues]
    end
```

More complexity raises the score: the modifier makes jargon in complex code
cost more, it does not excuse it. A file with no logic lines scores 10 when it
has any unjustified jargon, else 0. Only claims of speed or scale can be
justified: "scalable" where the same function uses `multiprocessing`,
`concurrent` or `asyncio`; "optimized" and "performant" where it uses `numba` or
`cython`, a cache decorator or `.vectorize`. The score's
inflation dimension is `1 - min(inflation, 2.0) / 2.0`, so values above 2.0 add
nothing more. Formula details:
[MATH_MODELS.md](MATH_MODELS.md).

---

## Pattern Detection Flow

```mermaid
flowchart LR
    A[AST Tree] --> B[Pattern Registry]
    B --> C[For Each Pattern]
    
    C --> D1[Bare Except]
    C --> D2[Mutable Default]
    C --> D3[Star Import]
    C --> D4[Empty Functions]
    C --> D5[TODO Comments]
    C --> D6[Cross-Language]
    
    D1 --> E1{Detected?}
    D2 --> E2{Detected?}
    D3 --> E3{Detected?}
    D4 --> E4{Detected?}
    D5 --> E5{Detected?}
    D6 --> E6{Detected?}
    
    E1 -->|Yes| F1[Issue: CRITICAL]
    E2 -->|Yes| F2[Issue: CRITICAL with mutation<br/>or escape evidence, else HIGH]
    E3 -->|Yes| F3[Issue: HIGH]
    E4 -->|Yes| F4[Issue: HIGH]
    E5 -->|Yes| F5[Issue: MEDIUM]
    E6 -->|Yes| F6[Issue: HIGH<br/>go_println: MEDIUM]
    
    F1 --> G[Collect Issues]
    F2 --> G
    F3 --> G
    F4 --> G
    F5 --> G
    F6 --> G
    
    G --> H[Calculate Penalty]
    H --> I[Add to Deficit Score]
    
    style F1 fill:#ffcdd2
    style F2 fill:#ffcdd2
    style F3 fill:#fff9c4
    style F4 fill:#fff9c4
    style F5 fill:#e1f5ff
    style F6 fill:#fff9c4
```

A few of the 34 Python pattern checks; every rule and its severity:
[PATTERNS.md](PATTERNS.md).

---

## Deficit Score Calculation

The scorer uses a **weighted geometric mean** (GQG), not an arithmetic sum.
A near-zero in any single dimension pulls the overall quality down regardless
of other dimensions. All dimensions are clamped to `max(1e-4, x)` before
`log()` to prevent `-inf` collapse (v3.7.2 `__post_init__` guards enforce
upstream range invariants on `LDRResult`, `InflationResult`, `DDCResult`).

```
purity        = exp(-0.5 × n_critical_patterns)
quality (GQG) = exp( Σ wᵢ·ln(max(1e-4, dimᵢ)) / Σ wᵢ )
deficit_score = min(100 × (1 − GQG) + pattern_penalty, 100)   # pattern_penalty capped at 50
```

A dimension a file does not have (an `__init__.py` has no LDR or DDC, an
interface stub no LDR, a file without executable code neither) counts as
neutral, not as zero. The inflation dimension is `1 − min(inflation, 2.0) / 2.0`.

```mermaid
flowchart TD
    A[Metric Results] --> B[4 Quality Dimensions]

    B --> C[ldr_dim<br/>w=0.40 default]
    B --> D[inflation_dim<br/>w=0.30 default]
    B --> E[ddc_dim<br/>w=0.20 default]
    B --> PUR[purity_dim<br/>w=0.10 default<br/>= exp-0.5 × n_critical]

    C --> F[GQG = exp Σwᵢ·lnᵢ / Σwᵢ<br/>Weighted Geometric Mean]
    D --> F
    E --> F
    PUR --> F

    F --> G[Base Quality = GQG]
    G --> H[Base Deficit = 100 × 1 - GQG]

    I[Pattern Issues] --> J[Pattern Penalty]
    J --> K[Critical: 10pt each]
    J --> L[High: 5pt each]
    J --> M[Medium: 2pt each]
    J --> N[Low: 1pt each]

    K --> O[Sum → cap at 50pt]
    L --> O
    M --> O
    N --> O

    H --> Q[Final = Base + Penalty<br/>capped at 100]
    O --> Q

    Q --> S{Classify}
    S -->|>= 70| T[CRITICAL_DEFICIT]
    S -->|>= 50| TT[INFLATED_SIGNAL]
    S -->|>= 30| U[SUSPICIOUS]
    S -->|< 30| V[CLEAN]

    style T fill:#ffcdd2
    style TT fill:#ffccbc
    style U fill:#fff9c4
    style V fill:#c8e6c9
    style Q fill:#e1f5ff
    style F fill:#fff3cd
```

Local history feeds an advisory self-calibration report; nothing writes the
weights it suggests. The project deficit is the line-weighted average of file
deficits (static data modules carry no weight), and its status is the band of
that score. Project LDR is the
line-weighted mean of the files, and the low-density share names the files
below the acceptable LDR.

---

## Real-World Example Flow

```mermaid
sequenceDiagram
    participant U as User
    participant CLI as CLI
    participant D as Detector
    participant M as Metrics
    participant P as Patterns
    participant R as Reporter
    
    U->>CLI: slop-detector scan code.py
    CLI->>D: Initialize with config
    D->>D: Load .slopconfig.yaml
    
    D->>M: Analyze file
    M->>M: Parse AST
    
    Note over M: One parsed AST, shared; the metrics run in order
    M->>M: Calculate LDR (no executable code: LDR and DDC do not apply)
    M->>M: Calculate Inflation
    M->>M: Calculate DDC
    
    M->>P: Run pattern detection
    P->>P: Run applicable pattern detectors
    P-->>M: Return issues
    
    M->>M: Combine results
    M->>M: Calculate deficit score
    M-->>D: Return FileAnalysis
    
    D->>R: Format report
    R->>R: Render (terminal by default)
    R-->>CLI: Return formatted report
    CLI-->>U: Display results
    
    Note over U,CLI: Runtime depends on source scope, optional analyzers, and cache state.
```

---

## Test Case Detection Example

```mermaid
graph TB
    subgraph "Input: tests/corpus/test_case_1_ai_slop.py"
    A[def quantum_encode self, data:<br/>    pass<br/><br/>15 unjustified claim words<br/>1 unused import]
    end
    
    A --> B[AI-SLOP Detector]
    
    B --> C[LDR: 41%]
    B --> D[Inflation: 2.43]
    B --> E[DDC: 0%]
    B --> F[11 Pattern Issues]
    
    C --> G{Analysis}
    D --> G
    E --> G
    F --> G
    
    G --> H[Deficit Score: 100/100]
    H --> I[Status: CRITICAL_DEFICIT]
    
    I --> J[Report Generated]
    
    style A fill:#ffebee
    style I fill:#ffcdd2
    style J fill:#c8e6c9
    
    subgraph "Issues Found"
    F1[1x bare_except CRITICAL]
    F2[3x pass_placeholder, 2x ellipsis_placeholder,<br/>1x return_constant_stub, 1x interface_only_class HIGH]
    F3[1x todo_comment, 1x fixme_comment MEDIUM<br/>1x xxx_comment LOW]
    end
```

Measured with 3.23.0 (`slop-detector tests/corpus/test_case_1_ai_slop.py`).
The `typing` imports are used only in annotations, so DDC does not count
them; `ast` is the one import it counts, and it is unused.

---

## Self-Calibration Flow

Every scan is recorded to `~/.slop-detector/history.db` (unless `--no-history`);
scans never run calibration. `--self-calibrate` prints an advisory weight report;
`--apply-calibration` is disabled. Since v3.10 (Calibration v2) the report uses
only rows of one project root measured the same way; rows written before v3.10
are legacy. The report is a lead to review, not a setting to apply.

```mermaid
flowchart TD
    A[Scan Completes] --> B[Record to history.db<br/>schema v7 provenance: detector, fingerprint,<br/>weights, project root, language, parser mode]
    B --> END[Done: scans never calibrate]
    S[--self-calibrate] --> D[v6 and v7 rows of one project root<br/>consecutive runs under one fingerprint<br/>improvement / stable_flag_candidate]
    D --> E{Per-class min met?<br/>5 improvements + 5 stable flags}
    E -->|No| F[Report: insufficient_data]
    E -->|Yes| G[Grid Search<br/>ldr × inflation × ddc, purity held]
    G --> R[Advisory report<br/>weights are not written]
    X[--apply-calibration] --> N[Refused: exit 2<br/>config unchanged]

    style G fill:#fff3cd
    style F fill:#e1f5ff
    style N fill:#f8d7da
```

---

## Project Scanning Flow

```mermaid
flowchart TD
    A[Project Directory] --> B[Discover supported source files]
    B --> C{Apply Ignore Patterns}
    
    C -->|Match| D[Skip File]
    C -->|No Match| E[Queue for Analysis]
    
    D --> F{More Files?}
    E --> F
    
    F -->|Yes| B
    F -->|No| G[Process Queue]
    
    G --> H[Analyze Python, JS/TS, Go and Rust files]
    H --> I[Collect Results]
    
    I --> J[Calculate Aggregates]
    J --> K[Average Deficit]
    J --> L[Weighted Deficit by LOC]
    J --> M[File Count Stats]
    
    K --> N[ProjectAnalysis]
    L --> N
    M --> N
    
    N --> O[Generate Report]
    
    style A fill:#e3f2fd
    style O fill:#c8e6c9
    style D fill:#fff9c4
```

---

## Configuration Hierarchy

```mermaid
flowchart TD
    A[Default Config<br/>built in] --> B{Which config file?}
    
    B -->|SLOP_CONFIG set| C[That file]
    B -->|"else --config given"| C
    B -->|else .slopconfig.yaml in the project root<br/>or next to the single file| C
    B -->|none| D[Use Defaults]

    C --> VAL[_validate_yaml_config<br/>type, range and shape of every key read]
    VAL -->|Invalid| ERR[ConfigError: file and key path,<br/>values not repeated]
    VAL -->|OK| M[Deep-merge into defaults]
    M --> E{Per-run options?}
    D --> E
    
    E -->|Yes| F[Apply --include-tests, --patterns-only,<br/>disabled patterns, topology ceiling and mode]
    E -->|No| G[Final Config]
    
    F --> G
    
    G --> H[Apply to Detector]
    
    style A fill:#e1f5ff
    style G fill:#c8e6c9
    style H fill:#fff3cd
```

One file is read, never several merged: `SLOP_CONFIG` wins over `--config`, which
wins over the discovered `.slopconfig.yaml`. A named file that is missing or
invalid stops the run instead of falling back to defaults. Per-run options are
applied last.

---

## Integration Points

```mermaid
graph LR
    subgraph "Input Sources"
    A1[CLI and npm wrapper]
    A2[Python API]
    A3[MCP server, optional]
    A5[Local REST API, optional]
    A4[CI/CD Pipeline]
    end
    
    subgraph "AI-SLOP Detector Core"
    S[ScanService]
    B[SlopDetector Engine]
    end
    
    subgraph "Output Formats"
    C1[Terminal]
    C2[JSON]
    C3[Markdown]
    C4[HTML / PDF]
    C5[AI report JSON<br/>and AI work order]
    end
    
    A1 --> S
    A3 --> S
    A4 --> S
    A5 --> S
    A2 --> B
    S --> B
    
    B --> C1
    B --> C2
    B --> C3
    B --> C4
    B --> C5
    
    style B fill:#fff3cd
```

---

## Performance Optimization

```mermaid
flowchart TD
    A[File Input] --> B{Eligibility check}
    
    B -->|Ignore match| C[Exclude with coverage reason]
    B -->|Supported input| CA{Analysis cache hit?<br/>same bytes, config, engine}
    CA -->|Yes| I
    CA -->|No| D[Parse AST once]
    
    C --> Z[Report exclusion in scan coverage]
    D --> F[Reuse parsed structure]
    
    F --> G1[LDR Uses AST]
    F --> G2[Inflation Uses AST]
    F --> G3[DDC Uses AST]
    F --> G4[Patterns Use AST]
    
    G1 --> H[Collect Results]
    G2 --> H
    G3 --> H
    G4 --> H
    
    H --> I[Single Result Object]
    
    style D fill:#c8e6c9
    style F fill:#fff3cd
    style I fill:#e1f5ff
    
    subgraph "What is shared"
    O1[✓ One parse per file]
    O2[✓ One tree for every metric and pattern]
    O3[✓ Unchanged files reused from the cache]
    end
```

The analysis cache holds Python and, since 3.22, JS/TS results. The CLI keeps
it; read-only scans (`--read-only`, MCP, `snapshot`, `prove`) neither read nor
write it. While it runs, an MCP server keeps the same results in memory (3.24). No speed figure is claimed here: runtime depends on the source, the
optional analyzers and the cache state.

---

## Error Handling Flow

```mermaid
flowchart TD
    A[Read File] --> B{File Exists?}
    B -->|No| C[FileNotFound Error]
    B -->|Yes| D[Parse AST]
    
    D --> E{Syntax Valid?}
    E -->|No| F[Syntax Error Handler]
    E -->|Yes| G[Run Analysis]
    
    F --> H[Create Error Analysis]
    H --> I[Set Status: CRITICAL_DEFICIT]
    H --> J[Set Deficit: 100.0]
    H --> K[Set LDR: 0.0, flag parse_error]
    
    I --> L[Return Result]
    J --> L
    K --> L
    
    G --> M{Every pattern ran?}
    M -->|Yes| N[Return Normal Result]
    M -->|No| O[Record pattern_errors]
    O --> P[Return Partial Result<br/>not stored in the cache]
    
    C --> Q[Exit with Error]
    
    style F fill:#ffcdd2
    style H fill:#fff9c4
    style N fill:#c8e6c9
```

In a project scan an unparseable file keeps its line weight in the weighted
score, so it cannot vanish from it, and is left out of the project's metric
averages. A review channel that fails (hollow, docstring claims) marks only
that channel `UNMEASURED` for the file.

---

**Last reviewed:** 2026-12-09 (v3.23.0), checked against the code
