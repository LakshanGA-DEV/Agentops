"""Routes for another program that brings checked data and starts evaluations. They use an API key, not a session."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import func, select

from .. import datasets
from ..config import get_settings
from ..context import KeyContext, api_key_access, audit
from ..demo import add_agent_version
from ..engine.agent_config import AgentConfig
from ..engine.benchmarks import benchmark_results, create_benchmark, execute_benchmark
from ..errors import AppError, bad_request, conflict
from ..evaluation import REGISTRY
from ..jobs import submit
from ..models import (
    Agent,
    AgentVersion,
    Benchmark,
    BenchmarkConfig,
    Dataset,
    DatasetVersion,
    Evaluator,
    EvaluatorVersion,
    Run,
    TestCase,
)
from ..security import limiter
from .agents import check_config
from .benchmarks import BenchmarkIn, stop_benchmark
from .common import Body, owned, row
from .datasets import _require_valid
from .projects import full_settings

router = APIRouter(prefix="/ci", tags=["pipeline"])


class Provenance(Body):
    """The exact outside dataset version behind the cases, and its verdict."""

    dataset_id: str = Field(min_length=1, max_length=300)
    version: str = Field(min_length=1, max_length=100)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verdict: Literal["PASS", "WARNING", "BLOCK"]
    quality_score: float | None = Field(None, ge=0, le=100)
    decision_hash: str = Field("", max_length=64)
    checked_at: datetime | None = None
    checked_by: str = Field("", max_length=120)
    findings: list[str] = Field(default_factory=list, max_length=50)
    source_url: str = Field("", max_length=1000, pattern=r"^(https?://.*)?$")
    trail_url: str = Field("", max_length=1000, pattern=r"^(https?://.*)?$")


class CheckedDatasetIn(Body):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=4000)
    note: str = Field("", max_length=500)
    cases: list[dict[str, Any]] = Field(min_length=1, max_length=datasets.MAX_CASES)
    provenance: Provenance


class EvaluatorIn(Body):
    name: str = Field(min_length=1, max_length=120)
    type: Literal["exact_match", "expected_output"] = "expected_output"


class HttpAgentIn(Body):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=4000)
    endpoint: str = Field(max_length=2000, pattern=r"^https?://")


def _audit(ctx: KeyContext, action: str, target: str, **details: Any) -> None:
    audit(ctx.db, ctx.project.workspace_id, None, action, target, ctx.project.id, by_key=ctx.key.name, **details)


@router.post("/datasets", status_code=201)
def pin(body: CheckedDatasetIn, ctx: KeyContext = Depends(api_key_access("datasets"))) -> dict[str, Any]:
    """Store cases made from a checked dataset version. The same cases with the same provenance are stored once.
    Blocked data is refused here, so it never becomes a dataset at all."""
    provenance = body.provenance.model_dump(mode="json")
    if body.provenance.verdict == "BLOCK":
        _audit(ctx, "dataset.refused", body.name, source=body.provenance.dataset_id, sha256=body.provenance.sha256)
        ctx.db.commit()
        raise AppError(409, "blocked_dataset", "The quality gate blocked this dataset version, so it was not stored")
    cases, problems = datasets.validate_cases(body.cases)
    _require_valid(problems)
    dataset = ctx.db.scalar(select(Dataset).where(Dataset.project_id == ctx.project.id, Dataset.name == body.name))
    if dataset is None:
        dataset = Dataset(project_id=ctx.project.id, name=body.name, description=body.description)
        ctx.db.add(dataset)
        ctx.db.flush()
    try:
        version = datasets.add_version(
            ctx.db, dataset, cases, origin="pipeline", note=body.note, created_by=ctx.key.created_by,
            provenance=provenance,
        )  # fmt: skip
        created = True
        _audit(ctx, "dataset.version_created", dataset.name, version=version.number, cases=len(cases))
    except AppError as exc:
        if exc.code != "no_changes":
            raise
        version = ctx.db.get_one(DatasetVersion, dataset.current_version_id)
        created = False
    ctx.db.commit()
    return {
        "dataset_id": dataset.id,
        "name": dataset.name,
        "version": row(version),
        "created": created,
        "problems": problems,
    }


@router.get("/agents")
def agents(ctx: KeyContext = Depends(api_key_access("read"))) -> list[dict[str, Any]]:
    """Agents that a benchmark here can start. The configuration is left out."""
    out = []
    query = select(Agent).where(Agent.project_id == ctx.project.id, Agent.kind != "sdk", Agent.status == "active")
    for agent in ctx.db.scalars(query.order_by(Agent.created_at)):
        version = ctx.db.get(AgentVersion, agent.current_version_id) if agent.current_version_id else None
        if version is not None:
            out.append(
                {
                    "id": agent.id,
                    "name": agent.name,
                    "kind": agent.kind,
                    "version_id": version.id,
                    "version": version.number,
                    "provider": version.config.get("provider", ""),
                    "model": version.config.get("model", ""),
                }
            )
    ctx.db.commit()
    return out


@router.put("/agents")
def connect_agent(body: HttpAgentIn, ctx: KeyContext = Depends(api_key_access("agents"))) -> dict[str, Any]:
    """Connect an agent that answers over HTTP. The same name gets a new version when its address changed. Other kinds
    of agents, and agents with this name that work differently, are not touched."""
    config = AgentConfig(provider="http", endpoint=body.endpoint)  # type: ignore[call-arg]
    if problems := check_config(ctx.db, ctx.project.id, "http", config):
        raise bad_request(problems[0], problems)
    agent = ctx.db.scalar(select(Agent).where(Agent.project_id == ctx.project.id, Agent.name == body.name))
    if agent is None:
        agent = Agent(
            project_id=ctx.project.id, name=body.name, description=body.description, framework="custom", kind="http",
            tags=["pipeline"],
        )  # fmt: skip
        ctx.db.add(agent)
        ctx.db.flush()
        _audit(ctx, "agent.created", agent.name)
    elif agent.kind != "http":
        raise conflict(f"'{body.name}' already exists and is not an HTTP agent. Choose another name.")
    if agent.status != "active":
        raise conflict(f"'{body.name}' is not active. Activate it in the web application first.")
    version = ctx.db.get(AgentVersion, agent.current_version_id) if agent.current_version_id else None
    if version is None or version.config.get("endpoint") != body.endpoint:
        version = add_agent_version(
            ctx.db, agent, config.model_dump(mode="json"), "Connected by a pipeline", ctx.key.created_by
        )
    ctx.db.commit()
    return {"id": agent.id, "name": agent.name, "version_id": version.id, "version": version.number}


@router.put("/evaluators")
def ensure_evaluator(body: EvaluatorIn, ctx: KeyContext = Depends(api_key_access("datasets"))) -> dict[str, Any]:
    """The evaluator with this name, created when it is new. Only the two that compare with the expected answer."""
    query = select(Evaluator).where(Evaluator.project_id == ctx.project.id, Evaluator.name == body.name)
    evaluator = ctx.db.scalar(query)
    if evaluator is None:
        config = REGISTRY[body.type].config_model().model_dump(mode="json")
        evaluator = Evaluator(project_id=ctx.project.id, name=body.name, type=body.type)
        ctx.db.add(evaluator)
        ctx.db.flush()
        version = EvaluatorVersion(
            evaluator_id=evaluator.id, number=1, config=config, threshold=1.0, note="Created by a pipeline",
            created_by=ctx.key.created_by,
        )  # fmt: skip
        ctx.db.add(version)
        ctx.db.flush()
        evaluator.current_version_id = version.id
        _audit(ctx, "evaluator.created", evaluator.name)
    elif evaluator.type != body.type:
        raise bad_request(f"'{body.name}' already exists and works differently. Choose another name.")
    ctx.db.commit()
    return {"id": evaluator.id, "name": evaluator.name, "version_id": evaluator.current_version_id}


@router.post("/benchmarks", status_code=202)
def start(body: BenchmarkIn, ctx: KeyContext = Depends(api_key_access("run"))) -> dict[str, Any]:
    """Run agents on a dataset version. This can cost money when they use a paid model."""
    limiter.check(f"execute:key:{ctx.key.id}", get_settings().execute_rate_per_minute)
    limits = full_settings(ctx.project)["execution"]
    if body.experiment_id:
        raise bad_request("Link a benchmark to an experiment in the web application")
    benchmark = create_benchmark(
        ctx.db,
        ctx.project,
        name=body.name,
        dataset_version_id=body.dataset_version_id,
        configs=[c.model_dump() for c in body.configurations],
        evaluator_version_ids=body.evaluator_version_ids,
        trials=body.trials,
        seed=body.seed,
        created_by=ctx.key.created_by,
        concurrency=limits["max_concurrency"],
    )
    if benchmark.total > limits["max_benchmark_runs"]:
        raise bad_request(
            f"This benchmark needs {benchmark.total:,} runs. The project limit is {limits['max_benchmark_runs']:,}."
        )
    _audit(ctx, "benchmark.started", benchmark.name, runs=benchmark.total)
    ctx.db.commit()
    submit(execute_benchmark, benchmark.id)
    return {k: getattr(benchmark, k) for k in ("id", "name", "status", "total")}


@router.post("/benchmarks/{benchmark_id}/cancel")
def cancel(benchmark_id: str, ctx: KeyContext = Depends(api_key_access("run"))) -> dict[str, Any]:
    """Stop a benchmark. Answers that already came in are kept."""
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.project.id, "Benchmark")
    stop_benchmark(ctx.db, benchmark)
    _audit(ctx, "benchmark.cancelled", benchmark.name)
    ctx.db.commit()
    return {k: getattr(benchmark, k) for k in ("id", "name", "status", "done", "total")}


@router.post("/benchmarks/{benchmark_id}/resume", status_code=202)
def resume(benchmark_id: str, ctx: KeyContext = Depends(api_key_access("run"))) -> dict[str, Any]:
    """Continue a benchmark that a restart of the server interrupted. Finished answers are not asked again."""
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.project.id, "Benchmark")
    if benchmark.status != "interrupted":
        raise conflict("Only an interrupted benchmark can be resumed")
    ctx.db.commit()
    submit(execute_benchmark, benchmark.id)
    return {k: getattr(benchmark, k) for k in ("id", "name", "status", "done", "total")}


@router.get("/benchmarks/{benchmark_id}/results")
def results(benchmark_id: str, ctx: KeyContext = Depends(api_key_access("read"))) -> dict[str, Any]:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.project.id, "Benchmark")
    out = {
        "id": benchmark.id,
        "name": benchmark.name,
        "status": benchmark.status,
        "dataset": benchmark.snapshot.get("dataset", {}),
        "trials": benchmark.trials,
        "seed": benchmark.seed,
        "results": benchmark_results(ctx.db, benchmark),
    }
    ctx.db.commit()
    return out


@router.get("/benchmarks/{benchmark_id}/runs")
def runs(
    benchmark_id: str,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    ctx: KeyContext = Depends(api_key_access("read")),
) -> dict[str, Any]:
    """One line per case, configuration and trial: what was expected, what came back and why it failed."""
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.project.id, "Benchmark")
    query = (
        select(Run, BenchmarkConfig.label, TestCase.expected)
        .join(BenchmarkConfig, BenchmarkConfig.id == Run.benchmark_config_id)
        .outerjoin(TestCase, TestCase.id == Run.test_case_id)
        .where(Run.benchmark_id == benchmark.id)
        .order_by(Run.number)
    )
    total = ctx.db.scalar(select(func.count()).select_from(Run).where(Run.benchmark_id == benchmark.id)) or 0
    items = [
        {
            "id": run.id,
            "number": run.number,
            "configuration": label,
            "case_key": run.case_key,
            "trial": run.trial,
            "status": run.status,
            "outcome": run.outcome,
            "input": run.input,
            "expected": expected,
            "output": run.output,
            "error": run.error_message,
            "failure": run.primary_failure,
        }
        for run, label, expected in ctx.db.execute(query.limit(limit).offset(offset))
    ]
    ctx.db.commit()
    return {"items": items, "total": total, "limit": limit, "offset": offset}
