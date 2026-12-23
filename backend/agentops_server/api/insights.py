"""Overview, reliability, model comparison and cost analytics."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from .. import analytics
from ..context import ProjectContext, project_access
from ..models import Agent, Approval, Benchmark, Experiment, PriceVersion, Run
from ..pricing import current_prices
from .common import date_range, row
from .projects import full_settings

router = APIRouter(prefix="/projects/{project_id}/analytics", tags=["analytics"])
DEFINITION = (
    "Success means every objective evaluator passed and the run ended without an error. Runs without an "
    "objective evaluator count as unscored, not as successes. Days are in UTC."
)


@router.get("/overview")
def overview(
    start: datetime | None = None, end: datetime | None = None, ctx: ProjectContext = Depends(project_access())
) -> dict[str, Any]:
    begin, finish = date_range(start, end)
    runs = analytics.load_runs(ctx.db, ctx.pid, begin, finish)
    before = analytics.load_runs(ctx.db, ctx.pid, begin - (finish - begin), begin)
    recent = ctx.db.execute(
        select(Run, Agent.name)
        .join(Agent, Agent.id == Run.agent_id)
        .where(Run.project_id == ctx.pid, Run.source != "security")
        .order_by(Run.started_at.desc(), Run.number.desc())
        .limit(7)
    )
    failures = ctx.db.execute(
        select(Run, Agent.name)
        .join(Agent, Agent.id == Run.agent_id)
        .where(
            Run.project_id == ctx.pid,
            Run.source != "security",
            Run.outcome == "fail",
            Run.started_at >= begin,
            Run.started_at < finish,
        )
        .order_by(Run.started_at.desc())
        .limit(6)
    )
    skip = ("input", "output", "meta")
    experiments = ctx.db.scalars(
        select(Experiment).where(Experiment.project_id == ctx.pid).order_by(Experiment.created_at.desc()).limit(4)
    )
    busy = ctx.db.scalars(
        select(Benchmark).where(Benchmark.project_id == ctx.pid, Benchmark.status.in_(["queued", "running"]))
    )
    return {
        "range": {"start": begin, "end": finish},
        "totals": analytics.totals(runs),
        "previous": analytics.totals(before),
        "daily": analytics.daily(runs, begin, finish),
        "agents": analytics.by_agent(ctx.db, ctx.pid, runs),
        "models": analytics.by_model(runs),
        "failures": analytics.failure_breakdown(ctx.db, ctx.pid, runs),
        "recent_runs": [row(r, *skip, agent_name=n) for r, n in recent],
        "recent_failures": [row(r, *skip, agent_name=n, preview=str(r.input)[:120]) for r, n in failures],
        "experiments": [row(e) for e in experiments],
        "active_benchmarks": [row(b, "snapshot") for b in busy],
        "pending_approvals": ctx.db.scalar(
            select(func.count())
            .select_from(Approval)
            .where(Approval.project_id == ctx.pid, Approval.status == "pending")
        ),
        "definition": DEFINITION,
    }


@router.get("/reliability")
def reliability(
    start: datetime | None = None,
    end: datetime | None = None,
    agent_id: str = "",
    ctx: ProjectContext = Depends(project_access()),
) -> dict[str, Any]:
    begin, finish = date_range(start, end, 30)
    runs = analytics.load_runs(ctx.db, ctx.pid, begin, finish, agent_id or None)
    return {
        "totals": analytics.totals(runs),
        "agents": analytics.by_agent(ctx.db, ctx.pid, runs),
        "categories": analytics.by_category(runs),
        "tools": analytics.tool_health(ctx.db, ctx.pid, begin, finish),
        "stages": analytics.stage_latency(ctx.db, ctx.pid, begin, finish),
        "versions": analytics.by_version(ctx.db, runs),
        "failures": analytics.failure_breakdown(ctx.db, ctx.pid, runs),
        "findings": analytics.failures_by_basis(ctx.db, ctx.pid, begin, finish),
        "daily": analytics.daily(runs, begin, finish),
        "note": "These are associations in stored data. They do not show that one thing caused another.",
    }


@router.get("/models")
def models(
    start: datetime | None = None, end: datetime | None = None, ctx: ProjectContext = Depends(project_access())
) -> dict[str, Any]:
    begin, finish = date_range(start, end, 30)
    runs = analytics.load_runs(ctx.db, ctx.pid, begin, finish)
    grouped = analytics.group_by((r for r in runs if r.model), lambda r: r.model)
    categories = {
        model: {c["category"]: c["success_rate"] for c in analytics.by_category(group)}
        for model, group in grouped.items()
    }
    return {
        "models": analytics.by_model(runs),
        "categories": categories,
        "daily": {m: analytics.daily(g, begin, finish) for m, g in grouped.items()},
        "note": "Models may have run different tasks here. For a fair comparison, run a benchmark: it gives every "
        "model the same tasks and seeds.",
    }


@router.get("/cost")
def cost(
    start: datetime | None = None,
    end: datetime | None = None,
    agent_id: str = "",
    model: str = "",
    ctx: ProjectContext = Depends(project_access()),
) -> dict[str, Any]:
    begin, finish = date_range(start, end, 30)
    runs = analytics.load_runs(ctx.db, ctx.pid, begin, finish, agent_id or None, model or None)
    before = analytics.load_runs(ctx.db, ctx.pid, begin - (finish - begin), begin, agent_id or None, model or None)
    totals = analytics.totals(runs)
    prices = current_prices(ctx.db, ctx.pid)
    known = {(e["provider"], e["model"]) for e in prices.entries} if prices else set()
    used = {(r.provider, r.model) for r in runs if r.model}
    calls = totals["model_calls"] + totals["tool_calls"]
    alert = full_settings(ctx.project)["execution"]["monthly_cost_alert_usd"]
    return {
        "totals": totals,
        "previous": analytics.totals(before),
        "daily": analytics.daily(runs, begin, finish),
        "agents": analytics.by_agent(ctx.db, ctx.pid, runs),
        "models": analytics.by_model(runs),
        "retry_overhead": totals["retries"] / calls if calls else None,
        "price_version": row(prices) if prices else None,
        "unpriced_models": [{"provider": p, "model": m} for p, m in sorted(used - known)],
        "monthly_alert_usd": alert,
        "failed_run_cost_usd": sum(r.cost_usd or 0 for r in runs if r.outcome == "fail") or None,
    }


@router.get("/filters")
def filters(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    """Values that exist in this project, for filter menus."""

    def distinct(column: Any) -> list[str]:
        values = ctx.db.scalars(select(column).where(Run.project_id == ctx.pid).distinct())
        return sorted(v for v in values if v)

    agents = ctx.db.execute(select(Agent.id, Agent.name).where(Agent.project_id == ctx.pid).order_by(Agent.name))
    return {
        "agents": [{"id": i, "name": n} for i, n in agents],
        "models": distinct(Run.model),
        "sources": distinct(Run.source),
        "failures": distinct(Run.primary_failure),
        "statuses": distinct(Run.status),
        "price_versions": ctx.db.scalar(
            select(func.count()).select_from(PriceVersion).where(PriceVersion.project_id == ctx.pid)
        ),
    }
