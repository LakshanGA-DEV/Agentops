"""Benchmarks: identical tasks, several configurations, repeated trials, and honest statistics."""

from __future__ import annotations

import logging
import platform
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import __version__, stats
from ..adapters.synthetic import rng_for
from ..datasets import require_usable
from ..db import session_scope, utcnow
from ..errors import bad_request, not_found
from ..jobs import emit, notify
from ..lab.metrics import rate_interval, settle, sign_flip_p
from ..models import (
    Agent,
    AgentVersion,
    Benchmark,
    BenchmarkConfig,
    Dataset,
    DatasetVersion,
    Evaluation,
    Evaluator,
    EvaluatorVersion,
    Project,
    Run,
    TestCase,
)
from ..pricing import current_prices
from .agent_config import AgentConfig, digest
from .finalize import allocate_numbers, finalize_run
from .runtime import RunOptions, Runtime

log = logging.getLogger("agentops.benchmarks")
MAX_RUNS = 20_000


def merge_config(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in overrides.items():
        if key == "limits" and isinstance(value, dict):
            merged[key] = {**merged.get(key, {}), **value}
        else:
            merged[key] = value
    try:
        return AgentConfig.model_validate(merged).model_dump(mode="json")
    except ValidationError as exc:
        first = exc.errors()[0]
        raise bad_request(f"Invalid configuration: {'.'.join(map(str, first['loc']))}: {first['msg']}") from exc


def create_benchmark(
    db: Session,
    project: Project,
    *,
    name: str,
    dataset_version_id: str,
    configs: list[dict[str, Any]],
    evaluator_version_ids: list[str],
    trials: int,
    seed: int,
    created_by: str,
    experiment_id: str | None = None,
    concurrency: int = 4,
    virtual_start: datetime | None = None,
    virtual_span_hours: float = 0,
) -> Benchmark:
    version = db.get(DatasetVersion, dataset_version_id)
    dataset = db.get(Dataset, version.dataset_id) if version else None
    if version is None or dataset is None or dataset.project_id != project.id:
        raise not_found("Dataset version")
    require_usable(project.settings or {}, version)
    cases = list(db.scalars(select(TestCase).where(TestCase.version_id == version.id).order_by(TestCase.position)))
    if not cases:
        raise bad_request("This dataset version has no test cases")
    total = len(cases) * trials * len(configs)
    if total > MAX_RUNS:
        raise bad_request(f"This benchmark needs {total:,} runs. The limit is {MAX_RUNS:,}.")

    evaluators = []
    for version_id in evaluator_version_ids:
        ev = db.get(EvaluatorVersion, version_id)
        parent = db.get(Evaluator, ev.evaluator_id) if ev else None
        if ev is None or parent is None or parent.project_id != project.id:
            raise not_found("Evaluator version")
        evaluators.append(
            {
                "name": parent.name,
                "type": parent.type,
                "version": ev.number,
                "config": ev.config,
                "threshold": ev.threshold,
            }
        )

    prices = current_prices(db, project.id)
    benchmark = Benchmark(
        project_id=project.id,
        experiment_id=experiment_id,
        name=name,
        dataset_version_id=version.id,
        evaluator_version_ids=evaluator_version_ids,
        trials=trials,
        seed=seed,
        total=total,
        created_by=created_by,
        settings={
            "concurrency": concurrency,
            "virtual_start": virtual_start.isoformat() if virtual_start else None,
            "virtual_span_hours": virtual_span_hours,
        },
    )
    db.add(benchmark)
    db.flush()

    rows, snapshots, labels = [], [], set()
    for position, item in enumerate(configs):
        agent = db.get(Agent, item["agent_id"])
        if agent is None or agent.project_id != project.id:
            raise not_found("Agent")
        if agent.kind == "sdk":
            raise bad_request(f"{agent.name} runs in your own process, so a benchmark here cannot start it")
        agent_version = db.get(AgentVersion, item.get("agent_version_id") or agent.current_version_id)
        if agent_version is None or agent_version.agent_id != agent.id:
            raise not_found("Agent version")
        resolved = merge_config(agent_version.config, item.get("overrides") or {})
        label = (item.get("label") or f"{agent.name} v{agent_version.number}").strip()
        if label in labels:
            raise bad_request(f"Two configurations are both called '{label}'. Give each one its own name.")
        labels.add(label)
        config = BenchmarkConfig(
            benchmark_id=benchmark.id,
            position=position,
            label=label,
            agent_id=agent.id,
            agent_version_id=agent_version.id,
            overrides=item.get("overrides") or {},
            resolved_config=resolved,
        )
        db.add(config)
        db.flush()
        rows.append((config, agent, resolved))
        snapshots.append(
            {
                "label": label,
                "agent": agent.name,
                "agent_kind": agent.kind,
                "agent_version": agent_version.number,
                "config": resolved,
                "config_hash": digest(resolved),
            }
        )

    benchmark.snapshot = {
        "dataset": {
            "name": dataset.name,
            "version": version.number,
            "content_hash": version.content_hash,
            **({"provenance": version.provenance} if version.provenance else {}),
        },
        "evaluators": evaluators,
        "configurations": snapshots,
        "trials": trials,
        "seed": seed,
        "price_version": prices.number if prices else None,
        "software": {"agentops": __version__, "python": platform.python_version()},
        "created_at": utcnow().isoformat(),
    }

    # Interleave configurations so that slow periods at a provider affect all of them alike.
    number = allocate_numbers(db, project.id, total)
    base = utcnow()
    for trial in range(trials):
        for case in cases:
            for config, agent, _resolved in rows:
                db.add(
                    Run(
                        project_id=project.id,
                        number=number,
                        agent_id=agent.id,
                        agent_version_id=config.agent_version_id,
                        benchmark_id=benchmark.id,
                        benchmark_config_id=config.id,
                        test_case_id=case.id,
                        case_key=case.key,
                        category=case.category,
                        trial=trial,
                        source="benchmark",
                        input=case.input,
                        # The same seed for every configuration on the same task and trial: a paired design.
                        seed=rng_for("trial", seed, case.key, trial).randrange(2**31),
                        price_version_id=prices.id if prices else None,
                        started_at=base,
                        meta={"variables": case.variables} if case.variables else {},
                    )
                )
                number += 1
    return benchmark


def execute_benchmark(benchmark_id: str) -> None:
    with session_scope() as db:
        benchmark = db.get(Benchmark, benchmark_id)
        if benchmark is None or benchmark.status not in {"queued", "interrupted"}:
            return
        benchmark.status, benchmark.started_at = "running", benchmark.started_at or utcnow()
        configs = {
            c.id: c.resolved_config
            for c in db.scalars(select(BenchmarkConfig).where(BenchmarkConfig.benchmark_id == benchmark_id))
        }
        ids = list(
            db.scalars(
                select(Run.id).where(Run.benchmark_id == benchmark_id, Run.status == "queued").order_by(Run.number)
            )
        )
        synthetic = all(c.get("provider") == "synthetic" for c in configs.values())
        settings, evaluators = dict(benchmark.settings), list(benchmark.evaluator_version_ids)
        total = benchmark.total
    start = datetime.fromisoformat(settings["virtual_start"]) if settings.get("virtual_start") else None
    step = timedelta(hours=settings.get("virtual_span_hours") or 0) / max(total, 1)

    def one(item: tuple[int, str]) -> None:
        index, run_id = item
        with session_scope() as db:
            status = db.scalar(select(Benchmark.status).where(Benchmark.id == benchmark_id))
            run = db.get(Run, run_id)
            if status != "running" or run is None or run.status != "queued":
                return
            run.meta = {**run.meta, "config": configs[run.benchmark_config_id or ""]}
            Runtime(
                db,
                run,
                RunOptions(approval_mode="simulate", started_at=start + index * step if start else None),
            ).execute()
            # The full configuration lives on the benchmark, so it is not repeated on every run.
            run.meta = {k: v for k, v in run.meta.items() if k != "config"}
            finalize_run(db, run, evaluators, alert=False)
            db.execute(update(Benchmark).where(Benchmark.id == benchmark_id).values(done=Benchmark.done + 1))

    try:
        # Synthetic runs only use the CPU and the database, so extra threads would just wait for each other.
        workers = 1 if synthetic else max(1, min(int(settings.get("concurrency", 4)), 16))
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(one, enumerate(ids)))
    except Exception as exc:
        log.exception("benchmark failed", extra={"benchmark_id": benchmark_id})
        with session_scope() as db:
            benchmark = db.get(Benchmark, benchmark_id)
            if benchmark is not None:
                benchmark.status, benchmark.error = "failed", f"{type(exc).__name__}: {exc}"[:500]
                benchmark.finished_at = utcnow()
        return

    with session_scope() as db:
        benchmark = db.get(Benchmark, benchmark_id)
        if benchmark is None or benchmark.status != "running":
            return
        benchmark.status, benchmark.finished_at = "completed", utcnow()
        failing = db.scalar(
            select(func.count()).select_from(Run).where(Run.benchmark_id == benchmark_id, Run.outcome == "fail")
        )
        project = db.get(Project, benchmark.project_id)
        assert project is not None
        link = f"/benchmarks/{benchmark.id}"
        if failing:
            notify(db, project, "evaluation_failed", f"{benchmark.name}: {failing} of {total} runs failed", link)
        emit(db, project.id, "benchmark.completed", {"benchmark_id": benchmark.id, "runs": total, "failed": failing})


# ---------------------------------------------------------------- metrics


def summarise(runs: list[Run], seed: int = 0) -> dict[str, Any]:
    """Metrics for one configuration. Every number comes from stored runs."""
    # Databases return rows in any order. Sorting keeps the seeded bootstrap reproducible.
    runs = sorted(runs, key=lambda r: (r.case_key, r.trial))
    ended = [r for r in runs if r.status in {"completed", "failed"}]
    scored = [r for r in ended if r.outcome in {"pass", "fail"}]
    passed = sum(r.outcome == "pass" for r in scored)
    by_case: dict[str, list[Run]] = defaultdict(list)
    for r in scored:
        by_case[r.case_key].append(r)
    outcomes = [[r.outcome == "pass" for r in group] for group in by_case.values()]
    rates = [sum(o) / len(o) for o in outcomes]
    by_trial: dict[int, list[bool]] = defaultdict(list)
    for r in scored:
        by_trial[r.trial].append(r.outcome == "pass")
    trial_rates = [sum(by_trial[t]) / len(by_trial[t]) for t in sorted(by_trial)]
    latencies = [r.duration_ms for r in ended if r.duration_ms is not None]
    costs = [r.cost_usd for r in ended if r.cost_usd is not None]
    tokens = [r for r in ended if r.input_tokens is not None]
    tool_calls = sum(r.tool_calls for r in ended)
    calls = sum(r.model_calls + r.tool_calls for r in ended)
    k_max = max((len(o) for o in outcomes), default=0)
    interval = rate_interval(rates, len(by_trial), seed)  # not a point when every task passes
    all_priced = bool(ended) and all(r.meta.get("cost_complete") for r in ended)
    return {
        "runs": len(runs),
        "ended": len(ended),
        "scored": len(scored),
        "tasks": len(by_case),
        "measured": {
            "success_rate": passed / len(scored) if scored else None,
            "failure_rate": 1 - passed / len(scored) if scored else None,
            "error_rate": sum(r.status == "failed" for r in ended) / len(ended) if ended else None,
            "latency_mean_ms": stats.mean(latencies),
            "latency_p50_ms": stats.percentile(latencies, 0.5),
            "latency_p95_ms": stats.percentile(latencies, 0.95),
            "input_tokens": sum(r.input_tokens or 0 for r in tokens) if tokens else None,
            "output_tokens": sum(r.output_tokens or 0 for r in tokens) if tokens else None,
            "retries": sum(r.retries for r in ended),
            "retry_rate": sum(r.retries for r in ended) / calls if calls else None,
            "tool_calls": tool_calls,
            "tool_success_rate": 1 - sum(r.tool_errors for r in ended) / tool_calls if tool_calls else None,
        },
        "derived": {
            "success_interval": (interval["low"], interval["high"]) if interval["low"] is not None else None,
            "pass_hat_k": {str(k): stats.pass_hat_k(outcomes, k) for k in range(1, min(k_max, 8) + 1)},
            "output_consistency": stats.output_consistency(
                [[r.output for r in g if r.status == "completed"] for g in by_case.values()]
            ),
            "trial_rates": trial_rates,
            "trial_spread": stats.stdev(trial_rates),
        },
        "estimated": {
            "cost_usd": sum(costs) if costs else None,
            "cost_complete": all_priced,
            "cost_per_success_usd": sum(costs) / passed if costs and passed else None,
        },
        "synthetic": bool(runs) and all(r.synthetic for r in runs),
    }


def config_changes(baseline: dict[str, Any], other: dict[str, Any]) -> list[dict[str, Any]]:
    """The settings that differ between two agents, so a result can be tied to what was really changed."""
    quiet = {"credential_id"}
    return [
        {"setting": key, "from": baseline.get(key), "to": other.get(key)}
        for key in sorted(set(baseline) | set(other))
        if key not in quiet and baseline.get(key) != other.get(key)
    ]


def describe(comparison: dict[str, Any]) -> str:
    if comparison["distinguishable"]:
        leader = comparison["candidate"] if comparison["difference"] > 0 else comparison["baseline"]
        return f"{leader} did better on these tasks. The difference is unlikely to be chance."
    return "The evidence does not separate these two on these tasks."


def benchmark_results(db: Session, benchmark: Benchmark) -> dict[str, Any]:
    configs = list(
        db.scalars(
            select(BenchmarkConfig)
            .where(BenchmarkConfig.benchmark_id == benchmark.id)
            .order_by(BenchmarkConfig.position)
        )
    )
    runs = list(db.scalars(select(Run).where(Run.benchmark_id == benchmark.id)))
    grouped: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        grouped[run.benchmark_config_id or ""].append(run)

    scores: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    query = (
        select(
            Run.benchmark_config_id,
            Evaluation.evaluator_name,
            Evaluation.nature,
            func.avg(Evaluation.score),
            func.count(Evaluation.score),
        )
        .join(Run, Run.id == Evaluation.run_id)
        .where(Run.benchmark_id == benchmark.id, Evaluation.status == "scored")
        .group_by(Run.benchmark_config_id, Evaluation.evaluator_name, Evaluation.nature)
    )
    for config_id, name, nature, average, count in db.execute(query):
        scores[config_id or ""][name] = {"nature": nature, "mean": float(average), "count": count}

    rows, case_rates = [], []
    for config in configs:
        mine = grouped[config.id]
        rows.append(
            {
                "id": config.id,
                "label": config.label,
                "agent_id": config.agent_id,
                "provider": config.resolved_config.get("provider"),
                "endpoint": bool(config.resolved_config.get("endpoint")),
                "model": config.resolved_config.get("model"),
                "architecture": config.resolved_config.get("architecture"),
                "overrides": config.overrides,
                "changes": config_changes(configs[0].resolved_config, config.resolved_config),
                "metrics": summarise(mine, benchmark.seed),
                "scores": scores[config.id],
            }
        )
        per_case: dict[str, list[bool]] = defaultdict(list)
        for run in mine:
            if run.outcome in {"pass", "fail"}:
                per_case[run.case_key].append(run.outcome == "pass")
        case_rates.append({k: sum(v) / len(v) for k, v in per_case.items()})

    comparisons = []
    for i in range(1, len(configs)):
        diff = stats.paired_difference(case_rates[0], case_rates[i], seed=benchmark.seed)
        if diff:
            shared = sorted(case_rates[0].keys() & case_rates[i].keys())
            p = sign_flip_p([case_rates[i][k] - case_rates[0][k] for k in shared], seed=benchmark.seed)
            comparisons.append({"baseline": configs[0].label, "candidate": configs[i].label, **diff, "p": p})
    settle(comparisons)
    for c in comparisons:
        c["conclusion"] = describe(c)

    by_category: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    labels = {c.id: c.label for c in configs}
    for run in runs:
        if run.outcome in {"pass", "fail"}:
            by_category[run.category][labels[run.benchmark_config_id or ""]].append(run.outcome == "pass")
    return {
        "configurations": rows,
        "comparisons": comparisons,
        "categories": [
            {"category": cat, "rates": {k: sum(v) / len(v) for k, v in values.items()}}
            for cat, values in sorted(by_category.items())
        ],
        "cases": [
            {"case": key, "rates": {configs[i].label: rates.get(key) for i, rates in enumerate(case_rates)}}
            for key in sorted(set().union(*case_rates) if case_rates else set())
        ],
        "notes": [
            "Success is decided by objective evaluators and execution errors. Judge scores are shown separately.",
            "Intervals resample whole tasks, because repeated trials of one task are not independent.",
            "A benchmark measures the whole agent. A failure can come from the model, the prompt, a tool or the "
            "infrastructure, so it is not a verdict on the model. When several settings differ, the effect of each "
            "one cannot be separated.",
            "A difference counts only if its 95% interval excludes zero and a sign-flip test agrees after Holm's "
            "correction for the number of comparisons.",
        ],
    }
