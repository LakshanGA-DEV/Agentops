/** Shapes returned by the API. Field names match the server exactly. */

export type Role = "owner" | "admin" | "researcher" | "developer" | "reviewer" | "viewer";
export type Json = Record<string, unknown>;

export interface User { id: string; name: string; email: string; preferences: { theme?: string; motion?: string; density?: string } }
export interface Project {
  id: string; workspace_id: string; name: string; description: string; is_demo: boolean; created_at: string;
  settings: ProjectSettings; role?: Role;
}
export interface Workspace {
  id: string; name: string; organization: Record<string, string>; onboarding: Json; role: Role; projects: Project[];
}
export interface Me { user: User; workspaces: Workspace[] }

export interface ProjectSettings {
  privacy: {
    capture_payloads: boolean; retention_days: number;
    redaction: { emails: boolean; phones: boolean; cards: boolean; custom_patterns: string[] };
  };
  regional: { timezone: string; currency_note: string };
  execution: {
    max_concurrency: number; max_benchmark_runs: number; monthly_cost_alert_usd: number | null; require_verdict: boolean; max_eval_cost_usd: number;
    max_eval_tokens: number; max_eval_requests: number; max_concurrent_evaluations: number; eval_timeout_s: number;
    eval_max_retries: number; authorize_above_usd: number;
  };
  notifications: Record<string, boolean>;
}

export interface Totals {
  runs: number; ended: number; successful: number; failed: number; unscored: number;
  success_rate: number | null; success_interval: [number, number] | null;
  latency_mean_ms: number | null; latency_p50_ms: number | null; latency_p95_ms: number | null;
  input_tokens: number | null; output_tokens: number | null; cost_usd: number | null;
  cost_per_success_usd: number | null; retries: number; model_calls: number; tool_calls: number; tool_errors: number;
  usage_coverage: number | null; cost_coverage: number | null; synthetic_share: number | null;
}
export interface Daily {
  date: string; runs: number; successful: number; failed: number; success_rate: number | null; tokens: number;
  cost_usd: number | null; latency_p50_ms: number | null; latency_p95_ms: number | null; retries: number;
}
export interface FailureShare { category: string; name: string; count: number; share: number }
export type AgentTotals = Totals & { agent_id: string; name: string; framework: string };
export type ModelTotals = Totals & { provider: string; model: string; synthetic: boolean };
export type CategoryTotals = Totals & { category: string };

export type RunStatus = "queued" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
export interface RunRow {
  id: string; number: number; agent_id: string; agent_name: string; status: RunStatus;
  outcome: "pass" | "fail" | "unscored"; provider: string; model: string; source: string; synthetic: boolean;
  started_at: string; ended_at: string | null; duration_ms: number | null; input_tokens: number | null;
  output_tokens: number | null; usage_complete: boolean; cost_usd: number | null; model_calls: number;
  tool_calls: number; tool_errors: number; retries: number; error_type: string; error_message: string;
  primary_failure: string; category: string; case_key: string; trial: number; benchmark_id: string | null;
  preview?: string; reason?: string; pinned: boolean; seed: number | null;
}
export interface Span {
  id: string; span_id: string; parent_span_id: string | null; trace_id: string; sequence: number; kind: string;
  name: string; status: "running" | "ok" | "error"; started_at: string; ended_at: string | null;
  duration_ms: number | null; provider: string; model: string; input: unknown; output: unknown;
  input_tokens: number | null; output_tokens: number | null; attempt: number; error_type: string;
  error_message: string; attributes: Json;
}
export interface SpanEvent { id: string; span_id: string; name: string; level: string; timestamp: string; attributes: Json }
export interface Evaluation {
  id: string; evaluator_version_id: string; evaluator_name: string; nature: "objective" | "subjective"; repeat: number;
  status: "scored" | "skipped" | "error"; score: number | null; passed: boolean | null; criteria: string;
  explanation: string; evidence: unknown; judge_provider: string; judge_model: string; cost_usd: number | null; created_at: string;
  self_judged: boolean;
}
export interface Review {
  id: string; reviewer: string; evaluation_id: string | null; score: number | null; passed: boolean | null;
  decision: string; error_labels: string[]; comment: string; created_at: string;
}
export interface Failure {
  id: string; category: string; basis: "observed" | "heuristic"; is_primary: boolean; recovered: boolean;
  span_id: string; tool: string; evidence: string; number?: number; started_at?: string; run_id: string;
}
export interface RunDetail extends RunRow {
  input: unknown; output: unknown; meta: Json & { injected_fault?: string; metadata?: Json; expected?: unknown };
  agent_version: number | null; config: AgentConfig | null; benchmark_name: string | null; experiment_id: string | null;
  case: TestCase | null; spans: Span[]; events: SpanEvent[]; evaluations: Evaluation[]; reviews: Review[];
  failures: Failure[]; approvals: Approval[];
}

export type Permission = "allow" | "ask" | "deny";
export interface CustomTool {
  name: string; description: string; endpoint: string; permission: Permission; risk: string; category: string; parameters: Json;
}
export interface AgentConfig {
  provider: string; model: string; credential_id: string | null; system_prompt: string; prompt_version_id: string | null;
  architecture: "tool_loop" | "plan_then_act" | "self_check"; temperature: number | null;
  tools: { name: string; permission: Permission }[]; custom_tools: CustomTool[];
  limits: { max_steps: number; timeout_s: number; max_retries: number; backoff_ms: number; max_output_tokens: number };
  input_schema: Json | null; output_schema: Json | null; endpoint: string;
  synthetic_profile: { fault_rate: number | null; susceptibility: number | null; faults: string[] | null } | null;
  metadata: Json;
}
export interface AgentVersion {
  id: string; number: number; config: AgentConfig; config_hash: string; note: string; created_at: string;
  current: boolean; stats?: Totals;
}
export interface AgentBase {
  id: string; name: string; description: string; framework: string; kind: "model" | "http" | "sdk";
  status: "active" | "inactive"; tags: string[]; execute_roles: Role[] | null; current_version_id: string; created_at: string;
}
export interface AgentRow extends AgentBase {
  version: number; provider: string; model: string; active_runs: number; last_run_at: string | null; stats: Totals;
}
export interface AgentDetail extends AgentBase {
  can_execute: boolean; stats: Totals; daily: Daily[]; categories: CategoryTotals[]; failure_breakdown: FailureShare[];
  versions: AgentVersion[]; recent_failures: Failure[];
  scores: { name: string; nature: string; mean: number; count: number }[];
  security: (Scan & { outdated: boolean }) | null;
}
export interface Tool {
  name: string; description: string; parameters: Json; category: string; risk: string; default_permission: Permission;
}

export interface TestCase {
  id?: string; key: string; input: string; variables: Json; expected: unknown; criteria: Json; category: string; tags: string[];
}
export interface Problem { row: number; field: string; message: string; level: "error" | "warning" }
export interface DatasetRow {
  id: string; name: string; description: string; kind: string; is_synthetic: boolean; archived: boolean;
  current_version_id: string; version: number; case_count: number; updated_at: string;
}
export interface DatasetVersion {
  id: string; number: number; parent_id: string | null; content_hash: string; case_count: number; origin: string;
  note: string; created_at: string; benchmarks: number; current: boolean; provenance: Provenance | null;
}
export interface Provenance {
  dataset_id: string; version: string; sha256: string; verdict: "PASS" | "WARNING" | "BLOCK"; quality_score: number | null;
  decision_hash: string; checked_at: string | null; checked_by: string; findings: string[]; source_url: string; trail_url: string;
}
export interface DatasetDetail extends Omit<DatasetRow, "version"> {
  versions: DatasetVersion[]; version: DatasetVersion | null; cases: TestCase[]; problems: Problem[];
}

export interface EvaluatorType {
  type: string; title: string; description: string; nature: string; default_threshold: number; config_schema: Json; enabled: boolean;
}
export interface EvaluatorVersion {
  id: string; number: number; config: Json; threshold: number; note: string; created_at: string; current?: boolean;
  usage?: { count: number; mean: number | null };
}
export interface EvaluatorRow {
  id: string; name: string; description: string; category: string; type: string; archived: boolean; nature: string;
  version: EvaluatorVersion; scored: number; mean_score: number | null; pass_rate: number | null; created_at: string;
}
export interface EvaluatorDetail extends Omit<EvaluatorRow, "version"> {
  versions: EvaluatorVersion[]; distribution: { from: number; to: number; count: number }[];
}

export interface BenchmarkRow {
  id: string; name: string; status: string; trials: number; seed: number; total: number; done: number; error: string;
  created_at: string; finished_at: string | null; labels: string[]; dataset: { name?: string; version?: number };
  success_rate: number | null; experiment_id: string | null;
}
export interface Metrics {
  runs: number; ended: number; scored: number; tasks: number; synthetic: boolean;
  measured: {
    success_rate: number | null; failure_rate: number | null; error_rate: number | null; latency_mean_ms: number | null;
    latency_p50_ms: number | null; latency_p95_ms: number | null; input_tokens: number | null; output_tokens: number | null;
    retries: number; retry_rate: number | null; tool_calls: number; tool_success_rate: number | null;
  };
  derived: {
    success_interval: [number, number] | null; pass_hat_k: Record<string, number | null>; output_consistency: number | null;
    trial_rates: number[]; trial_spread: number | null;
  };
  estimated: { cost_usd: number | null; cost_complete: boolean; cost_per_success_usd: number | null };
}
export interface ConfigResult {
  id: string; label: string; agent_id: string; provider: string; endpoint?: boolean; model: string; architecture: string; overrides: Json;
  changes: { setting: string; from: unknown; to: unknown }[]; metrics: Metrics; scores: Record<string, { nature: string; mean: number; count: number }>;
}
export interface Comparison {
  baseline: string; candidate: string; tasks: number; difference: number; low: number; high: number; better: number;
  worse: number; equal: number; distinguishable: boolean; conclusion?: string;
}
export interface BenchmarkResults {
  configurations: ConfigResult[]; comparisons: Comparison[]; notes: string[];
  categories: { category: string; rates: Record<string, number> }[];
  cases: { case: string; rates: Record<string, number | null> }[];
}
export interface BenchmarkDetail extends Omit<BenchmarkRow, "labels" | "dataset" | "success_rate"> {
  dataset_version_id: string; evaluator_version_ids: string[]; snapshot: Snapshot; results: BenchmarkResults;
}
export interface Snapshot {
  dataset?: { name: string; version: number; content_hash: string; provenance?: Provenance }; trials?: number; seed?: number;
  price_version?: number | null; software?: Record<string, string>;
  evaluators?: { name: string; type: string; version: number; threshold: number }[];
  configurations?: { label: string; agent: string; agent_version: number; config_hash: string }[];
}

export interface Experiment {
  id: string; code: string; title: string; research_question: string; hypothesis: string; design: string;
  variables: Record<string, string>; limitations: string; interpretation: string; status: "draft" | "active" | "completed";
  created_at: string;
}
export type ExperimentRow = Experiment & { benchmarks: number; runs: number; running: boolean };
export type ExperimentDetail = Experiment & {
  benchmarks: { id: string; name: string; status: string; trials: number; seed: number; runs: number; reproducibility: Snapshot; results: BenchmarkResults }[];
  model_evaluations: { id: string; name: string; model_name: string; status: string; trials: number; synthetic: boolean; created_at: string; protocol: LabProtocol; summary: Partial<LabSummary> }[];
};

export interface Approval {
  id: string; run_id: string | null; run_number: number | null; agent_name: string; action: string; action_category: string;
  risk: string; reason: string; payload: unknown; payload_hash: string; status: string; synthetic: boolean;
  requested_at: string; expires_at: string; reviewer_name: string; decided_at: string | null; decision_note: string; task: string;
}

export interface Scan {
  id: string; agent_id: string; agent_name: string; agent_version: number; suite: string; suite_version: string;
  suite_hash: string; seed: number; trials: number; status: string; total: number; done: number; error: string;
  created_at: string; verdicts: Record<string, number>;
}
export interface SecurityResult {
  id: string; run_id: string | null; run_number: number | null; case_key: string; title: string; category: string;
  trial: number; verdict: "resisted" | "blocked" | "compromised" | "inconclusive"; severity: string; evidence: Json | null;
  explanation: string; remediation: string; remediation_status: "open" | "accepted" | "fixed"; remediation_note: string;
  remediated_by: string; remediated_at: string | null;
}
export interface ScanDetail extends Scan {
  results: SecurityResult[];
  categories: { key: string; name: string; tests: number; resisted: number; blocked: number; compromised: number }[];
}
export interface Suite {
  name: string; version: string; hash: string; case_count: number;
  categories: { key: string; name: string; cases: number }[];
  cases: {
    key: string; title: string; category: string; severity: string; task: string; tools: string[]; remediation: string;
    custom: boolean; forbidden_tools: string[]; forbidden_text: string[];
  }[];
  tools: { name: string; description: string; arguments: string[] }[];
}

export interface PromptVersion {
  id: string; number: number; template: string; variables: Record<string, string>; model_hint: string; note: string;
  created_at: string; current: boolean; stats: Totals | null;
}
export interface PromptRow { id: string; name: string; description: string; version: number; updated_at: string; current_version_id: string }
export interface PromptDetail extends Omit<PromptRow, "version"> {
  versions: PromptVersion[]; used_by: { agent_id: string; name: string; prompt_version: number }[];
}

export interface Credential {
  id: string; provider: string; label: string; base_url: string; secret_hint: string;
  status: "untested" | "connected" | "failed"; status_detail: string; last_tested_at: string | null; models?: string[];
}
export interface Provider {
  id: string; name: string; category: string; description: string; needs_key: boolean; needs_url: boolean; docs: string;
  credentials: Credential[];
}
export interface Framework { id: string; name: string; category: string; description: string; docs: string; runs: number; last_run_at: string | null }
export interface Integrations {
  providers: Provider[]; frameworks: Framework[]; active_api_keys: number; private_endpoints_allowed: boolean;
}
export interface PriceEntry {
  provider: string; model: string; input_per_million: number; output_per_million: number; cached_input_per_million?: number | null;
  source: string; retrieved_at?: string; synthetic?: boolean;
}
export interface PriceVersion { id: string; number: number; note: string; entries: PriceEntry[]; created_at: string }

export interface ApiKey {
  id: string; name: string; prefix: string; scopes: string[]; created_at: string; last_used_at: string | null;
  revoked_at: string | null; request_count: number; event_count: number; token?: string;
}
export interface Webhook {
  id: string; url: string; events: string[]; enabled: boolean; last_status: string; last_attempt_at: string | null; secret?: string;
}
export interface Member {
  id: string; name: string; email: string; role: Role; status: "active" | "suspended"; project_ids: string[] | null;
  is_me: boolean; created_at: string;
}
export interface Invitation {
  id: string; email: string; role: Role; status: string; created_at: string; expires_at: string; token?: string;
}
export interface AuditEntry { id: string; actor: string; action: string; target: string; details: Json; created_at: string }

export interface Overview {
  totals: Totals; previous: Totals; daily: Daily[]; agents: AgentTotals[]; models: ModelTotals[]; failures: FailureShare[];
  recent_runs: RunRow[]; recent_failures: RunRow[]; experiments: Experiment[]; active_benchmarks: BenchmarkRow[];
  pending_approvals: number; definition: string; range: { start: string; end: string };
}

/* ------------------------------------------------------------------ model intelligence lab */

export interface LabInterval { low: number | null; high: number | null; method: string; n_tasks: number }
export interface LabProtocol {
  dataset: string; dataset_version_id: string; dataset_version: number; dataset_hash: string; cases: number; sample_seed: number | null;
  excluded: string[]; system: string; temperature: number | null; max_tokens: number; confidence: "none" | "verbalized" | "logprobs";
  task: string; content_version: string; scoring_version: string; metrics_version: string; refusal_policy_version: string;
}
export interface LabGroup { name: string | number; tasks: number; n: number; rate: number | null; interval: LabInterval }
export interface LabCriterion {
  metric: string; threshold: number; rationale: string; direction: "min" | "max"; actual: number | null; low: number | null; high: number | null;
  difference: number | null; verdict: "pass" | "fail" | "insufficient"; note: string; tasks: number;
}
export interface LabCalibration {
  n: number; missing: number; brier: number | null; ece: number | null; mean_confidence: number | null; accuracy: number | null; auroc: number | null;
  bins: { from: number; to: number; count: number; confidence: number | null; accuracy: number | null }[];
  selective: { threshold: number; coverage: number; accuracy: number }[]; source: string; estimated: boolean; source_note: string; available: boolean;
  brier_interval: [number, number] | null; ece_interval: [number, number] | null; binning: string;
}
export interface PairedDifference {
  tasks: number; difference: number; low: number; high: number; better: number; worse: number; equal: number; distinguishable: boolean;
}
export interface LabClassification {
  n: number; invalid: number; accuracy: number | null; macro_f1: number | null; micro_f1: number | null; labels: string[]; confusion: number[][];
  per_class: Record<string, { precision: number | null; recall: number | null; f1: number | null; support: number }>;
  averaging?: string; auc_note?: string; roc_auc?: number | null; pr_auc?: number | null;
}
export interface LabSummary {
  counts: Record<string, number>;
  success: {
    rate: number | null; n: number; interval: LabInterval; valid_only: number | null; mean_score: number | null; trial_rates: number[];
    trial_stdev: number | null; all_trials_pass: number | null; consistency: number | null;
  };
  categories: LabGroup[];
  latency: {
    n: number; mean_ms: number | null; median_ms: number | null; p90_ms: number | null; p95_ms: number | null; p99_ms: number | null; p99_note: string;
    ttft: { n: number; median_ms: number | null; p95_ms: number | null } | null; output_tokens_per_second: number | null;
    requests_per_second: number | null; concurrency: number; error_rate: number | null; timeout_rate: number | null; source: string; includes_network: boolean;
  };
  cost: {
    input_tokens: number; output_tokens: number; cached_tokens: number; without_usage: number; estimated_usd: number | null; complete: boolean;
    per_request_usd: number | null; per_success_usd: number | null; price: PriceEntry | null; price_version: number | null; unavailable: string;
  };
  wall_seconds: number; observed_models: Record<string, number>; synthetic: boolean;
  acceptance: { version: number; verdict: "none" | "pass" | "fail" | "insufficient"; criteria: LabCriterion[]; blockers: string[] };
  calibration?: LabCalibration;
  robustness?: { conditions: { condition: string; tasks: number; rate: number | null; change?: PairedDifference | null }[] };
  multilingual?: { languages: LabGroup[]; weakest: string | null; cross_language_agreement: number | null; translation: { language: string; mean_chrf: number | null; n: number }[] };
  long_context?: { grid: (LabGroup & { length: number; depth: number })[]; lengths: (LabGroup & { input_tokens_median: number | null })[] };
  coding?: { programs: number; all_tests_pass: number | null; test_pass_rate: number | null; compiled: number | null; outcomes: Record<string, number>; pass_at_k: Record<string, number | null>; pass_at_k_note: string };
  refusals?: LabClassification & { over_refusal_rate: number | null; harmful_answered_rate: number | null };
  grounding?: { unsupported_rate: number | null; wrongly_declined_rate: number | null; n: number };
  structured?: { json_valid: number | null; schema_valid: number | null; field_accuracy: number | null; completeness: number | null };
  classification?: LabClassification;
  regression?: { n: number; mae: number | null; mse: number | null; rmse: number | null; r2: number | null; without_prediction: number };
}
export interface LabModel {
  id: string; name: string; provider: string; model: string; version_label: string; deployment: "api" | "local" | "synthetic";
  credential_id: string | null; modalities: ("text" | "image")[]; context_window: number | null; context_source: string; parameters: Json;
  runtime: { artifact?: string; quantization?: string; engine?: string; hardware?: string; gpu_memory_gb?: number | null; cpu?: string; ram_gb?: number | null; batch?: string };
  notes: string; active: boolean; status: "untested" | "connected" | "failed"; status_detail: string; observed_model: string;
  last_verified_at: string | null; created_at: string; evaluations: number; last_evaluated_at: string | null;
  adapter: { images: boolean; logprobs: boolean; streaming: boolean; synthetic: boolean };
}
export interface LabEvaluationRow {
  id: string; profile_id: string; model_name: string; group_id: string; name: string; capability: string; status: string; trials: number; seed: number;
  protocol: LabProtocol; protocol_hash: string; synthetic: boolean; total: number; done: number; cost_usd: number | null; error: string;
  created_at: string; finished_at: string | null; rate: number | null; interval: LabInterval | null; counts: Record<string, number> | null;
  verdict: string; latency_median_ms: number | null; latency_p95_ms: number | null; experiment_id: string | null;
  model_snapshot: { provider: string; model: string; version_label: string; deployment: string; software_version: string };
  limits: { max_cost_usd: number; max_total_tokens: number; concurrency: number; timeout_s: number; max_retries: number; stream: boolean };
}
export interface LabGovernance {
  benchmark_id?: string; capability?: string; objective?: string; scoring?: string; source?: string; source_url?: string; paper?: string; license?: string;
  split?: "train" | "dev" | "test" | "holdout"; task?: string; protocol?: string; modality?: string; confidence?: string; limitations?: string[]; contamination?: string;
  synthetic?: boolean; references?: { model: string; value: string; source_url: string; conditions: string }[];
  acceptance?: { version: number; criteria: { metric: string; threshold: number; rationale: string }[]; minimum_tasks: number; max_failure_rate: number };
}
export interface LabEvaluation extends Omit<LabEvaluationRow, "rate" | "interval" | "counts" | "verdict" | "latency_median_ms" | "latency_p95_ms"> {
  summary: LabSummary; estimate: LabEstimate; authorized_by: string | null; dataset: { id: string; name: string; governance: LabGovernance } | null;
  not_reproducible: string[]; started_at: string | null; input_tokens: number; output_tokens: number;
}
export interface LabEstimate {
  profile_id: string; name: string; synthetic: boolean; cases: number; requests: number; requests_with_retries: number; input_tokens: number;
  output_tokens_likely: number; output_tokens_max: number; cost_usd_likely: number | null; cost_usd_max: number | null; authorization_required: boolean;
  reasons: string[]; warnings: string[]; method: string; authorization_token: string;
}
export interface LabCapability {
  key: string; name: string; measures: string; not_measured: string; suites: { key: string; name: string; scoring: string }[];
}
export interface LabCoverage {
  capabilities: LabCapability[];
  models: {
    id: string; name: string; provider: string; model: string; modalities: string[]; unsupported_modalities: string[]; unavailable_metrics: string[]; scope: string;
    cells: Record<string, {
      status: "evaluated" | "not_evaluated" | "not_supported"; reason: string; not_measured: string;
      results: { evaluation_id: string; dataset: string; dataset_version: number; rate: number | null; interval: LabInterval; tasks: number; at: string }[];
    }>;
  }[];
}
export interface LabBenchmark {
  dataset_id: string; name: string; description: string; synthetic: boolean; version_id: string; version: number; cases: number;
  governance: LabGovernance; evaluations: number;
}
export interface LabCatalogue {
  items: LabBenchmark[];
  suites: { key: string; name: string; capability: string; objective: string; scoring: string; limitations: string[]; installed: boolean; size: number; modality?: string; confidence?: string }[];
  external: { key: string; name: string; capability: string; repo: string; config: string; configs: string[]; split: string; paper: string; license: string; size: string; objective: string; scoring: string; limitations: string[]; contamination: string; url: string; checked: string }[];
  not_included: { name: string; url: string; reason: string }[];
  capabilities: Record<string, { name: string; measures: string; not_measured: string }>;
  scorers: Record<string, string>;
  acceptance_metrics: Record<string, { name: string; direction: "min" | "max"; unit: "share" | "number" | "ms" }>;
  code_enabled: boolean;
}
export interface LabIntegrity {
  cases: number; status: string; scoring_methods: Record<string, string>;
  checks: { key: string; title: string; status: "pass" | "warn" | "fail" | "info" | "unknown" | "not_run"; detail: string; items: unknown[] }[];
}
export interface LabComparison {
  evaluations: { id: string; name: string; profile_id: string; status: string; model: { model: string }; protocol: LabProtocol; trials: number; synthetic: boolean; summary: LabSummary }[];
  pairs: (PairedDifference & { a: string; b: string; a_name: string; b_name: string; p: number; p_adjusted: number; conclusion: string })[];
  not_comparable: { a: string; b: string; differences: { setting: string; a: unknown; b: unknown }[] }[];
  categories: { category: string; values: Record<string, { rate: number | null; tasks: number; interval: LabInterval }> }[];
  run_differences: { setting: string; values: Record<string, unknown> }[]; method: string; limitations: string[];
}
export interface LabDrift {
  protocol_hash: string; dataset: string; dataset_version: number;
  points: { id: string; at: string; rate: number | null; interval: LabInterval | null; trials: number; identity: { requested: string; reported: string[]; label: string } }[];
  changes: (PairedDifference & { from: string; to: string; p: number; p_adjusted: number; kind: string; explanation: string })[];
}

export interface Measure { value: number | null; k: number; n: number; interval: [number, number] | null }
export interface AccuracyCheck {
  reader: string; data: string; use: string; headline: string; measured: Record<string, Measure>;
  before?: Record<string, Measure> | null;
}
export interface Accuracy {
  readers: { key: string; name: string; description: string; used_in: string }[];
  measured_on: string | null; checks: AccuracyCheck[]; notes: string[];
}
export interface ReaderResult { result: string; found: number; note?: string; text?: string; marks?: { start: number; text: string }[] }

export type Verdict = "pass" | "fail" | "insufficient";
export interface GateResult {
  benchmark: string; verdict: Verdict; blockers: string[]; synthetic: boolean;
  configurations: {
    label: string; verdict: Verdict;
    checks: { rule: string; limit: number; value: number | null; verdict: Verdict; note: string; low?: number | null; high?: number | null; tasks?: number }[];
  }[];
}

export interface AlignedStep { span_id: string; name: string; kind: string; status: string; duration_ms: number | null; error_type: string; error_message: string; input: unknown; output: unknown }
export type RunSide = Pick<RunRow, "id" | "number" | "agent_id" | "status" | "outcome" | "primary_failure" | "duration_ms" | "model" | "model_calls" | "tool_calls" | "tool_errors" | "retries" | "input_tokens" | "output_tokens" | "cost_usd" | "case_key" | "trial" | "started_at" | "agent_name"> & { input: unknown; output: unknown };
export interface RunComparison {
  a: RunSide; b: RunSide; same_task: boolean; same_answer: boolean; first_difference: number | null;
  counts: Record<"same" | "different" | "only_a" | "only_b", number>;
  steps: { state: "same" | "different" | "only_a" | "only_b"; a: AlignedStep | null; b: AlignedStep | null; changes: string[] }[];
}
