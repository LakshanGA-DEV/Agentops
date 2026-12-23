"""Prompt registry with immutable versions, testing, comparison and rollback."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from .. import analytics
from ..adapters import ModelRequest, ProviderError
from ..adapters.base import as_app_error
from ..config import get_settings
from ..context import ProjectContext, project_access
from ..engine.runtime import render_prompt, resolve_adapter
from ..errors import conflict, not_found
from ..models import Agent, AgentVersion, Prompt, PromptVersion, Run
from ..pricing import current_prices, estimate_cost, find_price
from ..security import limiter
from .common import Body, owned, row

router = APIRouter(prefix="/projects/{project_id}/prompts", tags=["prompts"])
PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}")


class VersionIn(Body):
    template: str = Field(min_length=1, max_length=50_000)
    variables: dict[str, str] = Field(default_factory=dict)
    model_hint: str = Field("", max_length=120)
    note: str = Field("", max_length=500)


class PromptIn(VersionIn):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=2000)


def _add_version(ctx: ProjectContext, prompt: Prompt, body: VersionIn) -> PromptVersion:
    template = PLACEHOLDER.sub(r"{{\1}}", body.template)
    names = list(dict.fromkeys(PLACEHOLDER.findall(template)))
    last = ctx.db.scalar(
        select(PromptVersion).where(PromptVersion.prompt_id == prompt.id).order_by(PromptVersion.number.desc()).limit(1)
    )
    version = PromptVersion(
        prompt_id=prompt.id,
        number=(last.number if last else 0) + 1,
        template=template,
        variables={n: body.variables.get(n, "") for n in names},
        model_hint=body.model_hint,
        note=body.note,
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.db.flush()
    prompt.current_version_id = version.id
    return version


@router.get("")
def list_prompts(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    out = []
    for prompt in ctx.db.scalars(select(Prompt).where(Prompt.project_id == ctx.pid).order_by(Prompt.name)):
        version = ctx.db.get(PromptVersion, prompt.current_version_id) if prompt.current_version_id else None
        out.append(row(prompt, version=version.number if version else None, updated_at=version and version.created_at))
    return out


@router.post("", status_code=201)
def create_prompt(body: PromptIn, ctx: ProjectContext = Depends(project_access("agent.write"))) -> dict[str, Any]:
    if ctx.db.scalar(select(Prompt).where(Prompt.project_id == ctx.pid, Prompt.name == body.name)):
        raise conflict(f"A prompt called '{body.name}' already exists")
    prompt = Prompt(project_id=ctx.pid, name=body.name, description=body.description)
    ctx.db.add(prompt)
    ctx.db.flush()
    _add_version(ctx, prompt, body)
    ctx.audit("prompt.created", prompt.name)
    ctx.db.commit()
    return row(prompt)


@router.get("/{prompt_id}")
def prompt_detail(prompt_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    prompt = owned(ctx.db, Prompt, prompt_id, ctx.pid, "Prompt")
    versions = list(
        ctx.db.scalars(
            select(PromptVersion).where(PromptVersion.prompt_id == prompt.id).order_by(PromptVersion.number.desc())
        )
    )
    ids = [v.id for v in versions]
    grouped = analytics.group_by(
        ctx.db.execute(
            select(*analytics.COLUMNS, Run.prompt_version_id).where(
                Run.prompt_version_id.in_(ids), Run.source != "security"
            )
        ).all(),
        lambda r: r.prompt_version_id,
    )
    used_by = []
    query = (
        select(Agent, AgentVersion)
        .join(AgentVersion, AgentVersion.id == Agent.current_version_id)
        .where(Agent.project_id == ctx.pid)
    )
    for agent, version in ctx.db.execute(query):
        linked = version.config.get("prompt_version_id")
        if linked in ids:
            number = next(v.number for v in versions if v.id == linked)
            used_by.append({"agent_id": agent.id, "name": agent.name, "prompt_version": number})
    return row(
        prompt,
        used_by=used_by,
        versions=[
            row(
                v,
                current=v.id == prompt.current_version_id,
                stats=analytics.totals(grouped[v.id]) if v.id in grouped else None,
            )
            for v in versions
        ],
    )


@router.post("/{prompt_id}/versions", status_code=201)
def new_version(
    prompt_id: str, body: VersionIn, ctx: ProjectContext = Depends(project_access("agent.write"))
) -> dict[str, Any]:
    prompt = owned(ctx.db, Prompt, prompt_id, ctx.pid, "Prompt")
    current = ctx.db.get(PromptVersion, prompt.current_version_id) if prompt.current_version_id else None
    if current and current.template == body.template and current.variables == body.variables:
        raise conflict("Nothing changed compared with the current version")
    version = _add_version(ctx, prompt, body)
    ctx.audit("prompt.version_created", prompt.name, version=version.number)
    ctx.db.commit()
    return row(version)


@router.post("/{prompt_id}/versions/{version_id}/rollback", status_code=201)
def rollback(
    prompt_id: str, version_id: str, ctx: ProjectContext = Depends(project_access("agent.write"))
) -> dict[str, Any]:
    """Copy an old version to the front. History is never rewritten."""
    prompt = owned(ctx.db, Prompt, prompt_id, ctx.pid, "Prompt")
    old = ctx.db.get(PromptVersion, version_id)
    if old is None or old.prompt_id != prompt.id:
        raise not_found("Prompt version")
    if old.id == prompt.current_version_id:
        raise conflict("This is already the current version")
    version = _add_version(
        ctx,
        prompt,
        VersionIn(
            template=old.template,
            variables=old.variables,
            model_hint=old.model_hint,
            note=f"Rollback to version {old.number}",
        ),
    )
    ctx.audit("prompt.rolled_back", prompt.name, to_version=old.number, new_version=version.number)
    ctx.db.commit()
    return row(version)


class PromptTest(Body):
    template: str = Field(min_length=1, max_length=50_000)
    variables: dict[str, str] = Field(default_factory=dict)
    input: str = Field(min_length=1, max_length=20_000)
    provider: str = "synthetic"
    model: str = "sim-comet"
    credential_id: str | None = None


@router.post("/test")
def test_prompt(body: PromptTest, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    """Send one message with this prompt. No tools are offered and nothing is stored."""
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    system = render_prompt(PLACEHOLDER.sub(r"{{\1}}", body.template), body.variables)
    try:
        adapter = resolve_adapter(ctx.db, ctx.pid, body.provider, body.credential_id)
        response = adapter.complete(
            ModelRequest(
                model=body.model,
                system=system,
                messages=[{"role": "user", "content": body.input}],
                context={"phase": "text"},
            )
        )
    except ProviderError as exc:
        raise as_app_error(exc) from exc
    price = find_price(current_prices(ctx.db, ctx.pid), body.provider, body.model, response.model)
    return {
        "rendered": system,
        "output": response.text,
        "model": response.model,
        "synthetic": adapter.synthetic,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "usage_source": response.usage_source,
        "cost_usd": estimate_cost(price, response.input_tokens, response.output_tokens),
    }
