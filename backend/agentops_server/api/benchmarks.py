"""Benchmarks, experiments and their reports."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import ProjectContext, project_access
from ..db import utcnow
from ..engine.benchmarks import benchmark_results, create_benchmark, execute_benchmark
from ..errors import bad_request, conflict
from ..jobs import submit
from ..models import Benchmark, BenchmarkConfig, Dataset, DatasetVersion, Experiment, Run
from ..reports import csv_safe, experiment_data, markdown_report, runs_csv
from ..security import limiter
from .common import Body, owned, row
from .projects import full_settings

router = APIRouter(prefix="/projects/{project_id}", tags=["benchmarks"])


class ConfigIn(Body):
    agent_id: str
    agent_version_id: str | None = None
    label: str = Field("", max_length=160)
    overrides: dict[str, Any] = Field(default_factory=dict)


class BenchmarkIn(Body):
    name: str = Field(min_length=1, max_length=200)
    dataset_version_id: str
    configurations: list[ConfigIn] = Field(min_length=1, max_length=12)
    evaluator_version_ids: list[str] = Field(default_factory=list, max_length=20)
    trials: int = Field(3, ge=1, le=100)
    seed: int = Field(0, ge=0, le=2**31 - 1)
    experiment_id: str | None = None


def _summary(ctx: ProjectContext, benchmark: Benchmark) -> dict[str, Any]:
    labels = list(
        ctx.db.scalars(
            select(BenchmarkConfig.label)
            .where(BenchmarkConfig.benchmark_id == benchmark.id)
            .order_by(BenchmarkConfig.position)
        )
    )
    counts = {
        o: n
        for o, n in ctx.db.execute(
            select(Run.outcome, func.count()).where(Run.benchmark_id == benchmark.id).group_by(Run.outcome)
        )
    }
    scored = counts.get("pass", 0) + counts.get("fail", 0)
    return row(
        benchmark,
        "snapshot",
        labels=labels,
        dataset=benchmark.snapshot.get("dataset", {}),
        success_rate=counts.get("pass", 0) / scored if scored else None,
    )


def stop_benchmark(db: Session, benchmark: Benchmark) -> None:
    if benchmark.status not in {"queued", "running", "interrupted"}:
        raise conflict("This benchmark has already ended")
    benchmark.status, benchmark.finished_at = "cancelled", utcnow()
    for run in db.scalars(select(Run).where(Run.benchmark_id == benchmark.id, Run.status == "queued")):
        run.status = "cancelled"


@router.get("/benchmarks")
def list_benchmarks(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    query = select(Benchmark).where(Benchmark.project_id == ctx.pid).order_by(Benchmark.created_at.desc()).limit(200)
    return [_summary(ctx, b) for b in ctx.db.scalars(query)]


@router.post("/benchmarks", status_code=202)
def create(body: BenchmarkIn, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    limits = full_settings(ctx.project)["execution"]
    if body.experiment_id:
        owned(ctx.db, Experiment, body.experiment_id, ctx.pid, "Experiment")
    benchmark = create_benchmark(
        ctx.db,
        ctx.project,
        name=body.name,
        dataset_version_id=body.dataset_version_id,
        configs=[c.model_dump() for c in body.configurations],
        evaluator_version_ids=body.evaluator_version_ids,
        trials=body.trials,
        seed=body.seed,
        created_by=ctx.user.id,
        experiment_id=body.experiment_id,
        concurrency=limits["max_concurrency"],
    )
    if benchmark.total > limits["max_benchmark_runs"]:
        raise bad_request(
            f"This benchmark needs {benchmark.total:,} runs. The project limit is {limits['max_benchmark_runs']:,}."
        )
    ctx.audit("benchmark.started", benchmark.name, runs=benchmark.total)
    ctx.db.commit()
    submit(execute_benchmark, benchmark.id)
    return row(benchmark)


@router.get("/benchmarks/{benchmark_id}")
def detail(benchmark_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.pid, "Benchmark")
    return row(benchmark, results=benchmark_results(ctx.db, benchmark))


@router.post("/benchmarks/{benchmark_id}/cancel")
def cancel(benchmark_id: str, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.pid, "Benchmark")
    stop_benchmark(ctx.db, benchmark)
    ctx.audit("benchmark.cancelled", benchmark.name)
    ctx.db.commit()
    return row(benchmark)


@router.post("/benchmarks/{benchmark_id}/resume", status_code=202)
def resume(benchmark_id: str, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.pid, "Benchmark")
    if benchmark.status != "interrupted":
        raise conflict("Only an interrupted benchmark can be resumed")
    submit(execute_benchmark, benchmark.id)
    return row(benchmark)


@router.post("/benchmarks/{benchmark_id}/rerun", status_code=202)
def rerun(benchmark_id: str, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    """Start again with the same dataset version, configurations, evaluators, trials and seed."""
    old = owned(ctx.db, Benchmark, benchmark_id, ctx.pid, "Benchmark")
    configs = ctx.db.scalars(
        select(BenchmarkConfig).where(BenchmarkConfig.benchmark_id == old.id).order_by(BenchmarkConfig.position)
    )
    new = create_benchmark(
        ctx.db,
        ctx.project,
        name=f"{old.name} (rerun)"[:200],
        dataset_version_id=old.dataset_version_id,
        configs=[
            {
                "agent_id": c.agent_id,
                "agent_version_id": c.agent_version_id,
                "label": c.label,
                "overrides": c.overrides,
            }
            for c in configs
        ],
        evaluator_version_ids=old.evaluator_version_ids,
        trials=old.trials,
        seed=old.seed,
        created_by=ctx.user.id,
        experiment_id=old.experiment_id,
        concurrency=old.settings.get("concurrency", 4),
    )
    ctx.audit("benchmark.started", new.name, rerun_of=old.id)
    ctx.db.commit()
    submit(execute_benchmark, new.id)
    return row(new)


@router.delete("/benchmarks/{benchmark_id}")
def remove(benchmark_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, bool]:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.pid, "Benchmark")
    if benchmark.status in {"queued", "running"}:
        raise conflict("Cancel this benchmark before deleting it")
    ctx.audit("benchmark.deleted", benchmark.name, runs=benchmark.total)
    ctx.db.execute(delete(Run).where(Run.benchmark_id == benchmark.id))
    ctx.db.execute(delete(Benchmark).where(Benchmark.id == benchmark.id))
    ctx.db.commit()
    return {"ok": True}


@router.get("/benchmarks/{benchmark_id}/export")
def export(
    benchmark_id: str,
    format: Literal["json", "csv"] = "json",
    ctx: ProjectContext = Depends(project_access("data.export")),
) -> Response:
    benchmark = owned(ctx.db, Benchmark, benchmark_id, ctx.pid, "Benchmark")
    ctx.audit("data.exported", benchmark.name, format=format)
    ctx.db.commit()
    if format == "csv":
        return Response(runs_csv(ctx.db, [benchmark]), media_type="text/csv")
    data = {"benchmark": row(benchmark), "results": benchmark_results(ctx.db, benchmark)}
    return Response(json.dumps(data, indent=2, default=str), media_type="application/json")


# ---------------------------------------------------------------- experiments


class ExperimentIn(Body):
    title: str = Field(min_length=1, max_length=200)
    research_question: str = Field("", max_length=5000)
    hypothesis: str = Field("", max_length=5000)
    design: str = Field("", max_length=10_000)
    variables: dict[str, str] = Field(default_factory=dict)
    limitations: str = Field("", max_length=10_000)
    interpretation: str = Field("", max_length=20_000)
    status: Literal["draft", "active", "completed"] = "draft"


class ExperimentPatch(Body):
    title: str | None = Field(None, min_length=1, max_length=200)
    research_question: str | None = Field(None, max_length=5000)
    hypothesis: str | None = Field(None, max_length=5000)
    design: str | None = Field(None, max_length=10_000)
    variables: dict[str, str] | None = None
    limitations: str | None = Field(None, max_length=10_000)
    interpretation: str | None = Field(None, max_length=20_000)
    status: Literal["draft", "active", "completed"] | None = None
    benchmark_ids: list[str] | None = None


@router.get("/experiments")
def list_experiments(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    out = []
    query = select(Experiment).where(Experiment.project_id == ctx.pid).order_by(Experiment.created_at.desc())
    for experiment in ctx.db.scalars(query):
        linked = list(ctx.db.scalars(select(Benchmark).where(Benchmark.experiment_id == experiment.id)))
        out.append(
            row(
                experiment,
                benchmarks=len(linked),
                runs=sum(b.total for b in linked),
                running=any(b.status in {"queued", "running"} for b in linked),
            )
        )
    return out


@router.post("/experiments", status_code=201)
def create_experiment(
    body: ExperimentIn, ctx: ProjectContext = Depends(project_access("experiment.write"))
) -> dict[str, Any]:
    codes = ctx.db.scalars(select(Experiment.code).where(Experiment.project_id == ctx.pid))
    number = max((int(c.split("-")[1]) for c in codes), default=0) + 1
    experiment = Experiment(project_id=ctx.pid, code=f"EXP-{number:03d}", created_by=ctx.user.id, **body.model_dump())
    ctx.db.add(experiment)
    ctx.audit("experiment.created", experiment.title)
    ctx.db.commit()
    return row(experiment)


@router.get("/experiments/{experiment_id}")
def experiment_detail(experiment_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    experiment = owned(ctx.db, Experiment, experiment_id, ctx.pid, "Experiment")
    data = experiment_data(ctx.db, experiment)
    return row(experiment, benchmarks=data["benchmarks"], model_evaluations=data["model_evaluations"])


@router.patch("/experiments/{experiment_id}")
def update_experiment(
    experiment_id: str, body: ExperimentPatch, ctx: ProjectContext = Depends(project_access("experiment.write"))
) -> dict[str, Any]:
    experiment = owned(ctx.db, Experiment, experiment_id, ctx.pid, "Experiment")
    changes = body.model_dump(exclude_none=True)
    benchmark_ids = changes.pop("benchmark_ids", None)
    for key, value in changes.items():
        setattr(experiment, key, value)
    if benchmark_ids is not None:
        wanted = [owned(ctx.db, Benchmark, b, ctx.pid, "Benchmark") for b in benchmark_ids]
        for linked in ctx.db.scalars(select(Benchmark).where(Benchmark.experiment_id == experiment.id)):
            linked.experiment_id = None
        for benchmark in wanted:
            benchmark.experiment_id = experiment.id
    ctx.audit("experiment.updated", experiment.title, fields=sorted(changes))
    ctx.db.commit()
    return row(experiment)


@router.delete("/experiments/{experiment_id}")
def delete_experiment(
    experiment_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))
) -> dict[str, bool]:
    """Delete the experiment. Its benchmarks are kept and become unlinked."""
    experiment = owned(ctx.db, Experiment, experiment_id, ctx.pid, "Experiment")
    for linked in ctx.db.scalars(select(Benchmark).where(Benchmark.experiment_id == experiment.id)):
        linked.experiment_id = None
    ctx.db.flush()
    ctx.db.delete(experiment)
    ctx.audit("experiment.deleted", experiment.title)
    ctx.db.commit()
    return {"ok": True}


@router.get("/experiments/{experiment_id}/report")
def report(
    experiment_id: str,
    format: Literal["markdown", "json", "csv"] = "markdown",
    ctx: ProjectContext = Depends(project_access("data.export")),
) -> Response:
    experiment = owned(ctx.db, Experiment, experiment_id, ctx.pid, "Experiment")
    ctx.audit("data.exported", experiment.title, format=format)
    ctx.db.commit()
    if format == "csv":
        linked = list(ctx.db.scalars(select(Benchmark).where(Benchmark.experiment_id == experiment.id)))
        return Response(runs_csv(ctx.db, linked), media_type="text/csv")
    data = experiment_data(ctx.db, experiment)
    if format == "json":
        return Response(json.dumps(data, indent=2, default=str), media_type="application/json")
    return Response(markdown_report(data), media_type="text/markdown")


@router.get("/export/summary.csv")
def summary_csv(ctx: ProjectContext = Depends(project_access("data.export"))) -> Response:
    """One row per benchmark configuration across the project."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["benchmark", "dataset", "dataset_version", "configuration", "scored_runs", "success_rate", "latency_p95_ms",
         "cost_usd_estimate", "synthetic"]
    )  # fmt: skip
    query = (
        select(Benchmark, DatasetVersion.number, Dataset.name)
        .join(DatasetVersion, DatasetVersion.id == Benchmark.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(Benchmark.project_id == ctx.pid)
        .order_by(Benchmark.created_at)
    )
    for benchmark, number, name in ctx.db.execute(query):
        for c in benchmark_results(ctx.db, benchmark)["configurations"]:
            m = c["metrics"]
            values = (benchmark.name, name, number, c["label"], m["scored"], m["measured"]["success_rate"],
                      m["measured"]["latency_p95_ms"], m["estimated"]["cost_usd"], m["synthetic"])  # fmt: skip
            writer.writerow(csv_safe(v) for v in values)
    return Response(buffer.getvalue(), media_type="text/csv")
