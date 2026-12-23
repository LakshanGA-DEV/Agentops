"""Aggregations for dashboards. Every figure is computed from stored runs and spans at request time.

Security-test runs are left out: they are deliberately hostile and would distort reliability figures.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import stats
from .models import Agent, AgentVersion, Failure, Run, Span
from .reliability import TAXONOMY

COLUMNS = (
    Run.id,
    Run.number,
    Run.agent_id,
    Run.agent_version_id,
    Run.provider,
    Run.model,
    Run.status,
    Run.outcome,
    Run.started_at,
    Run.duration_ms,
    Run.input_tokens,
    Run.output_tokens,
    Run.usage_complete,
    Run.cost_usd,
    Run.model_calls,
    Run.tool_calls,
    Run.tool_errors,
    Run.retries,
    Run.category,
    Run.synthetic,
    Run.primary_failure,
    Run.source,
)


def load_runs(
    db: Session,
    project_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    agent_id: str | None = None,
    model: str | None = None,
) -> Sequence[Any]:
    query = select(*COLUMNS).where(Run.project_id == project_id, Run.source != "security")
    if start:
        query = query.where(Run.started_at >= start)
    if end:
        query = query.where(Run.started_at < end)
    if agent_id:
        query = query.where(Run.agent_id == agent_id)
    if model:
        query = query.where(Run.model == model)
    rows: Sequence[Any] = db.execute(query.order_by(Run.started_at)).all()
    return rows


def totals(runs: Iterable[Any]) -> dict[str, Any]:
    runs = list(runs)
    ended = [r for r in runs if r.status in {"completed", "failed"}]
    passed = sum(r.outcome == "pass" for r in ended)
    failed = sum(r.outcome == "fail" for r in ended)
    latencies = [r.duration_ms for r in ended if r.duration_ms is not None]
    priced = [r.cost_usd for r in ended if r.cost_usd is not None]
    with_usage = [r for r in ended if r.input_tokens is not None]
    model_runs = [r for r in ended if r.model_calls]
    scored = passed + failed
    return {
        "runs": len(runs),
        "ended": len(ended),
        "successful": passed,
        "failed": failed,
        "unscored": len(ended) - scored,
        "success_rate": passed / scored if scored else None,
        "success_interval": stats.wilson(passed, scored),
        "latency_mean_ms": stats.mean(latencies),
        "latency_p50_ms": stats.percentile(latencies, 0.5),
        "latency_p95_ms": stats.percentile(latencies, 0.95),
        "input_tokens": sum(r.input_tokens or 0 for r in with_usage) if with_usage else None,
        "output_tokens": sum(r.output_tokens or 0 for r in with_usage) if with_usage else None,
        "cost_usd": sum(priced) if priced else None,
        "cost_per_success_usd": sum(priced) / passed if priced and passed else None,
        "retries": sum(r.retries for r in ended),
        "model_calls": sum(r.model_calls for r in ended),
        "tool_calls": sum(r.tool_calls for r in ended),
        "tool_errors": sum(r.tool_errors for r in ended),
        # How far the estimates can be trusted: the share of runs that have the data behind them.
        "usage_coverage": sum(r.usage_complete for r in model_runs) / len(model_runs) if model_runs else None,
        "cost_coverage": len(priced) / len(ended) if ended else None,
        "synthetic_share": sum(r.synthetic for r in runs) / len(runs) if runs else None,
    }


def group_by(runs: Iterable[Any], key: Callable[[Any], Any]) -> dict[Any, list[Any]]:
    grouped: dict[Any, list[Any]] = defaultdict(list)
    for run in runs:
        grouped[key(run)].append(run)
    return grouped


def daily(runs: Iterable[Any], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """One row per UTC day, including days without runs."""
    grouped = group_by(runs, lambda r: r.started_at.date())
    out = []
    day: date = start.date()
    last = (end - timedelta(microseconds=1)).date()
    while day <= last:
        t = totals(grouped.get(day, []))
        out.append(
            {
                "date": day.isoformat(),
                "runs": t["runs"],
                "successful": t["successful"],
                "failed": t["failed"],
                "success_rate": t["success_rate"],
                "tokens": (t["input_tokens"] or 0) + (t["output_tokens"] or 0),
                "cost_usd": t["cost_usd"],
                "latency_p50_ms": t["latency_p50_ms"],
                "latency_p95_ms": t["latency_p95_ms"],
                "retries": t["retries"],
            }
        )
        day += timedelta(days=1)
    return out


def failure_breakdown(db: Session, project_id: str, runs: Sequence[Any]) -> list[dict[str, Any]]:
    counts = Counter(r.primary_failure or "unclassified" for r in runs if r.outcome == "fail")
    total = sum(counts.values())
    return [
        {"category": c, "name": TAXONOMY.get(c, {}).get("name", c), "count": n, "share": n / total}
        for c, n in counts.most_common()
    ]


def by_agent(db: Session, project_id: str, runs: Sequence[Any]) -> list[dict[str, Any]]:
    names = {a.id: a for a in db.scalars(select(Agent).where(Agent.project_id == project_id))}
    rows = [
        {"agent_id": k, "name": names[k].name, "framework": names[k].framework, **totals(v)}
        for k, v in group_by(runs, lambda r: r.agent_id).items()
        if k in names
    ]
    return sorted(rows, key=lambda r: (r["success_rate"] is None, -(r["success_rate"] or 0), -r["runs"]))


def by_model(runs: Sequence[Any]) -> list[dict[str, Any]]:
    rows = [
        {"provider": k[0], "model": k[1], "synthetic": all(r.synthetic for r in v), **totals(v)}
        for k, v in group_by((r for r in runs if r.model), lambda r: (r.provider, r.model)).items()
    ]
    return sorted(rows, key=lambda r: (r["success_rate"] is None, -(r["success_rate"] or 0)))


def by_category(runs: Sequence[Any]) -> list[dict[str, Any]]:
    rows = [
        {"category": k, **totals(v)} for k, v in group_by((r for r in runs if r.category), lambda r: r.category).items()
    ]
    return sorted(rows, key=lambda r: r["success_rate"] if r["success_rate"] is not None else 2)


def by_version(db: Session, runs: Sequence[Any]) -> list[dict[str, Any]]:
    grouped = group_by((r for r in runs if r.agent_version_id), lambda r: r.agent_version_id)
    if not grouped:
        return []
    versions = db.execute(
        select(AgentVersion, Agent.name)
        .join(Agent, Agent.id == AgentVersion.agent_id)
        .where(AgentVersion.id.in_(list(grouped)))
        .order_by(Agent.name, AgentVersion.number)
    )
    return [
        {"agent": name, "version": v.number, "note": v.note, "version_id": v.id, **totals(grouped[v.id])}
        for v, name in versions
    ]


def tool_health(db: Session, project_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    query = (
        select(Span.name, Span.status, func.count(), func.avg(Span.duration_ms))
        .join(Run, Run.id == Span.run_id)
        .where(
            Span.project_id == project_id,
            Span.kind == "tool",
            Span.started_at >= start,
            Span.started_at < end,
            Run.source != "security",
        )
        .group_by(Span.name, Span.status)
    )
    for name, status, count, average in db.execute(query):
        row = rows.setdefault(name, {"tool": name, "calls": 0, "errors": 0, "_time": 0.0})
        row["calls"] += count
        row["_time"] += float(average or 0) * count
        if status == "error":
            row["errors"] += count
    out = [
        {
            "tool": r["tool"],
            "calls": r["calls"],
            "errors": r["errors"],
            "error_rate": r["errors"] / r["calls"],
            "latency_mean_ms": r["_time"] / r["calls"],
        }
        for r in rows.values()
    ]
    return sorted(out, key=lambda r: -r["errors"])


def stage_latency(db: Session, project_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Where time goes, by kind of span. Root spans contain the others, so they are left out."""
    query = (
        select(Span.kind, func.count(), func.sum(Span.duration_ms), func.avg(Span.duration_ms))
        .join(Run, Run.id == Span.run_id)
        .where(
            Span.project_id == project_id,
            Span.parent_span_id.is_not(None),
            Span.started_at >= start,
            Span.started_at < end,
            Run.source != "security",
        )
        .group_by(Span.kind)
    )
    rows = [(k, n, float(total or 0), float(avg or 0)) for k, n, total, avg in db.execute(query)]
    everything = sum(r[2] for r in rows) or 1
    return sorted(
        (
            {"stage": k, "spans": n, "total_ms": total, "mean_ms": avg, "share": total / everything}
            for k, n, total, avg in rows
        ),
        key=lambda r: -float(r["total_ms"]),
    )


def failures_by_basis(db: Session, project_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    query = (
        select(Failure.category, Failure.basis, Failure.recovered, func.count())
        .join(Run, Run.id == Failure.run_id)
        .where(
            Failure.project_id == project_id,
            Run.started_at >= start,
            Run.started_at < end,
            Run.source != "security",
        )
        .group_by(Failure.category, Failure.basis, Failure.recovered)
    )
    return [
        {
            "category": c,
            "name": TAXONOMY.get(c, {}).get("name", c),
            "basis": basis,
            "recovered": recovered,
            "count": count,
        }
        for c, basis, recovered, count in db.execute(query)
    ]
