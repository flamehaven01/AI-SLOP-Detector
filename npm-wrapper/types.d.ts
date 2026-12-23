export type SlopStatus =
  | "clean"
  | "suspicious"
  | "inflated_signal"
  | "dependency_noise"
  | "critical_deficit";

export type JsonPrimitive = string | number | boolean | null;
export type JsonValue = JsonPrimitive | JsonObject | JsonValue[];
export interface JsonObject {
  [key: string]: JsonValue;
}

export interface LdrResult {
  total_lines: number;
  logic_lines: number;
  empty_lines: number;
  ldr_score: number;
  grade: string;
  is_abc_interface?: boolean;
  is_type_stub?: boolean;
  is_packaging_init?: boolean;
  /** Empty lines that only declare: abstract methods, type stubs (3.24). */
  declaration_lines?: number;
}

export interface InflationResult {
  jargon_count: number;
  avg_complexity: number;
  inflation_score: number;
  status: string;
  jargon_found: string[];
  jargon_details?: JsonObject[];
  justified_jargon?: string[];
  is_config_file?: boolean;
}

export interface DdcResult {
  imported: string[];
  actually_used: string[];
  unused: string[];
  fake_imports: string[];
  type_checking_imports: string[];
  /** The measured ratio. */
  usage_ratio: number;
  /** What the score and the gates read: 1/(n+1) when none of n imports is used (3.24). */
  scored_usage_ratio?: number;
  /** n: the imports `usage_ratio` is measured over (3.24). */
  runtime_import_count?: number;
  grade: string;
}

export interface SuppressionDirective {
  scope: string;
  action: string;
  lineno: number;
  rules: string[];
  source: string;
}

export interface SuppressionLedgerEntry {
  file_path: string;
  directive_line: number;
  suppressed_line: number;
  pattern_id: string;
  scope: string;
  matched_rule: string;
  source: string;
}

export interface MaskedIssue {
  file_path: string;
  masked_line: number;
  pattern_id: string;
  framework: string;
  rule_id: string;
  reason: string;
  source: string;
}

export interface PriorityHotspot {
  file_path: string;
  deficit_score: number;
  churn_count: number;
  churn_score: number;
  coverage_ratio: number | null;
  priority_score: number;
  reasons: string[];
}

export interface FileAnalysisOutput {
  file_path: string;
  ldr: LdrResult;
  inflation: InflationResult;
  ddc: DdcResult;
  deficit_score: number;
  status: SlopStatus;
  warnings: string[];
  pattern_issues: Array<JsonObject | string>;
  docstring_inflation?: JsonValue;
  hallucination_deps?: JsonValue;
  context_jargon?: JsonValue;
  ignored_functions?: JsonObject[];
  suppression_directives?: SuppressionDirective[];
  suppression_ledger?: SuppressionLedgerEntry[];
  masked_issues?: MaskedIssue[];
  ml_score?: JsonValue;
  dcf?: Record<string, number>;
  deficit_breakdown?: Record<string, number>;
  /** File role and the metrics it leaves out of deficit_score. */
  file_role?: string;
  skipped_metrics?: string[];
  /** Conditions beside the status band, e.g. "dependency_noise", "parse_error". */
  flags?: string[];
  /** Patterns that raised on this file (not findings): {pattern_id, error_type, state}. */
  pattern_errors?: Array<{ pattern_id: string; error_type: string; state: string }>;
  /** Hollow review candidates (3.14+): evidence for a review, never scored. */
  semantic_findings?: SemanticFinding[];
  /** What the hollow channel measured on this file (3.14+). */
  semantic_coverage?: SemanticCoverage;
  /** Docstring promises the body cannot keep (3.14+): review candidates, never
   *  scored. A promise with same_cause_as is shown on that finding instead. */
  claim_findings?: ClaimFinding[];
  /** What the docstring-promise channel measured on this file (3.14+). */
  claim_coverage?: ClaimCoverage;
  /** SHA-256 of the bytes this result was computed from (3.14+). */
  source_sha256?: string;
  /** Where those bytes came from: "file_bytes" or "string_utf8" (3.14+). */
  content_origin?: string;
}

export interface ClaimFinding {
  function: string;
  line: number;
  kind: "claim_without_mechanism";
  status?: "REVIEW_CANDIDATE";
  /** pagination, parallel, aggregation, rejection, validation, live_data, computed_result */
  claim_kind: string;
  /** The docstring sentence and its line. */
  promise: string;
  promise_line: number;
  basis: string;
  detail?: string;
  /** What the body would need, and what was found instead. */
  looked_for: string;
  why: string;
  resolves?: string;
  /** Pattern rules this promise is merged into (same function, same cause). */
  same_cause_as: string[];
}

export interface ClaimCoverage {
  state?: "MEASURED" | "SKIPPED" | "UNMEASURED";
  functions?: number;
  eligible_functions?: number;
  functions_with_claims?: number;
  extracted_claims?: number;
  supported?: number;
  delegated_in_module?: number;
  provided_elsewhere?: number;
  undecided?: number;
  contradicted?: number;
  unmeasured?: number;
  candidates?: number;
  merged?: number;
  claims_by_kind?: Record<string, number>;
  not_analyzed_by_reason?: Record<string, number>;
  excluded_matches_by_reason?: Record<string, number>;
  undecided_by_reason?: Record<string, number>;
  not_evaluated?: Record<string, number>;
  out_of_scope?: Record<string, number>;
  by_kind?: Record<string, Record<string, number>>;
  error_type?: string;
}

export interface SemanticFinding {
  function: string;
  kind: string;
  line: number;
  inputs?: string[];
  evidence?: string;
  status?: "REVIEW_CANDIDATE";
}

export interface SemanticCoverage {
  state?: "MEASURED" | "SKIPPED" | "UNMEASURED";
  functions?: number;
  effect_states?: Record<string, number>;
  unknown_reasons?: Record<string, number>;
  open_call_details?: Record<string, number>;
  error_type?: string;
}

export interface PolyglotFileOutput extends JsonObject {
  file_path?: string;
  status?: string;
}

export interface LowDensityFile {
  file: string;
  lines: number;
  ldr: number;
  /** This file's part of the project's code lines. */
  share: number;
}

export interface ScanOutput {
  project_path: string;
  total_files: number;
  deficit_files: number;
  clean_files: number;
  avg_deficit_score: number;
  weighted_deficit_score: number;
  avg_ldr: number;
  avg_inflation: number;
  avg_ddc: number;
  /** Part of the code lines in files below thresholds.ldr.acceptable (3.24). */
  ldr_low_density_share?: number;
  ldr_low_density_files?: LowDensityFile[];
  overall_status: SlopStatus;
  structural_coherence: number;
  coherence_level: string;
  suppressed_issue_count: number;
  suppression_ledger: SuppressionLedgerEntry[];
  priority_hotspots: PriorityHotspot[];
  churn_analysis_available: boolean;
  coverage_analysis_available: boolean;
  /** Python files that could not be parsed (scored 100, weighted by line count). */
  parse_error_files?: number;
  file_results: FileAnalysisOutput[];
  js_file_results: PolyglotFileOutput[];
  go_file_results: PolyglotFileOutput[];
  /** Rust results, one per .rs file. */
  rust_file_results: PolyglotFileOutput[];
}

export interface AuditAction {
  kind: string;
  file_path: string;
  priority_score: number;
  reason: string;
}

export interface AuditAttribution {
  introduced_files: string[];
  inherited_files: string[];
  introduced_count: number;
  inherited_count: number;
}

export interface AuditSummary {
  project_path: string;
  total_files: number;
  deficit_files: number;
  clean_files: number;
  avg_deficit_score: number;
  weighted_deficit_score: number;
  overall_status: SlopStatus;
}

export interface GateMetrics extends JsonObject {
  sr9?: number;
  di2?: number;
  jsd?: number;
  ove?: number;
}

export interface GateOutput extends JsonObject {
  verdict?: string;
  should_fail_build?: boolean;
  metrics?: GateMetrics;
}

export interface AuditOutput {
  command: "audit";
  verdict: string;
  should_fail_build: boolean;
  attribution: AuditAttribution;
  summary: AuditSummary;
  targets: PriorityHotspot[];
  actions: AuditAction[];
  findings: JsonObject[];
  gate: GateOutput;
}

export interface HealthSummary {
  project_path: string;
  overall_status: SlopStatus;
  weighted_deficit_score: number;
  avg_deficit_score: number;
  avg_ldr: number;
  avg_inflation: number;
  avg_ddc: number;
}

export interface HealthSignals {
  churn_analysis_available: boolean;
  coverage_analysis_available: boolean;
  priority_hotspots: number;
}

export interface HealthOutput {
  command: "health";
  summary: HealthSummary;
  targets: PriorityHotspot[];
  signals: HealthSignals;
}

export interface CleanupIssue extends JsonObject {
  file_path?: string;
  file_a?: string;
  file_b?: string;
  func_a?: string;
  func_b?: string;
  issue_type?: string;
  reason?: string;
  confidence?: number;
  action_class?: string;
  evidence?: JsonObject;
}

export interface CleanupSummary {
  project_path: string;
  issue_count: number;
  overall_status: SlopStatus;
}

export interface CleanupOutput {
  command:
    | "dead-code"
    | "dupes"
    | "unused-deps"
    | "stale-suppressions"
    | "boundary-violations";
  verdict: string;
  summary: CleanupSummary;
  issues: CleanupIssue[];
}

export interface ExplainOutput {
  command: "explain";
  identifier: string;
  summary: {
    category: string;
    message: string;
    mitigation: string;
  };
  mitigation: string;
}

export type CommandOutput =
  | ScanOutput
  | AuditOutput
  | HealthOutput
  | CleanupOutput
  | ExplainOutput;

export type ReviewOutput = AuditOutput;
export type PulseOutput = HealthOutput;
export type SweepOutput = CleanupOutput;

export interface BackendCandidate {
  kind?: "direct" | "module";
  command: string;
  args?: string[];
  label?: string;
}

export interface RunOptions {
  /** Working directory for the backend process. Keeps config discovery and
   *  history project_id (sha256 of cwd) correct. */
  cwd?: string;
  /** Git ref for `reviewChanges`; forwarded as `--base`. */
  base?: string;
  /** Explicit backend candidate; bypasses auto-discovery. */
  candidate?: BackendCandidate;
  /** Environment used for backend discovery. */
  env?: Record<string, string | undefined>;
  /** Platform override for discovery (defaults to process.platform). */
  platform?: string;
  /** Injection points for tests. */
  spawnImpl?: (command: string, args: string[], options: Record<string, unknown>) => unknown;
  probeImpl?: (command: string, args: string[], options: Record<string, unknown>) => unknown;
}

export function scanProject(root?: string, options?: RunOptions): Promise<ScanOutput>;
export function scanFile(filePath: string, options?: RunOptions): Promise<FileAnalysisOutput>;
export function reviewChanges(root?: string, options?: RunOptions): Promise<ReviewOutput>;
export function computeHealth(root?: string, options?: RunOptions): Promise<PulseOutput>;
export function runCleanupFamily(
  family: string,
  root?: string,
  options?: RunOptions,
): Promise<SweepOutput>;
export function explain(identifier: string, options?: RunOptions): Promise<ExplainOutput>;

/** One record of the AI report `ai-slop-report/1` (JSON Lines). */
export interface AiReportHeader {
  schema: "ai-slop-report/1";
  record: "header";
  tool: "ai-slop-detector";
  version: string;
  engine: string;
  target: string;
  files: number;
  score: number | null;
  status: string;
  measurement: { pattern: string; hollow: string };
  findings: number;
  candidates: number;
  severity: Record<string, number>;
  hollow_functions: number;
  hollow_not_decidable: number;
  /** 3.21: the hollow channel per language; `measurement.hollow` stays the total. */
  hollow_by_language?: Record<string, { state: string; files: Record<string, number>; reasons: Record<string, number> }>;
  emitted: number;
  truncated: number;
  loop: string[];
  hold_if: string[];
  forbid: string[];
  verify: Record<string, string>;
  prove: { suggestion: string; expect: string };
}

export interface AiReportItem {
  record: "item";
  id: string;
  kind: "FINDING" | "REVIEW_CANDIDATE";
  rule: string;
  severity: "critical" | "high" | "medium" | "low" | null;
  file: string;
  line: number;
  source_sha256: string;
  channel_state: string;
  evidence: string;
  fix: string;
}

/** The AI report of a file or project: the header, then one item per finding
 *  or hollow review candidate. `limit` caps the items (the header counts the rest). */
export function aiReport(
  target?: string,
  options?: RunOptions & { limit?: number },
): Promise<[AiReportHeader, ...AiReportItem[]]>;
export function runJsonCommand<T = CommandOutput>(
  forwardedArgs: string[],
  options?: RunOptions,
): Promise<T>;

export interface TextResult {
  stdout: string;
  stderr: string;
  code: number;
}

/** Run a backend command and capture raw stdout/stderr without JSON parsing.
 *  For text-output commands (fix, init, calibrate) and JSON commands that emit
 *  leading log lines the caller wants to strip itself. Rejects on non-zero exit. */
export function runTextCommand(
  forwardedArgs: string[],
  options?: RunOptions,
): Promise<TextResult>;
