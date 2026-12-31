"""Projects: settings, retention, notifications, API keys and webhooks."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import EVENT_SCHEMA_VERSION, demo, jobs
from ..context import ProjectContext, audit, current_user, membership_for, project_access
from ..db import get_db, utcnow
from ..errors import bad_request, conflict
from ..models import ApiKey, Benchmark, ModelEvaluation, Notification, Project, Run, SecurityScan, User, Webhook
from ..netguard import validate_url
from ..permissions import role_can
from ..redaction import compile_custom, redact
from ..security import encrypt_secret, hash_token, new_token
from .common import Body, owned, row

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectIn(Body):
    workspace_id: str
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=2000)


class Redaction(Body):
    emails: bool = False
    phones: bool = False
    cards: bool = True
    custom_patterns: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("custom_patterns")
    @classmethod
    def _valid(cls, values: list[str]) -> list[str]:
        for value in values:
            compile_custom(value)
        return values


class Privacy(Body):
    capture_payloads: bool = True
    retention_days: int = Field(90, ge=1, le=3650)
    redaction: Redaction = Field(default_factory=Redaction)


class Regional(Body):
    timezone: str = Field("UTC", max_length=60)
    currency_note: str = Field("USD", max_length=10)


class Execution(Body):
    max_concurrency: int = Field(4, ge=1, le=16)
    max_benchmark_runs: int = Field(5000, ge=1, le=20_000)
    monthly_cost_alert_usd: float | None = Field(None, ge=0)
    require_verdict: bool = False  # evaluate only on dataset versions that a quality gate has checked
    # Limits for model evaluations. Work stops at a limit; it never continues past one.
    max_eval_cost_usd: float = Field(5.0, ge=0, le=100_000)
    max_eval_tokens: int = Field(2_000_000, ge=1, le=1_000_000_000)
    max_eval_requests: int = Field(2000, ge=1, le=100_000)
    max_concurrent_evaluations: int = Field(2, ge=1, le=8)
    eval_timeout_s: float = Field(60, ge=1, le=600)
    eval_max_retries: int = Field(2, ge=0, le=6)
    authorize_above_usd: float = Field(0.5, ge=0, le=100_000)


class ProjectSettings(Body):
    privacy: Privacy = Field(default_factory=lambda: Privacy())  # type: ignore[call-arg]
    regional: Regional = Field(default_factory=lambda: Regional())  # type: ignore[call-arg]
    execution: Execution = Field(default_factory=lambda: Execution())  # type: ignore[call-arg]
    notifications: dict[str, bool] = Field(default_factory=lambda: dict.fromkeys(jobs.NOTIFICATION_KINDS, True))

    @field_validator("notifications")
    @classmethod
    def _kinds(cls, value: dict[str, bool]) -> dict[str, bool]:
        unknown = set(value) - set(jobs.NOTIFICATION_KINDS)
        if unknown:
            raise ValueError(f"unknown notification: {', '.join(sorted(unknown))}")
        return {**dict.fromkeys(jobs.NOTIFICATION_KINDS, True), **value}


class ProjectPatch(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=2000)
    settings: ProjectSettings | None = None


def full_settings(project: Project) -> dict[str, Any]:
    return ProjectSettings.model_validate(project.settings or {}).model_dump(mode="json")


@router.post("", status_code=201)
def create(body: ProjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    member = membership_for(db, body.workspace_id, user)
    if not role_can(member.role, "settings.write"):
        raise bad_request("Only owners and administrators can create projects")
    project = Project(workspace_id=body.workspace_id, name=body.name, description=body.description)
    project.settings = ProjectSettings().model_dump(mode="json")
    db.add(project)
    db.flush()
    demo.install_prices(db, project)
    audit(db, body.workspace_id, user, "project.created", project.name, project.id)
    db.commit()
    return row(project)


class DemoIn(Body):
    workspace_id: str


@router.post("/demo", status_code=201)
def create_demo(body: DemoIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Create the demonstration project. Its runs are really executed, by the synthetic provider."""
    member = membership_for(db, body.workspace_id, user)
    if not role_can(member.role, "settings.write"):
        raise bad_request("Only owners and administrators can create projects")
    if db.scalar(select(Project).where(Project.workspace_id == body.workspace_id, Project.is_demo.is_(True))):
        raise conflict("This workspace already has a demo project")
    project = demo.create_demo_project(db, body.workspace_id, user.id)
    project.settings = ProjectSettings().model_dump(mode="json")
    audit(db, body.workspace_id, user, "project.created", project.name, project.id, demo=True)
    db.commit()
    demo.populating.add(project.id)
    jobs.submit(demo.populate_demo, project.id, user.id)
    return row(project)


@router.get("/{project_id}/demo")
def demo_state(ctx: ProjectContext = Depends(project_access())) -> dict[str, bool]:
    """Whether the demo project's runs and evaluations have finished, so that a newcomer does not see a half-filled one."""
    open_evaluations = ctx.db.scalar(
        select(ModelEvaluation.id)
        .where(ModelEvaluation.project_id == ctx.pid, ModelEvaluation.status.in_(["queued", "running"]))
        .limit(1)
    )
    return {"ready": ctx.pid not in demo.populating and open_evaluations is None}


@router.get("/{project_id}")
def read(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    return row(ctx.project, settings=full_settings(ctx.project), role=ctx.role)


@router.patch("/{project_id}")
def update(body: ProjectPatch, ctx: ProjectContext = Depends(project_access("settings.write"))) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True, mode="json")
    if body.settings:
        changes["settings"] = body.settings.model_dump(mode="json")
    for key, value in changes.items():
        setattr(ctx.project, key, value)
    ctx.audit("project.updated", ctx.project.name, fields=sorted(changes))
    ctx.db.commit()
    return row(ctx.project, settings=full_settings(ctx.project), role=ctx.role)


class ConfirmName(Body):
    confirm: str


@router.post("/{project_id}/delete")
def remove(body: ConfirmName, ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, bool]:
    if body.confirm != ctx.project.name:
        raise bad_request("Type the project name exactly to confirm")
    audit(ctx.db, ctx.project.workspace_id, ctx.user, "project.deleted", ctx.project.name)
    # Runs refer to test cases and benchmarks, so they go first; the database cascades the rest.
    for model in (Run, Benchmark, SecurityScan, ModelEvaluation):
        ctx.db.execute(delete(model).where(model.project_id == ctx.pid))
    ctx.db.execute(delete(Project).where(Project.id == ctx.pid))
    ctx.db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- privacy


class RedactionTest(Body):
    text: str = Field(max_length=20_000)
    redaction: Redaction


@router.post("/{project_id}/redaction/test")
def test_redaction(body: RedactionTest, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    return {"result": redact(body.text, body.redaction.model_dump())}


def purge_old_runs(db: Session, project: Project, *, dry_run: bool) -> int:
    """Delete runs past the retention period. Benchmark runs and pinned runs are kept with their results."""
    days = full_settings(project)["privacy"]["retention_days"]
    condition = (
        Run.project_id == project.id,
        Run.started_at < utcnow() - timedelta(days=days),
        Run.pinned.is_(False),
        Run.benchmark_id.is_(None),
        Run.status.in_(["completed", "failed", "cancelled"]),
    )
    count = db.scalar(select(func.count()).select_from(Run).where(*condition)) or 0
    if count and not dry_run:
        db.execute(delete(Run).where(*condition))
    return count


@router.get("/{project_id}/retention")
def retention_preview(ctx: ProjectContext = Depends(project_access("settings.write"))) -> dict[str, Any]:
    return {"would_delete": purge_old_runs(ctx.db, ctx.project, dry_run=True)}


@router.post("/{project_id}/retention/apply")
def retention_apply(ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, Any]:
    count = purge_old_runs(ctx.db, ctx.project, dry_run=False)
    ctx.audit("data.purged", ctx.project.name, runs=count)
    ctx.db.commit()
    return {"deleted": count}


# ---------------------------------------------------------------- notifications


@router.get("/{project_id}/notifications")
def notifications(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    rows = list(
        ctx.db.scalars(
            select(Notification)
            .where(Notification.project_id == ctx.pid)
            .order_by(Notification.created_at.desc())
            .limit(50)
        )
    )
    items = [row(n, "read_by", read=ctx.user.id in n.read_by) for n in rows]
    return {"unread": sum(not i["read"] for i in items), "items": items, "kinds": jobs.NOTIFICATION_KINDS}


@router.post("/{project_id}/notifications/read")
def mark_read(ctx: ProjectContext = Depends(project_access())) -> dict[str, bool]:
    query = (
        select(Notification)
        .where(Notification.project_id == ctx.pid)
        .order_by(Notification.created_at.desc())
        .limit(50)
    )
    for n in ctx.db.scalars(query):
        if ctx.user.id not in n.read_by:
            n.read_by = [*n.read_by, ctx.user.id]
    ctx.db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- API keys


class KeyIn(Body):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[Literal["ingest", "read", "approvals", "run", "datasets", "agents"]] = Field(["ingest"], min_length=1)


@router.get("/{project_id}/api-keys")
def list_keys(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    rows = ctx.db.scalars(select(ApiKey).where(ApiKey.project_id == ctx.pid).order_by(ApiKey.created_at.desc()))
    return {"items": [row(k) for k in rows], "event_schema_version": EVENT_SCHEMA_VERSION}


@router.post("/{project_id}/api-keys", status_code=201)
def create_key(body: KeyIn, ctx: ProjectContext = Depends(project_access("apikey.manage"))) -> dict[str, Any]:
    token = new_token("aok_")
    key = ApiKey(
        project_id=ctx.pid,
        name=body.name,
        scopes=sorted(set(body.scopes)),
        prefix=token[:10],
        key_hash=hash_token(token),
        created_by=ctx.user.id,
    )
    ctx.db.add(key)
    ctx.audit("apikey.created", body.name, scopes=key.scopes)
    ctx.db.commit()
    return row(key, token=token)  # the only time the full key is ever returned


@router.delete("/{project_id}/api-keys/{key_id}")
def revoke_key(key_id: str, ctx: ProjectContext = Depends(project_access("apikey.manage"))) -> dict[str, bool]:
    key = owned(ctx.db, ApiKey, key_id, ctx.pid, "API key")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        ctx.audit("apikey.revoked", key.name)
        ctx.db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- webhooks


class WebhookIn(Body):
    url: str = Field(max_length=500)
    events: list[str] = Field(min_length=1)

    @field_validator("events")
    @classmethod
    def _known(cls, values: list[str]) -> list[str]:
        unknown = set(values) - set(jobs.WEBHOOK_EVENTS)
        if unknown:
            raise ValueError(f"unknown event: {', '.join(sorted(unknown))}")
        return sorted(set(values))


@router.get("/{project_id}/webhooks")
def list_webhooks(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    rows = ctx.db.scalars(select(Webhook).where(Webhook.project_id == ctx.pid).order_by(Webhook.created_at))
    return {"items": [row(h) for h in rows], "events": jobs.WEBHOOK_EVENTS}


@router.post("/{project_id}/webhooks", status_code=201)
def create_webhook(body: WebhookIn, ctx: ProjectContext = Depends(project_access("settings.write"))) -> dict[str, Any]:
    secret = new_token("whsec_")
    hook = Webhook(
        project_id=ctx.pid, url=validate_url(body.url), events=body.events, secret_encrypted=encrypt_secret(secret)
    )
    ctx.db.add(hook)
    ctx.audit("webhook.created", body.url)
    ctx.db.commit()
    return row(hook, secret=secret)


@router.post("/{project_id}/webhooks/{hook_id}/test")
def test_webhook(hook_id: str, ctx: ProjectContext = Depends(project_access("settings.write"))) -> dict[str, Any]:
    hook = owned(ctx.db, Webhook, hook_id, ctx.pid, "Webhook")
    jobs.deliver_webhook(hook.id, "test", {"message": "Test delivery from AgentOps"}, attempts=1)
    ctx.db.refresh(hook)
    return row(hook)


@router.delete("/{project_id}/webhooks/{hook_id}")
def delete_webhook(hook_id: str, ctx: ProjectContext = Depends(project_access("settings.write"))) -> dict[str, bool]:
    hook = owned(ctx.db, Webhook, hook_id, ctx.pid, "Webhook")
    ctx.db.delete(hook)
    ctx.audit("webhook.deleted", hook.url)
    ctx.db.commit()
    return {"ok": True}


@router.get("/{project_id}/key-usage")
def key_usage(
    days: int = Query(14, ge=1, le=90), ctx: ProjectContext = Depends(project_access())
) -> list[dict[str, Any]]:
    """Runs received through the SDK or OpenTelemetry, per UTC day."""
    since = utcnow() - timedelta(days=days - 1)
    counts: dict[str, int] = {}
    query = select(Run.started_at).where(
        Run.project_id == ctx.pid, Run.source.in_(["sdk", "otlp"]), Run.started_at >= since
    )
    for started in ctx.db.scalars(query):
        day = started.date().isoformat()
        counts[day] = counts.get(day, 0) + 1
    out = [(since + timedelta(days=i)).date().isoformat() for i in range(days)]
    return [{"date": d, "runs": counts.get(d, 0)} for d in out]
