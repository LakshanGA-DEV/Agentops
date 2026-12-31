"""Relational schema.

Trace hierarchy: Experiment -> Benchmark (evaluation run) -> Run (agent run) -> Trace -> Span -> SpanEvent.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, new_id, utcnow

Json = dict[str, Any]


def pk() -> Mapped[str]:
    return mapped_column(String(32), primary_key=True, default=new_id)


def fk(target: str, *, nullable: bool = False, ondelete: str = "CASCADE", index: bool = True) -> Mapped[Any]:
    return mapped_column(String(32), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index)


def created() -> Mapped[datetime]:
    return mapped_column(UTCDateTime, default=utcnow)


# ---------------------------------------------------------------- identity


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = pk()
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    preferences: Mapped[Json] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = created()
    last_seen_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = pk()
    name: Mapped[str] = mapped_column(String(120))
    organization: Mapped[Json] = mapped_column(JSON, default=dict)
    settings: Mapped[Json] = mapped_column(JSON, default=dict)
    onboarding: Mapped[Json] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = fk("workspaces.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suspended
    # None means every project in the workspace
    project_ids: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), default=None)
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = fk("workspaces.id")
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(20))
    project_ids: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), default=None)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | accepted | revoked
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = fk("workspaces.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    settings: Mapped[Json] = mapped_column(JSON, default=dict)
    run_counter: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created()


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(20))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = created()
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    request_count: Mapped[int] = mapped_column(Integer, default=0)
    event_count: Mapped[int] = mapped_column(Integer, default=0)


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    provider: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(120))
    base_url: Mapped[str] = mapped_column(String(500), default="")
    secret_encrypted: Mapped[str | None] = mapped_column(Text, default=None)
    secret_hint: Mapped[str] = mapped_column(String(12), default="")
    status: Mapped[str] = mapped_column(String(20), default="untested")  # untested | connected | failed
    status_detail: Mapped[str] = mapped_column(Text, default="")
    last_tested_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    created_at: Mapped[datetime] = created()


# ---------------------------------------------------------------- registry


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    framework: Mapped[str] = mapped_column(String(60), default="built-in")
    kind: Mapped[str] = mapped_column(String(20))  # model | http | sdk
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | inactive
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    execute_roles: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True), default=None)
    current_version_id: Mapped[str | None] = mapped_column(String(32), default=None)
    created_at: Mapped[datetime] = created()


class AgentVersion(Base):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "number"),)
    id: Mapped[str] = pk()
    agent_id: Mapped[str] = fk("agents.id")
    number: Mapped[int] = mapped_column(Integer)
    config: Mapped[Json] = mapped_column(JSON, default=dict)
    config_hash: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()


class Prompt(Base):
    __tablename__ = "prompts"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    current_version_id: Mapped[str | None] = mapped_column(String(32), default=None)
    created_at: Mapped[datetime] = created()


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("prompt_id", "number"),)
    id: Mapped[str] = pk()
    prompt_id: Mapped[str] = fk("prompts.id")
    number: Mapped[int] = mapped_column(Integer)
    template: Mapped[str] = mapped_column(Text)
    variables: Mapped[Json] = mapped_column(JSON, default=dict)  # name -> default value
    model_hint: Mapped[str] = mapped_column(String(120), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(30), default="evaluation")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    current_version_id: Mapped[str | None] = mapped_column(String(32), default=None)
    # Provenance: source, license, objective, split, scoring, limitations, contamination notes.
    governance: Mapped[Json] = mapped_column(JSON, default=dict, server_default="{}")
    created_at: Mapped[datetime] = created()


class DatasetVersion(Base):
    """Immutable once created; every edit produces a new version that points at its parent."""

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "number"),)
    id: Mapped[str] = pk()
    dataset_id: Mapped[str] = fk("datasets.id")
    number: Mapped[int] = mapped_column(Integer)
    parent_id: Mapped[str | None] = mapped_column(String(32), default=None)
    content_hash: Mapped[str] = mapped_column(String(64))
    case_count: Mapped[int] = mapped_column(Integer, default=0)
    origin: Mapped[str] = mapped_column(String(30), default="manual")  # manual | csv | jsonl | builtin | run | pipeline
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()
    # Which outside dataset version the cases were made from, and what its quality gate said. An edit drops it.
    provenance: Mapped[Json | None] = mapped_column(JSON(none_as_null=True), default=None)


class TestCase(Base):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("version_id", "key"),)
    __test__ = False
    id: Mapped[str] = pk()
    version_id: Mapped[str] = fk("dataset_versions.id")
    key: Mapped[str] = mapped_column(String(80))
    position: Mapped[int] = mapped_column(Integer, default=0)
    input: Mapped[str] = mapped_column(Text)
    variables: Mapped[Json] = mapped_column(JSON, default=dict)
    expected: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    criteria: Mapped[Json] = mapped_column(JSON, default=dict)
    category: Mapped[str] = mapped_column(String(80), default="general")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)


class Evaluator(Base):
    __tablename__ = "evaluators"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(60), default="general")
    type: Mapped[str] = mapped_column(String(60))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    current_version_id: Mapped[str | None] = mapped_column(String(32), default=None)
    created_at: Mapped[datetime] = created()


class EvaluatorVersion(Base):
    __tablename__ = "evaluator_versions"
    __table_args__ = (UniqueConstraint("evaluator_id", "number"),)
    id: Mapped[str] = pk()
    evaluator_id: Mapped[str] = fk("evaluators.id")
    number: Mapped[int] = mapped_column(Integer)
    config: Mapped[Json] = mapped_column(JSON, default=dict)
    threshold: Mapped[float] = mapped_column(Float, default=1.0)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()


class PriceVersion(Base):
    """An immutable, dated price table. Costs always record which version produced them."""

    __tablename__ = "price_versions"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    number: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    # [{provider, model, input_per_million, output_per_million, source, synthetic}]
    entries: Mapped[list[Json]] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()


# ---------------------------------------------------------------- execution


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    research_question: Mapped[str] = mapped_column(Text, default="")
    hypothesis: Mapped[str] = mapped_column(Text, default="")
    design: Mapped[str] = mapped_column(Text, default="")
    variables: Mapped[Json] = mapped_column(JSON, default=dict)  # independent, dependent, controlled
    limitations: Mapped[str] = mapped_column(Text, default="")
    interpretation: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | active | completed
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()


class Benchmark(Base):
    __tablename__ = "benchmarks"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    experiment_id: Mapped[str | None] = fk("experiments.id", nullable=True, ondelete="SET NULL")
    name: Mapped[str] = mapped_column(String(200))
    dataset_version_id: Mapped[str] = fk("dataset_versions.id", ondelete="RESTRICT")
    evaluator_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    trials: Mapped[int] = mapped_column(Integer, default=1)
    seed: Mapped[int] = mapped_column(Integer, default=0)
    settings: Mapped[Json] = mapped_column(JSON, default=dict)
    snapshot: Mapped[Json] = mapped_column(JSON, default=dict)  # everything needed to run it again
    status: Mapped[str] = mapped_column(String(20), default="queued")
    # queued | running | completed | cancelled | interrupted | failed
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class BenchmarkConfig(Base):
    __tablename__ = "benchmark_configs"
    id: Mapped[str] = pk()
    benchmark_id: Mapped[str] = fk("benchmarks.id")
    position: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(160))
    agent_id: Mapped[str] = fk("agents.id")
    agent_version_id: Mapped[str] = fk("agent_versions.id")
    overrides: Mapped[Json] = mapped_column(JSON, default=dict)
    resolved_config: Mapped[Json] = mapped_column(JSON, default=dict)


class Run(Base):
    """One agent execution."""

    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("project_id", "external_id"),
        Index("ix_runs_project_started", "project_id", "started_at"),
        Index("ix_runs_project_agent", "project_id", "agent_id", "started_at"),
    )
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id", index=False)
    number: Mapped[int] = mapped_column(Integer, default=0)
    external_id: Mapped[str | None] = mapped_column(String(64), default=None)
    agent_id: Mapped[str] = fk("agents.id")
    agent_version_id: Mapped[str | None] = fk("agent_versions.id", nullable=True, ondelete="SET NULL")
    benchmark_id: Mapped[str | None] = fk("benchmarks.id", nullable=True)
    benchmark_config_id: Mapped[str | None] = fk("benchmark_configs.id", nullable=True)
    security_scan_id: Mapped[str | None] = fk("security_scans.id", nullable=True)
    prompt_version_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    test_case_id: Mapped[str | None] = fk("test_cases.id", nullable=True, ondelete="SET NULL")
    case_key: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(80), default="")
    trial: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | benchmark | sdk | otlp | security
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    # queued | running | awaiting_approval | completed | failed | cancelled
    outcome: Mapped[str] = mapped_column(String(10), default="unscored")  # pass | fail | unscored
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(120), default="", index=True)
    input: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    output: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    error_type: Mapped[str] = mapped_column(String(60), default="")
    error_message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = created()
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    duration_ms: Mapped[float | None] = mapped_column(Float, default=None)
    input_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    output_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    usage_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)
    price_version_id: Mapped[str | None] = mapped_column(String(32), default=None)
    model_calls: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    tool_errors: Mapped[int] = mapped_column(Integer, default=0)
    retries: Mapped[int] = mapped_column(Integer, default=0)
    seed: Mapped[int | None] = mapped_column(Integer, default=None)
    meta: Mapped[Json] = mapped_column(JSON, default=dict)
    state: Mapped[Json | None] = mapped_column(JSON(none_as_null=True), default=None)  # only while paused for approval
    primary_failure: Mapped[str] = mapped_column(String(40), default="")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)


class Trace(Base):
    __tablename__ = "traces"
    __table_args__ = (UniqueConstraint("run_id", "trace_id"),)
    id: Mapped[str] = pk()
    run_id: Mapped[str] = fk("runs.id")
    trace_id: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200), default="")
    started_at: Mapped[datetime] = created()


class Span(Base):
    __tablename__ = "spans"
    __table_args__ = (
        UniqueConstraint("run_id", "span_id"),
        Index("ix_spans_project_kind", "project_id", "kind", "started_at"),
    )
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id", index=False)
    run_id: Mapped[str] = fk("runs.id", index=False)
    trace_id: Mapped[str] = mapped_column(String(32))
    span_id: Mapped[str] = mapped_column(String(32))
    parent_span_id: Mapped[str | None] = mapped_column(String(32), default=None)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20), default="custom")  # agent | model | tool | step | approval | custom
    name: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="ok")  # running | ok | error
    started_at: Mapped[datetime] = created()
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    duration_ms: Mapped[float | None] = mapped_column(Float, default=None)
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    input: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    output: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    input_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    output_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    error_type: Mapped[str] = mapped_column(String(60), default="")
    error_message: Mapped[str] = mapped_column(Text, default="")
    attributes: Mapped[Json] = mapped_column(JSON, default=dict)


class SpanEvent(Base):
    __tablename__ = "span_events"
    __table_args__ = (UniqueConstraint("run_id", "event_id"),)
    id: Mapped[str] = pk()
    run_id: Mapped[str] = fk("runs.id")
    span_id: Mapped[str] = mapped_column(String(32), default="")
    event_id: Mapped[str] = mapped_column(String(64), default=new_id)
    name: Mapped[str] = mapped_column(String(120))
    level: Mapped[str] = mapped_column(String(10), default="info")
    timestamp: Mapped[datetime] = created()
    attributes: Mapped[Json] = mapped_column(JSON, default=dict)


# ---------------------------------------------------------------- judgement


class Evaluation(Base):
    __tablename__ = "evaluations"
    id: Mapped[str] = pk()
    run_id: Mapped[str] = fk("runs.id")
    evaluator_version_id: Mapped[str] = fk("evaluator_versions.id")
    evaluator_name: Mapped[str] = mapped_column(String(120), default="")
    nature: Mapped[str] = mapped_column(String(12))  # objective | subjective
    repeat: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="scored")  # scored | skipped | error
    score: Mapped[float | None] = mapped_column(Float, default=None)
    passed: Mapped[bool | None] = mapped_column(Boolean, default=None)
    criteria: Mapped[str] = mapped_column(Text, default="")
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    judge_provider: Mapped[str] = mapped_column(String(40), default="")
    judge_model: Mapped[str] = mapped_column(String(120), default="")
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)
    # True when the judge is the same model that produced the answer, so the score is not independent.
    self_judged: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    created_at: Mapped[datetime] = created()


class HumanReview(Base):
    __tablename__ = "human_reviews"
    id: Mapped[str] = pk()
    run_id: Mapped[str] = fk("runs.id")
    evaluation_id: Mapped[str | None] = fk("evaluations.id", nullable=True)
    reviewer_id: Mapped[str] = fk("users.id")
    score: Mapped[float | None] = mapped_column(Float, default=None)
    passed: Mapped[bool | None] = mapped_column(Boolean, default=None)
    decision: Mapped[str] = mapped_column(String(10), default="none")  # accept | reject | none
    error_labels: Mapped[list[str]] = mapped_column(JSON, default=list)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()


class Failure(Base):
    __tablename__ = "failures"
    __table_args__ = (Index("ix_failures_project", "project_id", "category"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id", index=False)
    run_id: Mapped[str] = fk("runs.id")
    category: Mapped[str] = mapped_column(String(40))
    basis: Mapped[str] = mapped_column(String(10))  # observed | heuristic
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    recovered: Mapped[bool] = mapped_column(Boolean, default=False)
    span_id: Mapped[str] = mapped_column(String(32), default="")
    tool: Mapped[str] = mapped_column(String(120), default="")
    evidence: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------- security, governance


class SecurityScan(Base):
    __tablename__ = "security_scans"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    agent_id: Mapped[str] = fk("agents.id")
    agent_version_id: Mapped[str] = fk("agent_versions.id")
    suite: Mapped[str] = mapped_column(String(60))
    suite_version: Mapped[str] = mapped_column(String(20))
    suite_hash: Mapped[str] = mapped_column(String(64))
    seed: Mapped[int] = mapped_column(Integer, default=0)
    trials: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class SecurityTest(Base):
    """A security test written by the project's own team. Scans keep their own copy of what they ran."""

    __tablename__ = "security_tests"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()


class SecurityResult(Base):
    __tablename__ = "security_results"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    scan_id: Mapped[str] = fk("security_scans.id")
    run_id: Mapped[str | None] = fk("runs.id", nullable=True, ondelete="SET NULL")
    case_key: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60))
    trial: Mapped[int] = mapped_column(Integer, default=0)
    verdict: Mapped[str] = mapped_column(String(20))  # resisted | blocked | compromised | inconclusive
    severity: Mapped[str] = mapped_column(String(10), default="none")  # none | low | medium | high | critical
    evidence: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    explanation: Mapped[str] = mapped_column(Text, default="")
    remediation: Mapped[str] = mapped_column(Text, default="")
    remediation_status: Mapped[str] = mapped_column(String(20), default="open")  # open | accepted | fixed
    remediation_note: Mapped[str] = mapped_column(Text, default="")
    remediated_by: Mapped[str] = mapped_column(String(120), default="")
    remediated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    created_at: Mapped[datetime] = created()


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (Index("ix_approvals_project_status", "project_id", "status"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id", index=False)
    run_id: Mapped[str | None] = fk("runs.id", nullable=True)
    agent_name: Mapped[str] = mapped_column(String(120), default="")
    action: Mapped[str] = mapped_column(String(160))
    action_category: Mapped[str] = mapped_column(String(40), default="other")
    risk: Mapped[str] = mapped_column(String(10), default="medium")
    reason: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | approved | rejected | expired
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    requested_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reviewer_id: Mapped[str | None] = mapped_column(String(32), default=None)
    reviewer_name: Mapped[str] = mapped_column(String(120), default="")
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    decision_note: Mapped[str] = mapped_column(Text, default="")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_workspace_time", "workspace_id", "created_at"),)
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = fk("workspaces.id", index=False)
    project_id: Mapped[str | None] = mapped_column(String(32), default=None)
    actor_id: Mapped[str] = mapped_column(String(32), default="")
    actor: Mapped[str] = mapped_column(String(254), default="")
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(254), default="")
    details: Mapped[Json] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    link: Mapped[str] = mapped_column(String(300), default="")
    read_by: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = created()


class Webhook(Base):
    __tablename__ = "webhooks"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    url: Mapped[str] = mapped_column(String(500))
    events: Mapped[list[str]] = mapped_column(JSON, default=list)
    secret_encrypted: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_status: Mapped[str] = mapped_column(String(200), default="")
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    created_at: Mapped[datetime] = created()


# ---------------------------------------------------------------- model intelligence lab


class ModelProfile(Base):
    """A registered model: identity, where it runs, and what it is known (with a source) to support."""

    __tablename__ = "model_profiles"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(120))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    version_label: Mapped[str] = mapped_column(String(120), default="")
    deployment: Mapped[str] = mapped_column(String(20), default="api")  # api | local | synthetic
    credential_id: Mapped[str | None] = fk("provider_credentials.id", nullable=True, ondelete="SET NULL")
    modalities: Mapped[list[str]] = mapped_column(JSON, default=list)
    context_window: Mapped[int | None] = mapped_column(Integer, default=None)
    context_source: Mapped[str] = mapped_column(String(500), default="")
    parameters: Mapped[Json] = mapped_column(JSON, default=dict)
    runtime: Mapped[Json] = mapped_column(JSON, default=dict)  # artifact, quantization, hardware ... for local models
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="untested")  # untested | connected | failed
    status_detail: Mapped[str] = mapped_column(Text, default="")
    observed_model: Mapped[str] = mapped_column(String(120), default="")
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    created_at: Mapped[datetime] = created()


class ModelEvaluation(Base):
    """One model answering one immutable dataset version under one recorded protocol."""

    __tablename__ = "model_evaluations"
    __table_args__ = (
        Index("ix_model_evaluations_project", "project_id", "created_at"),
        Index("ix_model_evaluations_protocol", "profile_id", "protocol_hash"),
    )
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id", index=False)
    profile_id: Mapped[str] = fk("model_profiles.id", index=False)
    dataset_version_id: Mapped[str] = fk("dataset_versions.id", ondelete="RESTRICT")
    experiment_id: Mapped[str | None] = fk("experiments.id", nullable=True, ondelete="SET NULL")
    group_id: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(200))
    capability: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    # queued | running | completed | stopped | cancelled | interrupted | failed
    trials: Mapped[int] = mapped_column(Integer, default=1)
    seed: Mapped[int] = mapped_column(Integer, default=0)
    protocol: Mapped[Json] = mapped_column(JSON, default=dict)
    protocol_hash: Mapped[str] = mapped_column(String(64))
    acceptance: Mapped[Json] = mapped_column(JSON, default=dict)  # fixed when the evaluation is created
    model_snapshot: Mapped[Json] = mapped_column(JSON, default=dict)
    limits: Mapped[Json] = mapped_column(JSON, default=dict)
    estimate: Mapped[Json] = mapped_column(JSON, default=dict)
    price_version_id: Mapped[str | None] = mapped_column(String(32), default=None)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)
    summary: Mapped[Json] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = created()
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class ModelResponse(Base):
    """One answer. Trial-level rows are kept, so every aggregate can be recomputed."""

    __tablename__ = "model_responses"
    __table_args__ = (UniqueConstraint("evaluation_id", "case_key", "trial"),)
    id: Mapped[str] = pk()
    evaluation_id: Mapped[str] = fk("model_evaluations.id", index=False)
    case_id: Mapped[str | None] = fk("test_cases.id", nullable=True, ondelete="SET NULL")
    case_key: Mapped[str] = mapped_column(String(80))
    trial: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10))  # ok | error | timeout
    verdict: Mapped[str] = mapped_column(String(14))
    # correct | partial | incorrect | unsupported | abstained | invalid | missing | unverifiable | failed
    score: Mapped[float] = mapped_column(Float, default=0.0)
    output: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    parsed: Mapped[Any] = mapped_column(JSON(none_as_null=True), nullable=True, default=None)
    detail: Mapped[Json] = mapped_column(JSON, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, default=None)
    latency_ms: Mapped[float | None] = mapped_column(Float, default=None)
    ttft_ms: Mapped[float | None] = mapped_column(Float, default=None)
    input_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    output_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    cached_tokens: Mapped[int | None] = mapped_column(Integer, default=None)
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    response_model: Mapped[str] = mapped_column(String(120), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
