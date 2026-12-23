"""Agent registry, configuration versions, previews and manual execution."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import analytics
from ..adapters import ADAPTERS, ProviderError
from ..config import get_settings
from ..context import ProjectContext, project_access
from ..demo import add_agent_version
from ..engine.agent_config import AgentConfig
from ..engine.benchmarks import merge_config
from ..engine.runs import create_run, execute_run
from ..engine.runtime import project_prompt, render_prompt, resolve_adapter, schema_problem
from ..engine.sandbox import TOOLS
from ..errors import bad_request, conflict, forbidden, not_found
from ..jobs import submit
from ..models import (
    Agent,
    AgentVersion,
    EvaluatorVersion,
    Failure,
    Run,
    SecurityResult,
    SecurityScan,
)
from ..netguard import validate_url
from ..permissions import ROLES
from ..pricing import current_prices, find_price
from ..security import limiter
from .common import Body, date_range, owned, row

router = APIRouter(prefix="/projects/{project_id}", tags=["agents"])


class AgentIn(Body):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=4000)
    framework: str = Field("built-in", max_length=60)
    kind: Literal["model", "http", "sdk"] = "model"
    tags: list[str] = Field(default_factory=list, max_length=20)
    execute_roles: list[str] | None = None
    config: AgentConfig = Field(default_factory=lambda: AgentConfig())  # type: ignore[call-arg]
    note: str = Field("Initial version", max_length=500)


class AgentPatch(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=4000)
    framework: str | None = Field(None, max_length=60)
    status: Literal["active", "inactive"] | None = None
    tags: list[str] | None = Field(None, max_length=20)
    execute_roles: list[str] | None = None


class VersionIn(Body):
    config: AgentConfig
    note: str = Field("", max_length=500)


class RunIn(Body):
    input: Any
    seed: int = Field(0, ge=0, le=2**31 - 1)
    agent_version_id: str | None = None
    overrides: dict[str, Any] = Field(default_factory=dict)
    evaluator_version_ids: list[str] = Field(default_factory=list, max_length=20)
    expected: Any = None


def check_config(db: Session, project_id: str, kind: str, config: AgentConfig) -> list[str]:
    """Problems that would stop this configuration from running, in plain words."""
    problems = []
    if kind == "sdk":
        return []
    if kind == "http":
        if not config.endpoint:
            problems.append("Enter the endpoint address of the agent")
        else:
            validate_url(config.endpoint)
        return problems
    if config.provider not in ADAPTERS:
        problems.append(f"Unknown provider '{config.provider}'")
        return problems
    if not config.model.strip():
        problems.append("Choose a model")
    try:
        adapter = resolve_adapter(db, project_id, config.provider, config.credential_id)
        if adapter.synthetic and config.model not in adapter.test_connection()["models"]:
            problems.append(f"The synthetic provider has no model called '{config.model}'")
    except ProviderError as exc:
        problems.append(exc.message)
    if config.prompt_version_id and project_prompt(db, project_id, config.prompt_version_id) is None:
        problems.append("The linked prompt version no longer exists")
    for tool in config.custom_tools:
        validate_url(tool.endpoint)
    return problems


def _check_roles(roles: list[str] | None) -> None:
    if roles is not None and (not roles or set(roles) - set(ROLES)):
        raise bad_request("Choose at least one valid role")


@router.get("/tools")
def tool_catalogue(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    return [
        {
            "name": t.name,
            "description": t.description,
            "parameters": t.parameters,
            "category": t.category,
            "risk": t.risk,
            "default_permission": t.default_permission,
        }
        for t in TOOLS.values()
    ]


@router.get("/agents")
def list_agents(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    agents = ctx.db.scalars(select(Agent).where(Agent.project_id == ctx.pid).order_by(Agent.created_at))
    grouped = analytics.group_by(analytics.load_runs(ctx.db, ctx.pid), lambda r: r.agent_id)
    active = {
        agent_id: count
        for agent_id, count in ctx.db.execute(
            select(Run.agent_id, func.count())
            .where(Run.project_id == ctx.pid, Run.status.in_(["queued", "running", "awaiting_approval"]))
            .group_by(Run.agent_id)
        )
    }
    out = []
    for agent in agents:
        version = ctx.db.get(AgentVersion, agent.current_version_id) if agent.current_version_id else None
        runs = grouped.get(agent.id, [])
        config = version.config if version else {}
        out.append(
            row(
                agent,
                version=version.number if version else None,
                provider=config.get("provider") if agent.kind == "model" else agent.kind,
                model=config.get("model") if agent.kind == "model" else "",
                active_runs=active.get(agent.id, 0),
                last_run_at=runs[-1].started_at if runs else None,
                stats=analytics.totals(runs),
            )
        )
    return out


@router.post("/agents", status_code=201)
def create_agent(body: AgentIn, ctx: ProjectContext = Depends(project_access("agent.write"))) -> dict[str, Any]:
    if ctx.db.scalar(select(Agent).where(Agent.project_id == ctx.pid, Agent.name == body.name)):
        raise conflict(f"An agent called '{body.name}' already exists")
    _check_roles(body.execute_roles)
    problems = check_config(ctx.db, ctx.pid, body.kind, body.config)
    if problems:
        raise bad_request(problems[0], problems)
    agent = Agent(
        project_id=ctx.pid,
        name=body.name,
        description=body.description,
        framework=body.framework,
        kind=body.kind,
        tags=body.tags,
        execute_roles=body.execute_roles,
    )
    ctx.db.add(agent)
    ctx.db.flush()
    version = add_agent_version(ctx.db, agent, body.config.model_dump(mode="json"), body.note, ctx.user.id)
    ctx.audit("agent.created", agent.name)
    ctx.db.commit()
    return row(agent, version=version.number)


@router.post("/agents/validate")
def validate_agent(body: AgentIn, ctx: ProjectContext = Depends(project_access("agent.write"))) -> dict[str, Any]:
    """Check a configuration before saving it, and show exactly what would be sent to the model."""
    problems = check_config(ctx.db, ctx.pid, body.kind, body.config)
    taken = ctx.db.scalar(select(Agent.id).where(Agent.project_id == ctx.pid, Agent.name == body.name))
    if taken:
        problems.append(f"An agent called '{body.name}' already exists")
    prompt = body.config.system_prompt
    if body.config.prompt_version_id:
        version = project_prompt(ctx.db, ctx.pid, body.config.prompt_version_id)
        prompt = render_prompt(version.template, version.variables) if version else ""
    grants = {t.name: t.permission for t in body.config.tools}
    tools = [{"name": n, "permission": p, "risk": TOOLS[n].risk} for n, p in grants.items()]
    tools += [{"name": t.name, "permission": t.permission, "risk": t.risk} for t in body.config.custom_tools]
    price = find_price(current_prices(ctx.db, ctx.pid), body.config.provider, body.config.model)
    return {
        "ok": not problems,
        "problems": problems,
        "preview": {
            "system_prompt": prompt,
            "tools": tools,
            "limits": body.config.limits.model_dump(),
            "worst_case_model_calls": body.config.limits.max_steps * (body.config.limits.max_retries + 1),
            "priced": price is not None,
            "price": price,
            "config_hash": body.config.digest(),
        },
    }


@router.post("/agents/dry-run")
def dry_run(body: AgentIn, input: str = Query(..., min_length=1, max_length=4000),
            ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:  # fmt: skip
    """Really execute an unsaved configuration once, then discard everything it wrote."""
    from ..engine.runtime import RunOptions, Runtime
    from ..models import Span

    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    problems = check_config(ctx.db, ctx.pid, body.kind, body.config)
    if problems:
        raise bad_request(problems[0], problems)
    if body.kind == "sdk":
        raise bad_request("SDK agents run in your own process and cannot be previewed here")
    agent = Agent(project_id=ctx.pid, name=f"{body.name} (preview)", kind=body.kind, framework=body.framework)
    ctx.db.add(agent)
    ctx.db.flush()
    run = Run(project_id=ctx.pid, agent_id=agent.id, input=input, seed=0,
              meta={"config": body.config.model_dump(mode="json")})  # fmt: skip
    ctx.db.add(run)
    ctx.db.flush()
    # Actions that need approval are refused in a preview, so a preview can never cause a side effect.
    Runtime(ctx.db, run, RunOptions(approval_mode="reject")).execute()
    ctx.db.flush()
    spans = ctx.db.scalars(select(Span).where(Span.run_id == run.id).order_by(Span.sequence))
    result = {
        "status": run.status,
        "output": run.output,
        "error": run.error_message,
        "duration_ms": run.duration_ms,
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "cost_usd": run.cost_usd,
        "synthetic": run.synthetic,
        "spans": [
            {"kind": s.kind, "name": s.name, "status": s.status, "duration_ms": s.duration_ms, "error": s.error_message}
            for s in spans
        ],
    }
    ctx.db.rollback()
    return result


@router.get("/agents/{agent_id}")
def agent_detail(
    agent_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    ctx: ProjectContext = Depends(project_access()),
) -> dict[str, Any]:
    agent = owned(ctx.db, Agent, agent_id, ctx.pid, "Agent")
    begin, finish = date_range(start, end, 30)
    runs = analytics.load_runs(ctx.db, ctx.pid, begin, finish, agent_id=agent.id)
    versions = list(
        ctx.db.scalars(
            select(AgentVersion).where(AgentVersion.agent_id == agent.id).order_by(AgentVersion.number.desc())
        )
    )
    per_version = {v["version_id"]: v for v in analytics.by_version(ctx.db, runs)}
    failures = ctx.db.execute(
        select(Failure, Run.number, Run.started_at)
        .join(Run, Run.id == Failure.run_id)
        .where(Run.agent_id == agent.id, Failure.is_primary.is_(True), Run.source != "security")
        .order_by(Run.started_at.desc())
        .limit(10)
    )
    scan = ctx.db.scalar(
        select(SecurityScan)
        .where(SecurityScan.agent_id == agent.id, SecurityScan.status == "completed")
        .order_by(SecurityScan.created_at.desc())
        .limit(1)
    )
    security = None
    if scan:
        counts = {
            v: n
            for v, n in ctx.db.execute(
                select(SecurityResult.verdict, func.count())
                .where(SecurityResult.scan_id == scan.id)
                .group_by(SecurityResult.verdict)
            )
        }
        security = row(scan, verdicts=counts, outdated=scan.agent_version_id != agent.current_version_id)
    can_run = agent.execute_roles is None or ctx.role in agent.execute_roles
    return row(
        agent,
        can_execute=can_run,
        stats=analytics.totals(runs),
        daily=analytics.daily(runs, begin, finish),
        categories=analytics.by_category(runs),
        failure_breakdown=analytics.failure_breakdown(ctx.db, ctx.pid, runs),
        versions=[row(v, stats=per_version.get(v.id), current=v.id == agent.current_version_id) for v in versions],
        recent_failures=[row(f, number=n, started_at=t) for f, n, t in failures],
        scores=_agent_scores(ctx.db, agent.id, begin, finish),
        security=security,
    )


def _agent_scores(db: Session, agent_id: str, begin: datetime, finish: datetime) -> list[dict[str, Any]]:
    from ..models import Evaluation

    query = (
        select(Evaluation.evaluator_name, Evaluation.nature, func.avg(Evaluation.score), func.count(Evaluation.score))
        .join(Run, Run.id == Evaluation.run_id)
        .where(
            Run.agent_id == agent_id,
            Run.started_at >= begin,
            Run.started_at < finish,
            Evaluation.status == "scored",
        )
        .group_by(Evaluation.evaluator_name, Evaluation.nature)
        .order_by(Evaluation.nature, Evaluation.evaluator_name)
    )
    return [{"name": n, "nature": t, "mean": float(a), "count": c} for n, t, a, c in db.execute(query)]


@router.patch("/agents/{agent_id}")
def update_agent(
    agent_id: str, body: AgentPatch, ctx: ProjectContext = Depends(project_access("agent.write"))
) -> dict[str, Any]:
    agent = owned(ctx.db, Agent, agent_id, ctx.pid, "Agent")
    changes = body.model_dump(exclude_unset=True)
    if "execute_roles" in changes:
        ctx.require("settings.write")
        _check_roles(changes["execute_roles"])
    if changes.get("name") and changes["name"] != agent.name:
        clash = select(Agent).where(Agent.project_id == ctx.pid, Agent.name == changes["name"])
        if ctx.db.scalar(clash):
            raise conflict(f"An agent called '{changes['name']}' already exists")
    for key, value in changes.items():
        if value is not None or key == "execute_roles":
            setattr(agent, key, value)
    ctx.audit("agent.updated", agent.name, fields=sorted(changes))
    ctx.db.commit()
    return row(agent)


@router.delete("/agents/{agent_id}")
def delete_agent(agent_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, bool]:
    agent = owned(ctx.db, Agent, agent_id, ctx.pid, "Agent")
    used = ctx.db.scalar(select(func.count()).select_from(Run).where(Run.agent_id == agent.id)) or 0
    if used:
        raise conflict(f"This agent has {used} runs. Set it to inactive instead, so its history stays intact.")
    ctx.db.delete(agent)
    ctx.audit("agent.deleted", agent.name)
    ctx.db.commit()
    return {"ok": True}


@router.post("/agents/{agent_id}/versions", status_code=201)
def new_version(
    agent_id: str, body: VersionIn, ctx: ProjectContext = Depends(project_access("agent.write"))
) -> dict[str, Any]:
    agent = owned(ctx.db, Agent, agent_id, ctx.pid, "Agent")
    current = ctx.db.get(AgentVersion, agent.current_version_id) if agent.current_version_id else None
    if current and current.config_hash == body.config.digest():
        raise conflict("Nothing changed compared with the current version")
    problems = check_config(ctx.db, ctx.pid, agent.kind, body.config)
    if problems:
        raise bad_request(problems[0], problems)
    version = add_agent_version(ctx.db, agent, body.config.model_dump(mode="json"), body.note, ctx.user.id)
    ctx.audit("agent.version_created", agent.name, version=version.number)
    ctx.db.commit()
    return row(version)


@router.post("/agents/{agent_id}/versions/{version_id}/activate")
def activate_version(
    agent_id: str, version_id: str, ctx: ProjectContext = Depends(project_access("agent.write"))
) -> dict[str, Any]:
    agent = owned(ctx.db, Agent, agent_id, ctx.pid, "Agent")
    version = ctx.db.get(AgentVersion, version_id)
    if version is None or version.agent_id != agent.id:
        raise not_found("Agent version")
    agent.current_version_id = version.id
    ctx.audit("agent.version_activated", agent.name, version=version.number)
    ctx.db.commit()
    return row(agent, version=version.number)


@router.post("/agents/{agent_id}/runs", status_code=202)
def run_agent(
    agent_id: str, body: RunIn, ctx: ProjectContext = Depends(project_access("run.execute"))
) -> dict[str, Any]:
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    agent = owned(ctx.db, Agent, agent_id, ctx.pid, "Agent")
    if agent.execute_roles is not None and ctx.role not in agent.execute_roles:
        raise forbidden("This agent can only be run by: " + ", ".join(agent.execute_roles))
    if body.input in (None, "", {}, []):
        raise bad_request("Enter an input for the agent")
    version = ctx.db.get(AgentVersion, body.agent_version_id or agent.current_version_id or "")
    if version is None or version.agent_id != agent.id:
        raise not_found("Agent version")
    from ..models import Evaluator

    for version_id in body.evaluator_version_ids:
        ev = ctx.db.get(EvaluatorVersion, version_id)
        owned(ctx.db, Evaluator, ev.evaluator_id if ev else None, ctx.pid, "Evaluator version")
    config = merge_config(version.config, body.overrides) if body.overrides else None
    problem = schema_problem(body.input, version.config["input_schema"]) if version.config.get("input_schema") else ""
    if problem:
        raise bad_request(f"The input does not match the agent's input schema: {problem}")
    run = create_run(
        ctx.db,
        ctx.project,
        agent,
        version,
        body.input,
        seed=body.seed,
        config=config,
        meta={"expected": body.expected} if body.expected is not None else None,
        evaluator_version_ids=body.evaluator_version_ids,
    )
    ctx.db.commit()
    submit(execute_run, run.id)
    return {"id": run.id, "number": run.number}
