"""Provider credentials, connection tests, and versioned prices."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import func, select

from ..adapters import PROVIDER_INFO, ProviderError, get_adapter
from ..config import get_settings
from ..context import ProjectContext, project_access
from ..db import utcnow
from ..errors import bad_request, conflict
from ..models import ApiKey, PriceVersion, ProviderCredential, Run
from ..netguard import validate_url
from ..security import decrypt_secret, encrypt_secret, limiter
from .common import Body, owned, row

router = APIRouter(prefix="/projects/{project_id}", tags=["integrations"])
_PROVIDERS = {p["id"]: p for p in PROVIDER_INFO}

SIMULATOR = {
    "id": "synthetic",
    "name": "Built-in simulator",
    "category": "model",
    "description": "Runs offline, for free. It follows fixed rules with chosen faults, so its results are always marked synthetic.",
    "needs_key": False,
    "needs_url": False,
    "docs": "",
}

FRAMEWORKS: list[dict[str, Any]] = [
    {
        "id": "sdk",
        "name": "AgentOps Python SDK",
        "category": "framework",
        "source": "sdk",
        "description": "Report runs from any Python agent. No other dependency is needed.",
        "docs": "/developer",
    },
    {
        "id": "langgraph",
        "name": "LangGraph and LangChain",
        "category": "framework",
        "source": "sdk",
        "description": "A callback handler in the SDK records model and tool calls.",
        "docs": "/developer",
    },
    {
        "id": "opentelemetry",
        "name": "OpenTelemetry (OTLP)",
        "category": "observability",
        "source": "otlp",
        "description": "Send spans that follow the GenAI conventions, from any language, over OTLP/HTTP.",
        "docs": "/developer",
    },
]


class CredentialIn(Body):
    provider: str
    label: str = Field(min_length=1, max_length=120)
    base_url: str = Field("", max_length=500)
    secret: str = Field("", max_length=5000)


class CredentialPatch(Body):
    label: str | None = Field(None, min_length=1, max_length=120)
    base_url: str | None = Field(None, max_length=500)
    secret: str | None = Field(None, max_length=5000)


@router.get("/integrations")
def integrations(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    credentials = list(
        ctx.db.scalars(
            select(ProviderCredential)
            .where(ProviderCredential.project_id == ctx.pid)
            .order_by(ProviderCredential.created_at)
        )
    )
    received = {
        s: (n, last)
        for s, n, last in ctx.db.execute(
            select(Run.source, func.count(), func.max(Run.started_at))
            .where(Run.project_id == ctx.pid, Run.source.in_(["sdk", "otlp"]))
            .group_by(Run.source)
        )
    }
    keys = ctx.db.scalar(
        select(func.count()).select_from(ApiKey).where(ApiKey.project_id == ctx.pid, ApiKey.revoked_at.is_(None))
    )
    return {
        "providers": [
            {**SIMULATOR, "credentials": []},
            *({**p, "credentials": [row(c) for c in credentials if c.provider == p["id"]]} for p in PROVIDER_INFO),
        ],
        "frameworks": [
            {
                **f,
                "runs": received.get(f["source"], (0, None))[0],
                "last_run_at": received.get(f["source"], (0, None))[1],
            }
            for f in FRAMEWORKS
        ],
        "active_api_keys": keys,
        "private_endpoints_allowed": get_settings().allow_private_endpoints,
    }


def _hint(secret: str) -> str:
    return "…" + secret[-4:] if len(secret) >= 12 else "set"


def _check(provider: str, base_url: str, secret: str) -> str:
    info = _PROVIDERS.get(provider)
    if info is None:
        raise bad_request(f"Unknown provider '{provider}'")
    if info["needs_key"] and not secret:
        raise bad_request(f"{info['name']} needs an API key")
    if info["needs_url"] and not base_url:
        raise bad_request(f"{info['name']} needs a base URL")
    return validate_url(base_url) if base_url else ""


@router.post("/credentials", status_code=201)
def add_credential(
    body: CredentialIn, ctx: ProjectContext = Depends(project_access("credential.manage"))
) -> dict[str, Any]:
    base_url = _check(body.provider, body.base_url, body.secret)
    credential = ProviderCredential(
        project_id=ctx.pid,
        provider=body.provider,
        label=body.label,
        base_url=base_url,
        secret_encrypted=encrypt_secret(body.secret) if body.secret else None,
        secret_hint=_hint(body.secret) if body.secret else "",
    )
    ctx.db.add(credential)
    ctx.audit("credential.created", body.label, provider=body.provider)
    ctx.db.commit()
    return row(credential)


@router.patch("/credentials/{credential_id}")
def change_credential(
    credential_id: str, body: CredentialPatch, ctx: ProjectContext = Depends(project_access("credential.manage"))
) -> dict[str, Any]:
    credential = owned(ctx.db, ProviderCredential, credential_id, ctx.pid, "Credential")
    if body.base_url is not None and body.base_url.rstrip("/") != credential.base_url:
        # Otherwise a stored key could be sent to an address chosen by someone who never knew the key.
        if credential.secret_encrypted and not body.secret:
            raise bad_request("Enter the API key again when you change the address")
        credential.base_url = validate_url(body.base_url) if body.base_url else ""
    if body.label:
        credential.label = body.label
    if body.secret:
        credential.secret_encrypted, credential.secret_hint = encrypt_secret(body.secret), _hint(body.secret)
    credential.status, credential.status_detail = "untested", ""
    ctx.audit("credential.updated", credential.label)
    ctx.db.commit()
    return row(credential)


@router.post("/credentials/{credential_id}/test")
def test_credential(credential_id: str, ctx: ProjectContext = Depends(project_access("agent.write"))) -> dict[str, Any]:
    """Make a real request to the provider and store what happened."""
    limiter.check(f"credential-test:{ctx.pid}", 20)
    credential = owned(ctx.db, ProviderCredential, credential_id, ctx.pid, "Credential")
    secret = decrypt_secret(credential.secret_encrypted) if credential.secret_encrypted else None
    models: list[str] = []
    try:
        outcome = get_adapter(credential.provider, credential.base_url, secret).test_connection()
        credential.status, credential.status_detail, models = "connected", outcome["detail"], outcome["models"]
    except ProviderError as exc:
        credential.status, credential.status_detail = "failed", exc.message
    credential.last_tested_at = utcnow()
    ctx.db.commit()
    return row(credential, models=models)


@router.delete("/credentials/{credential_id}")
def remove_credential(
    credential_id: str, ctx: ProjectContext = Depends(project_access("credential.manage"))
) -> dict[str, bool]:
    credential = owned(ctx.db, ProviderCredential, credential_id, ctx.pid, "Credential")
    ctx.db.delete(credential)
    ctx.audit("credential.deleted", credential.label, provider=credential.provider)
    ctx.db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- prices


class PriceEntry(Body):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)
    input_per_million: float = Field(ge=0, le=100_000)
    output_per_million: float = Field(ge=0, le=100_000)
    cached_input_per_million: float | None = Field(None, ge=0, le=100_000)
    source: str = Field(min_length=1, max_length=500)  # where the figure came from
    retrieved_at: str = Field("", max_length=30)  # when it was read there
    currency: Literal["USD"] = "USD"
    synthetic: bool = False


class PricesIn(Body):
    entries: list[PriceEntry] = Field(max_length=500)
    note: str = Field("", max_length=500)


@router.get("/prices")
def prices(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    versions = list(
        ctx.db.scalars(
            select(PriceVersion).where(PriceVersion.project_id == ctx.pid).order_by(PriceVersion.number.desc())
        )
    )
    return {"current": row(versions[0]) if versions else None, "versions": [row(v) for v in versions]}


@router.post("/prices", status_code=201)
def new_prices(body: PricesIn, ctx: ProjectContext = Depends(project_access("settings.write"))) -> dict[str, Any]:
    """Save a new price table. Costs already recorded keep the version they were computed with."""
    entries = [e.model_dump() for e in body.entries]
    names = [(e["provider"], e["model"]) for e in entries]
    if len(names) != len(set(names)):
        raise bad_request("Each model may appear only once")
    last = ctx.db.scalar(
        select(PriceVersion).where(PriceVersion.project_id == ctx.pid).order_by(PriceVersion.number.desc()).limit(1)
    )
    if last and last.entries == entries:
        raise conflict("Nothing changed compared with the current price table")
    version = PriceVersion(
        project_id=ctx.pid,
        number=(last.number if last else 0) + 1,
        note=body.note,
        entries=entries,
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.audit("prices.updated", f"version {version.number}", entries=len(entries))
    ctx.db.commit()
    return row(version)
