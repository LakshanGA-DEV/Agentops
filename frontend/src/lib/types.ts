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
  execution: { max_concurrency: number; max_benchmark_runs: number; monthly_cost_alert_usd: number | null };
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
  note: string; created_at: string; benchmarks: number; current: boolean;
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
  id: string; label: string; agent_id: string; provider: string; model: string; architecture: string; overrides: Json;
  metrics: Metrics; scores: Record<string, { nature: string; mean: number; count: number }>;
}
export interface Comparison {
  baseline: string; candidate: string; tasks: number; difference: number; low: number; high: number; better: number;
  worse: number; equal: number; distinguishable: boolean;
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
  dataset?: { name: string; version: number; content_hash: string }; trials?: number; seed?: number;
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
  cases: { key: string; title: string; category: string; severity: string; task: string; tools: string[]; remediation: string }[];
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
  provider: string; model: string; input_per_million: number; output_per_million: number; source: string; synthetic: boolean;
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
