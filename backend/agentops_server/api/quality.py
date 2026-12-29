"""Quality gate, run comparison, runs as test cases, and the readers with their measured accuracy."""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import datasets, readers
from ..config import get_settings
from ..context import KeyContext, ProjectContext, api_key_access, audit, project_access
from ..engine.align import compare_runs
from ..engine.benchmarks import create_benchmark, execute_benchmark
from ..engine.gate import GateRules, check_gate
from ..errors import AppError, bad_request, conflict
from ..jobs import submit
from ..models import Agent, Benchmark, BenchmarkConfig, Dataset, Run, Span, TestCase
from ..security import limiter
from .common import Body, owned, row
from .datasets import _plain
from .projects import full_settings

router = APIRouter(tags=["quality"])


# ---------------------------------------------------------------- quality gate


def _gate(db: Session, project_id: str, benchmark_id: str, rules: GateRules) -> dict[str, Any]:
    benchmark = owned(db, Benchmark, benchmark_id, project_id, "Benchmark")
    baseline = owned(db, Benchmark, rules.baseline_id, project_id, "Baseline") if rules.baseline_id else None
    return check_gate(db, benchmark, rules, baseline)


@router.post("/projects/{project_id}/benchmarks/{benchmark_id}/gate")
def gate(benchmark_id: str, rules: GateRules, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    """Check a benchmark against rules. Nothing is stored."""
    return _gate(ctx.db, ctx.pid, benchmark_id, rules)


@router.post("/ci/benchmarks/{benchmark_id}/gate")
def ci_gate(benchmark_id: str, rules: GateRules, ctx: KeyContext = Depends(api_key_access("read"))) -> dict[str, Any]:
    result = _gate(ctx.db, ctx.project.id, benchmark_id, rules)
    ctx.db.commit()
    return result


@router.get("/ci/benchmarks/{benchmark_id}")
def ci_status(benchmark_id: str, ctx: KeyContext = Depends(api_key_access("read"))) -> dict[str, Any]:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.project.id, "Benchmark")
    ctx.db.commit()
    return {k: getattr(benchmark, k) for k in ("id", "name", "status", "done", "total", "error")}


@router.post("/ci/benchmarks/{benchmark_id}/run", status_code=202)
def ci_run(benchmark_id: str, ctx: KeyContext = Depends(api_key_access("run"))) -> dict[str, Any]:
    """Repeat a benchmark with the agents as they are now: same tasks, trials and seed, current versions."""
    limiter.check(f"execute:key:{ctx.key.id}", get_settings().execute_rate_per_minute)
    old = owned(ctx.db, Benchmark, benchmark_id, ctx.project.id, "Benchmark")
    limits = full_settings(ctx.project)["execution"]
    if old.total > limits["max_benchmark_runs"]:
        raise bad_request(f"This benchmark needs {old.total:,} runs, more than the project allows")
    configs = []
    for c in ctx.db.scalars(
        select(BenchmarkConfig).where(BenchmarkConfig.benchmark_id == old.id).order_by(BenchmarkConfig.position)
    ):
        agent = ctx.db.get(Agent, c.agent_id) if c.agent_id else None
        if agent is None:
            raise conflict(f"The agent of configuration '{c.label}' no longer exists")
        configs.append(
            {
                "agent_id": agent.id,
                "agent_version_id": agent.current_version_id,
                "label": c.label,
                "overrides": c.overrides,
            }
        )
    new = create_benchmark(
        ctx.db,
        ctx.project,
        name=f"{re.sub(r' [(]check[)]$', '', old.name)} (check)"[:200],
        dataset_version_id=old.dataset_version_id,
        configs=configs,
        evaluator_version_ids=old.evaluator_version_ids,
        trials=old.trials,
        seed=old.seed,
        created_by=ctx.key.created_by,
        experiment_id=None,
        concurrency=limits["max_concurrency"],
    )
    workspace_id = ctx.project.workspace_id
    audit(
        ctx.db, workspace_id, None, "benchmark.started", new.name, ctx.project.id, by_key=ctx.key.name, check_of=old.id
    )
    ctx.db.commit()
    submit(execute_benchmark, new.id)
    return {"id": new.id, "name": new.name, "status": new.status, "baseline_id": old.id, "total": new.total}


# ---------------------------------------------------------------- runs


@router.get("/projects/{project_id}/compare-runs")
def compare(a: str, b: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    """Two runs, step by step."""
    if a == b:
        raise bad_request("Choose two different runs")
    first, second = (owned(ctx.db, Run, i, ctx.pid, "Run") for i in (a, b))
    spans = [
        list(ctx.db.scalars(select(Span).where(Span.run_id == r.id).order_by(Span.sequence))) for r in (first, second)
    ]
    out = compare_runs(first, second, *spans)
    for side, run in (("a", first), ("b", second)):
        agent = ctx.db.get(Agent, run.agent_id) if run.agent_id else None
        out[side]["agent_name"] = agent.name if agent else ""
    return out


class CaseFromRun(Body):
    dataset_id: str
    expected: Any = None
    category: str = Field("general", min_length=1, max_length=80)


@router.post("/projects/{project_id}/runs/{run_id}/test-case", status_code=201)
def to_test_case(
    run_id: str, body: CaseFromRun, ctx: ProjectContext = Depends(project_access("dataset.write"))
) -> dict[str, Any]:
    """Keep a run as a test case, so that the same mistake is noticed next time. Makes a new dataset version."""
    run = owned(ctx.db, Run, run_id, ctx.pid, "Run")
    dataset = owned(ctx.db, Dataset, body.dataset_id, ctx.pid, "Dataset")
    if run.input in (None, "") or (isinstance(run.input, dict) and "_not_captured" in run.input):
        raise conflict("This run has no stored input")
    existing = list(
        ctx.db.scalars(
            select(TestCase).where(TestCase.version_id == dataset.current_version_id).order_by(TestCase.position)
        )
    )
    if any(c.input == run.input for c in existing):
        raise conflict("This dataset already has a case with the same input")
    keys, key = {c.key for c in existing}, f"run-{run.number}"
    while key in keys:
        key += "x"
    case = {"key": key, "input": run.input, "expected": body.expected, "category": body.category}
    cases, problems = datasets.validate_cases([*map(_plain, existing), case])
    if len(cases) != len(existing) + 1:
        reason = problems[-1].get("message", "") if problems else ""
        raise AppError(422, "invalid_case", f"This run cannot become a test case. {reason}".strip())
    version = datasets.add_version(
        ctx.db, dataset, cases, origin="run", note=f"Added run #{run.number}", created_by=ctx.user.id
    )
    ctx.audit("dataset.version_created", dataset.name, version=version.number, from_run=run.number)
    ctx.db.commit()
    return {"case_key": key, "dataset_id": dataset.id, "version": row(version)}


# ---------------------------------------------------------------- readers


@router.get("/accuracy")
def accuracy() -> dict[str, Any]:
    """How often the automatic readers agree with people or with independent lists."""
    return readers.accuracy()


class TryIn(Body):
    text: str = Field(min_length=1, max_length=20_000)
    source: str = Field("", max_length=20_000)
    letters: str = Field("ABCD", pattern=r"^[A-J]{2,10}$")


@router.post("/projects/{project_id}/readers/{key}")
def try_reader(
    key: Literal["secrets", "figures", "refusals", "choices", "numbers"],
    body: TryIn,
    ctx: ProjectContext = Depends(project_access()),
) -> dict[str, Any]:
    """Run one reader on your own text. Nothing is stored."""
    limiter.check(f"try:{ctx.user.id}", 120)
    return readers.try_reader(key, body.text, body.source, body.letters)
