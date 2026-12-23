"""Model Intelligence Lab: registry, evaluations, comparison, drift, coverage and benchmark governance."""

from __future__ import annotations

import csv
import io
import json
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import Field, model_validator
from sqlalchemy import delete, func, select

from .. import datasets
from ..adapters import ADAPTERS, ModelRequest, ProviderError
from ..config import get_settings
from ..context import ProjectContext, project_access
from ..db import utcnow
from ..engine.runtime import resolve_adapter
from ..errors import AppError, bad_request, conflict, not_found
from ..lab import analysis, content, external, harness, images, suites
from ..lab.scoring import SCORERS
from ..models import (
    Dataset,
    DatasetVersion,
    Experiment,
    ModelEvaluation,
    ModelProfile,
    ModelResponse,
    ProviderCredential,
    User,
)
from ..redaction import redact_text
from ..reports import csv_safe, markdown_model_report
from ..security import limiter
from .common import Body, owned, row
from .projects import full_settings

router = APIRouter(prefix="/projects/{project_id}/lab", tags=["model lab"])
ACTIVE = {"queued", "running"}


# ---------------------------------------------------------------- registry


class RuntimeInfo(Body):
    """For local models. Recorded by the owner; nothing here is measured unless it says so."""

    artifact: str = Field("", max_length=300)
    quantization: str = Field("", max_length=80)
    engine: str = Field("", max_length=120)
    hardware: str = Field("", max_length=200)
    gpu_memory_gb: float | None = Field(None, ge=0, le=100_000)
    cpu: str = Field("", max_length=200)
    ram_gb: float | None = Field(None, ge=0, le=100_000)
    batch: str = Field("", max_length=80)


class ProfileIn(Body):
    name: str = Field(min_length=1, max_length=120)
    provider: str
    model: str = Field(min_length=1, max_length=120)
    version_label: str = Field("", max_length=120)
    deployment: Literal["api", "local", "synthetic"] = "api"
    credential_id: str | None = None
    modalities: list[Literal["text", "image"]] = Field(default_factory=lambda: ["text"])  # type: ignore[arg-type]
    context_window: int | None = Field(None, ge=128, le=100_000_000)
    context_source: str = Field("", max_length=500)
    parameters: dict[str, Any] = Field(default_factory=dict)
    runtime: RuntimeInfo = Field(default_factory=lambda: RuntimeInfo.model_validate({}))
    notes: str = Field("", max_length=4000)
    active: bool = True

    @model_validator(mode="after")
    def _sourced(self) -> ProfileIn:
        if self.context_window and not self.context_source:
            raise ValueError("Say where the context window figure comes from")
        return self


def _check_profile(ctx: ProjectContext, body: ProfileIn, existing: str = "") -> dict[str, Any]:
    if body.provider not in ADAPTERS:
        raise bad_request(f"Unknown provider '{body.provider}'")
    if body.credential_id:
        credential = owned(ctx.db, ProviderCredential, body.credential_id, ctx.pid, "Credential")
        if credential.provider != body.provider:
            raise bad_request("This credential belongs to another provider")
    clash = ctx.db.scalar(
        select(ModelProfile).where(ModelProfile.project_id == ctx.pid, ModelProfile.name == body.name)
    )
    if clash and clash.id != existing:
        raise conflict(f"A model called '{body.name}' is already registered")
    values = body.model_dump()
    values["modalities"] = sorted({"text", *body.modalities}, reverse=True)
    if ADAPTERS[body.provider].synthetic:
        values["deployment"] = "synthetic"
    return values


def _profile(ctx: ProjectContext, p: ModelProfile) -> dict[str, Any]:
    adapter = ADAPTERS[p.provider]
    count, last = ctx.db.execute(
        select(func.count(), func.max(ModelEvaluation.created_at)).where(ModelEvaluation.profile_id == p.id)
    ).one()
    return row(
        p,
        evaluations=count,
        last_evaluated_at=last,
        adapter={
            "images": adapter.supports_images,
            "logprobs": adapter.supports_logprobs,
            "streaming": adapter.supports_streaming,
            "synthetic": adapter.synthetic,
        },
    )


@router.get("/models")
def list_models(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    query = select(ModelProfile).where(ModelProfile.project_id == ctx.pid).order_by(ModelProfile.created_at)
    return [_profile(ctx, p) for p in ctx.db.scalars(query)]


@router.post("/models", status_code=201)
def register(body: ProfileIn, ctx: ProjectContext = Depends(project_access("agent.write"))) -> dict[str, Any]:
    profile = ModelProfile(project_id=ctx.pid, **_check_profile(ctx, body))
    ctx.db.add(profile)
    ctx.audit("model.registered", profile.name, provider=profile.provider, model=profile.model)
    ctx.db.commit()
    return _profile(ctx, profile)


@router.get("/models/{profile_id}")
def model_detail(profile_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    profile = owned(ctx.db, ModelProfile, profile_id, ctx.pid, "Model")
    query = (
        select(ModelEvaluation)
        .where(ModelEvaluation.profile_id == profile.id)
        .order_by(ModelEvaluation.created_at.desc())
        .limit(100)
    )
    table = next(m for m in analysis.coverage(ctx.db, ctx.pid)["models"] if m["id"] == profile.id)
    return {
        **_profile(ctx, profile),
        "history": [_brief(e, profile.name) for e in ctx.db.scalars(query)],
        "coverage": table,
        "drift": analysis.drift(ctx.db, profile),
    }


@router.put("/models/{profile_id}")
def change_model(
    profile_id: str, body: ProfileIn, ctx: ProjectContext = Depends(project_access("agent.write"))
) -> dict[str, Any]:
    """Finished evaluations keep a snapshot of the model as it was, so a change never rewrites history."""
    profile = owned(ctx.db, ModelProfile, profile_id, ctx.pid, "Model")
    values = _check_profile(ctx, body, profile.id)
    changed = sorted(k for k, v in values.items() if getattr(profile, k) != v)
    if {"provider", "model", "credential_id"} & set(changed):
        profile.status, profile.status_detail, profile.observed_model = "untested", "", ""
    for key, value in values.items():
        setattr(profile, key, value)
    ctx.audit("model.changed", profile.name, fields=changed)
    ctx.db.commit()
    return _profile(ctx, profile)


@router.delete("/models/{profile_id}")
def remove_model(profile_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, bool]:
    profile = owned(ctx.db, ModelProfile, profile_id, ctx.pid, "Model")
    used = ctx.db.scalar(
        select(func.count()).select_from(ModelEvaluation).where(ModelEvaluation.profile_id == profile.id)
    )
    if used:
        raise conflict(f"This model has {used} evaluations. Deactivate it, or delete its evaluations first.")
    ctx.db.delete(profile)
    ctx.audit("model.removed", profile.name)
    ctx.db.commit()
    return {"ok": True}


@router.post("/models/{profile_id}/test")
def test_model(profile_id: str, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    """Send one very short real request to this exact model."""
    profile = owned(ctx.db, ModelProfile, profile_id, ctx.pid, "Model")
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    began = time.perf_counter()
    try:
        adapter = resolve_adapter(ctx.db, ctx.pid, profile.provider, profile.credential_id)
        ctx.db.commit()  # do not hold a transaction open while waiting for the network
        reply = adapter.complete(
            ModelRequest(
                model=profile.model,
                messages=[{"role": "user", "content": "Reply with the word ready."}],
                max_tokens=64,
                timeout=30,
                context={"phase": "text"},
            )
        )
        profile.status, profile.observed_model = "connected", reply.model or ""
        profile.status_detail = f"Answered in {(time.perf_counter() - began) * 1000:,.0f} ms"
        if reply.model and reply.model != profile.model:
            profile.status_detail += f". The provider reports the model as {reply.model}."
    except ProviderError as exc:
        profile.status, profile.status_detail = "failed", redact_text(exc.message)[:500]
    profile.last_verified_at = utcnow()
    ctx.audit("model.tested", profile.name, status=profile.status)
    ctx.db.commit()
    return _profile(ctx, profile)


# ---------------------------------------------------------------- benchmarks and governance


class Criterion(Body):
    metric: str
    threshold: float = Field(ge=0, le=10_000_000)
    rationale: str = Field(min_length=3, max_length=500)  # why this value, written before results are seen


class Reference(Body):
    """A published figure, shown for context only and never used in a comparison."""

    model: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=60)
    source_url: str = Field(min_length=8, max_length=500, pattern=r"^https?://")
    conditions: str = Field(min_length=3, max_length=500)


class GovernanceIn(Body):
    capability: str | None = None
    objective: str | None = Field(None, max_length=1000)
    scoring: str | None = Field(None, max_length=1000)
    source: str | None = Field(None, max_length=1000)
    source_url: str | None = Field(None, max_length=500, pattern=r"^(https?://.*)?$")
    license: str | None = Field(None, max_length=200)
    split: Literal["train", "dev", "test", "holdout"] | None = None
    task: Literal["", "classification", "regression"] | None = None
    protocol: str | None = Field(None, max_length=2000)
    contamination: str | None = Field(None, max_length=1000)
    limitations: list[str] | None = Field(None, max_length=20)
    references: list[Reference] | None = Field(None, max_length=50)


class AcceptanceIn(Body):
    criteria: list[Criterion] = Field(max_length=10)
    minimum_tasks: int = Field(30, ge=1, le=100_000)
    max_failure_rate: float = Field(0.05, ge=0, le=1)


def _benchmark(ctx: ProjectContext, d: Dataset) -> dict[str, Any]:
    version = ctx.db.get(DatasetVersion, d.current_version_id) if d.current_version_id else None
    uses = ctx.db.scalar(
        select(func.count())
        .select_from(ModelEvaluation)
        .join(DatasetVersion, DatasetVersion.id == ModelEvaluation.dataset_version_id)
        .where(DatasetVersion.dataset_id == d.id)
    )
    return {
        "dataset_id": d.id,
        "name": d.name,
        "description": d.description,
        "synthetic": d.is_synthetic,
        "version_id": version.id if version else None,
        "version": version.number if version else 0,
        "cases": version.case_count if version else 0,
        "governance": d.governance or {},
        "evaluations": uses,
    }


@router.get("/benchmarks")
def list_benchmarks(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    items = list(ctx.db.scalars(
        select(Dataset).where(Dataset.project_id == ctx.pid, Dataset.archived.is_(False)).order_by(Dataset.created_at)
    ))  # fmt: skip
    installed = {(d.governance or {}).get("benchmark_id") for d in items}
    return {
        "items": [_benchmark(ctx, d) for d in items],
        "suites": [
            {
                "key": k,
                "installed": k in installed,
                **{n: v for n, v in s.items() if n != "cases"},
                "size": len(s["cases"]()),
            }
            for k, s in suites.SUITES.items()
        ],
        "external": external.catalogue(),
        "not_included": external.NOT_INCLUDED,
        "capabilities": suites.CAPABILITIES,
        "scorers": {k: v[1] for k, v in SCORERS.items()},
        "acceptance_metrics": analysis.ACCEPTANCE_METRICS,
        "code_enabled": get_settings().enable_code_evaluators,
    }


@router.post("/suites/{key}", status_code=201)
def add_suite(key: str, ctx: ProjectContext = Depends(project_access("dataset.write"))) -> dict[str, Any]:
    if key not in suites.SUITES:
        raise not_found("Suite")
    if ctx.db.scalar(select(Dataset).where(Dataset.project_id == ctx.pid, Dataset.name == suites.SUITES[key]["name"])):
        raise conflict("This suite is already in the project")
    dataset = suites.install_suite(ctx.db, ctx.pid, key, ctx.user.id)
    ctx.audit("dataset.created", dataset.name, suite=key)
    ctx.db.commit()
    return _benchmark(ctx, dataset)


class ExternalIn(Body):
    config: str = Field("", max_length=60)
    limit: int = Field(200, ge=10, le=10_000)
    seed: int = Field(0, ge=0, le=2**31 - 1)
    filename: str = Field("", max_length=255)
    content: str = ""  # empty means: fetch from the official source


@router.post("/external/{key}", status_code=201)
def add_external(
    key: str, body: ExternalIn, ctx: ProjectContext = Depends(project_access("dataset.write"))
) -> dict[str, Any]:
    if key not in external.EXTERNAL:
        raise not_found("Benchmark")
    spec = external.EXTERNAL[key]
    config = body.config or spec["config"]
    if config not in spec["configs"]:
        raise bad_request(f"Choose one of: {', '.join(spec['configs'])}")
    name = f"{spec['name']}{f' {config}' if len(spec['configs']) > 1 else ''}"
    if ctx.db.scalar(select(Dataset).where(Dataset.project_id == ctx.pid, Dataset.name == name)):
        raise conflict(f"'{name}' is already in the project")
    if body.content:
        rows, origin = external.parse_rows(body.filename, body.content), f"File {body.filename or 'upload'}"
    else:
        ctx.db.commit()
        rows, origin = external.fetch_rows(key, config, body.limit, body.seed), "Hugging Face dataset server"
    cases, sample = external.convert(key, rows, limit=body.limit, seed=body.seed)
    clean, problems = datasets.validate_cases(cases)
    errors = [p for p in problems if p["level"] == "error"]
    if errors:
        raise AppError(422, "invalid_dataset", f"Row {errors[0]['row']}: {errors[0]['message']}", problems[:100])
    dataset = Dataset(project_id=ctx.pid, name=name, description=spec["objective"], kind="model",
                      governance=external.governance(key, config, sample, origin))  # fmt: skip
    ctx.db.add(dataset)
    ctx.db.flush()
    datasets.add_version(ctx.db, dataset, clean, origin="import", note=origin, created_by=ctx.user.id)
    ctx.audit("dataset.created", dataset.name, benchmark=key, cases=len(clean), origin=origin)
    ctx.db.commit()
    return _benchmark(ctx, dataset)


@router.patch("/benchmarks/{dataset_id}")
def change_governance(
    dataset_id: str, body: GovernanceIn, ctx: ProjectContext = Depends(project_access("dataset.write"))
) -> dict[str, Any]:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    changes = body.model_dump(exclude_none=True)
    if changes.get("capability", "custom") not in {*suites.CAPABILITIES, "custom"}:
        raise bad_request("Unknown capability")
    dataset.governance = {**(dataset.governance or {}), **changes}
    ctx.audit("benchmark.governance_changed", dataset.name, fields=sorted(changes))
    ctx.db.commit()
    return _benchmark(ctx, dataset)


@router.put("/benchmarks/{dataset_id}/acceptance")
def set_acceptance(
    dataset_id: str, body: AcceptanceIn, ctx: ProjectContext = Depends(project_access("settings.write"))
) -> dict[str, Any]:
    """Thresholds apply to evaluations created from now on. Finished evaluations keep the version they started with."""
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    unknown = [c.metric for c in body.criteria if c.metric not in analysis.ACCEPTANCE_METRICS]
    if unknown:
        raise bad_request(f"Unknown metric '{unknown[0]}'")
    for c in body.criteria:
        if analysis.ACCEPTANCE_METRICS[c.metric]["unit"] == "share" and c.threshold > 1:
            raise bad_request("Give a share between 0 and 1, for example 0.8")
    before = (dataset.governance or {}).get("acceptance") or {}
    acceptance = {**body.model_dump(), "version": before.get("version", 0) + 1, "set_by": ctx.user.email,
                  "set_at": utcnow().isoformat()}  # fmt: skip
    dataset.governance = {**(dataset.governance or {}), "acceptance": acceptance}
    ctx.audit(
        "benchmark.acceptance_changed", dataset.name, version=acceptance["version"], before=before.get("criteria")
    )
    ctx.db.commit()
    return _benchmark(ctx, dataset)


@router.get("/benchmarks/{dataset_id}/integrity")
def check_integrity(
    dataset_id: str, version_id: str | None = None, ctx: ProjectContext = Depends(project_access())
) -> dict[str, Any]:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    version = ctx.db.get(DatasetVersion, version_id or dataset.current_version_id or "")
    if version is None or version.dataset_id != dataset.id:
        raise not_found("Dataset version")
    return analysis.integrity(ctx.db, dataset, version)


@router.get("/benchmarks/{dataset_id}/preview")
def preview(dataset_id: str, ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    """One case per category exactly as a model receives it, with its reference and scoring rule."""
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    seen: dict[str, dict[str, Any]] = {}
    for case in harness.load_cases(ctx.db, dataset.current_version_id or ""):
        if case["category"] in seen or len(seen) >= 12:
            continue
        system, messages = content.build(case)
        text = messages[-1]["content"]
        seen[case["category"]] = {
            "key": case["key"],
            "category": case["category"],
            "system": system,
            "text": text
            if len(text) < 3000
            else f"{text[:1400]}\n[… {len(text) - 2800:,} characters …]\n{text[-1400:]}",
            "turns": len(messages),
            "images": [f"data:{i['mime']};base64,{i['data']}" for i in messages[-1].get("images", [])],
            "expected": case["expected"],
            "scoring": ((case["criteria"] or {}).get("scoring") or {}).get("method", "exact"),
        }
    return list(seen.values())


# ---------------------------------------------------------------- evaluations


class EvaluationIn(Body):
    name: str = Field("", max_length=200)
    profile_ids: list[str] = Field(min_length=1, max_length=6)
    dataset_id: str
    dataset_version_id: str | None = None
    trials: int = Field(1, ge=1, le=50)
    seed: int = Field(0, ge=0, le=2**31 - 1)
    sample: int | None = Field(None, ge=1, le=10_000)
    sample_seed: int = Field(0, ge=0, le=2**31 - 1)
    system: str = Field("", max_length=8000)
    temperature: float | None = Field(None, ge=0, le=2)
    max_tokens: int = Field(1024, ge=8, le=128_000)
    confidence: Literal["none", "verbalized", "logprobs"] = "none"
    concurrency: int = Field(2, ge=1, le=32)
    timeout_s: float | None = Field(None, ge=1, le=600)
    stream: bool = False
    max_cost_usd: float | None = Field(None, ge=0)
    max_total_tokens: int | None = Field(None, ge=1)
    experiment_id: str | None = None
    use_holdout: bool = False
    authorizations: list[str] = Field(default_factory=list, max_length=6)


def _plans(ctx: ProjectContext, body: EvaluationIn) -> list[harness.Plan]:
    limits = full_settings(ctx.project)["execution"]
    dataset = owned(ctx.db, Dataset, body.dataset_id, ctx.pid, "Dataset")
    version = ctx.db.get(DatasetVersion, body.dataset_version_id or dataset.current_version_id or "")
    if version is None or version.dataset_id != dataset.id:
        raise not_found("Dataset version")
    if (dataset.governance or {}).get("split") == "holdout" and not body.use_holdout:
        raise AppError(
            409, "holdout", "This is a holdout set, meant for one final check. Confirm that you want to use it."
        )
    if len(set(body.profile_ids)) != len(body.profile_ids):
        raise bad_request("Choose each model once")
    options = {
        "trials": body.trials,
        "seed": body.seed,
        "sample": body.sample,
        "sample_seed": body.sample_seed,
        "system": body.system,
        "temperature": body.temperature,
        "max_tokens": body.max_tokens,
        "confidence": body.confidence,
        "stream": body.stream,
        # A request may ask for less than the project allows, never for more.
        "concurrency": min(body.concurrency, limits["max_concurrency"]),
        "timeout_s": min(body.timeout_s or limits["eval_timeout_s"], limits["eval_timeout_s"]),
        "max_cost_usd": min(body.max_cost_usd if body.max_cost_usd is not None else limits["max_eval_cost_usd"],
                            limits["max_eval_cost_usd"]),
        "max_total_tokens": min(body.max_total_tokens or limits["max_eval_tokens"], limits["max_eval_tokens"]),
    }  # fmt: skip
    out = []
    for profile_id in body.profile_ids:
        profile = owned(ctx.db, ModelProfile, profile_id, ctx.pid, "Model")
        if not profile.active:
            raise bad_request(f"'{profile.name}' is inactive")
        out.append(harness.Plan(ctx.db, ctx.project, profile, version, options, limits))
    return out


def _brief(e: ModelEvaluation, model_name: str | None = None) -> dict[str, Any]:
    summary = e.summary or {}
    success = summary.get("success") or {}
    return row(
        e,
        "summary",
        "estimate",
        "acceptance",
        model_name=model_name,
        rate=success.get("rate"),
        interval=success.get("interval"),
        counts=summary.get("counts"),
        verdict=(summary.get("acceptance") or {}).get("verdict", "none"),
        latency_median_ms=(summary.get("latency") or {}).get("median_ms"),
        latency_p95_ms=(summary.get("latency") or {}).get("p95_ms"),
    )


@router.post("/evaluations/estimate")
def estimate(body: EvaluationIn, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    """What this would send and what it could cost. Nothing is sent."""
    prices = harness.current_prices(ctx.db, ctx.pid)
    items = [
        {"profile_id": p.profile.id, "name": p.profile.name, "synthetic": p.synthetic, **p.estimate(prices)}
        for p in _plans(ctx, body)
    ]
    limits = full_settings(ctx.project)["execution"]
    total = sum(i["requests"] for i in items)
    return {
        "items": items,
        "requests": total,
        "over_request_limit": total > limits["max_eval_requests"],
        "request_limit": limits["max_eval_requests"],
        "authorization_required": any(i["authorization_required"] for i in items),
    }


@router.post("/evaluations", status_code=202)
def start(body: EvaluationIn, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    if body.experiment_id:
        owned(ctx.db, Experiment, body.experiment_id, ctx.pid, "Experiment")
    created = harness.create(ctx.db, ctx.project, _plans(ctx, body), name=body.name, created_by=ctx.user.id,
                             authorizations=set(body.authorizations), experiment_id=body.experiment_id)  # fmt: skip
    for e in created:
        ctx.audit("evaluation.started", e.name, requests=e.total, cost_limit=e.limits["max_cost_usd"],
                  authorised=bool(e.estimate["authorized_by"]))  # fmt: skip
    ids = [e.id for e in created]
    ctx.db.commit()
    harness.pump(ctx.pid)
    return {"ids": ids, "group_id": ctx.db.get(ModelEvaluation, ids[0]).group_id}  # type: ignore[union-attr]


@router.get("/evaluations")
def list_evaluations(
    capability: str = "",
    profile_id: str = "",
    status: str = "",
    limit: int = 100,
    ctx: ProjectContext = Depends(project_access()),
) -> list[dict[str, Any]]:
    query = (
        select(ModelEvaluation, ModelProfile.name)
        .join(ModelProfile, ModelProfile.id == ModelEvaluation.profile_id)
        .where(ModelEvaluation.project_id == ctx.pid)
        .order_by(ModelEvaluation.created_at.desc(), ModelEvaluation.id)
        .limit(max(1, min(limit, 500)))
    )
    if capability:
        query = query.where(ModelEvaluation.capability == capability)
    if profile_id:
        query = query.where(ModelEvaluation.profile_id == profile_id)
    if status:
        query = query.where(ModelEvaluation.status == status)
    return [_brief(e, name) for e, name in ctx.db.execute(query)]


@router.get("/evaluations/{evaluation_id}")
def evaluation_detail(evaluation_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    e = owned(ctx.db, ModelEvaluation, evaluation_id, ctx.pid, "Evaluation")
    profile = ctx.db.get(ModelProfile, e.profile_id)
    version = ctx.db.get(DatasetVersion, e.dataset_version_id)
    dataset = ctx.db.get(Dataset, version.dataset_id) if version else None
    approver = ctx.db.get(User, (e.estimate or {}).get("authorized_by") or "")
    if e.status == "running":
        harness.refresh_summary(ctx.db, e)  # partial figures while it runs; not stored
        ctx.db.expunge(e)
    return row(
        e,
        model_name=profile.name if profile else None,
        dataset={"id": dataset.id, "name": dataset.name, "governance": dataset.governance} if dataset else None,
        authorized_by=approver.name if approver else None,
        not_reproducible=[
            "The provider may change a hosted model or its serving settings without notice.",
            "A seed is a request, not a guarantee. Some providers ignore it.",
        ]
        if not e.synthetic
        else [],
    )


@router.get("/evaluations/{evaluation_id}/responses")
def list_responses(
    evaluation_id: str,
    verdict: str = "",
    category: str = "",
    limit: int = 50,
    offset: int = 0,
    ctx: ProjectContext = Depends(project_access()),
) -> dict[str, Any]:
    e = owned(ctx.db, ModelEvaluation, evaluation_id, ctx.pid, "Evaluation")
    cases = {c["key"]: c for c in harness.load_cases(ctx.db, e.dataset_version_id)}
    query = select(ModelResponse).where(ModelResponse.evaluation_id == e.id)
    if verdict == "problems":
        query = query.where(ModelResponse.verdict != "correct")
    elif verdict:
        query = query.where(ModelResponse.verdict == verdict)
    if category:
        query = query.where(ModelResponse.case_key.in_([k for k, c in cases.items() if c["category"] == category]))
    total = ctx.db.scalar(select(func.count()).select_from(query.subquery()))
    page = (
        query.order_by(ModelResponse.case_key, ModelResponse.trial)
        .limit(max(1, min(limit, 200)))
        .offset(max(0, offset))
    )
    return {
        "total": total,
        "items": [
            row(
                r,
                category=cases[r.case_key]["category"],
                input=cases[r.case_key]["input"],
                expected=cases[r.case_key]["expected"],
                variables={k: v for k, v in cases[r.case_key]["variables"].items() if k != "image"},
                image=_image(cases[r.case_key]),
                scoring=(cases[r.case_key]["criteria"] or {}).get("scoring") or {},
            )
            for r in ctx.db.scalars(page)
        ],
    }


def _image(case: dict[str, Any]) -> str | None:
    value = (case["variables"] or {}).get("image")
    if not value:
        return None
    attached = images.attachment(value)
    return f"data:{attached['mime']};base64,{attached['data']}"


@router.post("/evaluations/{evaluation_id}/cancel")
def cancel(evaluation_id: str, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    e = owned(ctx.db, ModelEvaluation, evaluation_id, ctx.pid, "Evaluation")
    harness.cancel(ctx.db, e)
    ctx.audit("evaluation.cancelled", e.name)
    ctx.db.commit()
    return _brief(e)


class ResumeIn(Body):
    max_cost_usd: float | None = Field(None, ge=0)
    max_total_tokens: int | None = Field(None, ge=1)


@router.post("/evaluations/{evaluation_id}/resume", status_code=202)
def resume(
    evaluation_id: str, body: ResumeIn, ctx: ProjectContext = Depends(project_access("run.execute"))
) -> dict[str, Any]:
    e = owned(ctx.db, ModelEvaluation, evaluation_id, ctx.pid, "Evaluation")
    allowed = full_settings(ctx.project)["execution"]
    if (body.max_cost_usd or 0) > allowed["max_eval_cost_usd"] or (body.max_total_tokens or 0) > allowed[
        "max_eval_tokens"
    ]:
        raise bad_request("This is above the project limit. An owner can raise it in Settings.")
    harness.resume(ctx.db, e, body.model_dump())
    ctx.audit("evaluation.resumed", e.name, **body.model_dump(exclude_none=True))
    ctx.db.commit()
    harness.pump(ctx.pid)
    ctx.db.refresh(e)
    return _brief(e)


@router.delete("/evaluations/{evaluation_id}")
def remove_evaluation(
    evaluation_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))
) -> dict[str, bool]:
    e = owned(ctx.db, ModelEvaluation, evaluation_id, ctx.pid, "Evaluation")
    if e.status in ACTIVE:
        raise conflict("Cancel this evaluation before deleting it")
    ctx.audit("evaluation.deleted", e.name, answers=e.done)
    ctx.db.execute(delete(ModelResponse).where(ModelResponse.evaluation_id == e.id))
    ctx.db.delete(e)
    ctx.db.commit()
    return {"ok": True}


@router.get("/evaluations/{evaluation_id}/export")
def export(
    evaluation_id: str,
    format: Literal["markdown", "json", "csv"] = "markdown",
    ctx: ProjectContext = Depends(project_access("data.export")),
) -> Response:
    e = owned(ctx.db, ModelEvaluation, evaluation_id, ctx.pid, "Evaluation")
    ctx.audit("data.exported", e.name, format=format)
    ctx.db.commit()
    profile = ctx.db.get(ModelProfile, e.profile_id)
    version = ctx.db.get(DatasetVersion, e.dataset_version_id)
    dataset = ctx.db.get(Dataset, version.dataset_id) if version else None
    if format == "markdown":
        text = markdown_model_report(e, profile.name if profile else "", (dataset.governance if dataset else {}) or {})
        return Response(text, media_type="text/markdown")
    rows = analysis.responses(ctx.db, e.id)
    if format == "json":
        data = {"evaluation": row(e), "model": profile.name if profile else "", "responses": [row(r) for r in rows]}
        return Response(json.dumps(data, indent=2, default=str, ensure_ascii=False), media_type="application/json")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = ["case_key", "trial", "status", "verdict", "score", "parsed", "confidence", "latency_ms", "ttft_ms",
               "input_tokens", "output_tokens", "cached_tokens", "cost_usd", "attempts", "response_model", "error",
               "output"]  # fmt: skip
    writer.writerow([*columns, "synthetic"])
    for r in rows:
        writer.writerow([csv_safe(getattr(r, c)) for c in columns] + [e.synthetic])
    return Response(buffer.getvalue(), media_type="text/csv")


# ---------------------------------------------------------------- views across evaluations


@router.get("/compare")
def compare(ids: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    wanted = list(dict.fromkeys(i for i in ids.split(",") if i))
    if not 2 <= len(wanted) <= 6:
        raise bad_request("Choose between two and six evaluations")
    found = [owned(ctx.db, ModelEvaluation, i, ctx.pid, "Evaluation") for i in wanted]
    unfinished = [e.name for e in found if e.status in ACTIVE]
    if unfinished:
        raise conflict(f"'{unfinished[0]}' is still running")
    return analysis.compare(ctx.db, found)


@router.get("/coverage")
def coverage(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    return analysis.coverage(ctx.db, ctx.pid)


@router.get("/overview")
def overview(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    everything = list(ctx.db.execute(
        select(ModelEvaluation, ModelProfile.name)
        .join(ModelProfile, ModelProfile.id == ModelEvaluation.profile_id)
        .where(ModelEvaluation.project_id == ctx.pid)
        .order_by(ModelEvaluation.created_at)
    ))  # fmt: skip
    finished = [(e, n) for e, n in everything if e.status == "completed"]
    problems = ctx.db.execute(
        select(ModelResponse.case_key, ModelResponse.verdict, ModelResponse.error, ModelResponse.evaluation_id,
               ModelEvaluation.name, ModelResponse.created_at)
        .join(ModelEvaluation, ModelEvaluation.id == ModelResponse.evaluation_id)
        .where(ModelEvaluation.project_id == ctx.pid, ModelResponse.verdict.in_(["failed", "invalid", "missing", "unsupported"]))
        .order_by(ModelResponse.created_at.desc())
        .limit(8)
    )  # fmt: skip
    statuses: dict[str, int] = {}
    for e, _ in everything:
        statuses[e.status] = statuses.get(e.status, 0) + 1
    costs = [e.cost_usd for e, _ in finished if e.cost_usd is not None]
    return {
        "models": ctx.db.scalar(select(func.count()).select_from(ModelProfile).where(ModelProfile.project_id == ctx.pid)),
        "statuses": statuses,
        "answers": sum(e.done for e, _ in everything),
        "cost_usd": sum(costs) if costs else None,
        "without_cost": len(finished) - len(costs),
        "synthetic_only": bool(everything) and all(e.synthetic for e, _ in everything),
        "coverage": analysis.coverage(ctx.db, ctx.pid),
        "recent": [_brief(e, n) for e, n in reversed(everything[-8:])],
        "problems": [dict(p._mapping) for p in problems],
        "trend": [
            {"id": e.id, "model": n, "at": e.created_at, "capability": e.capability, "cost_usd": e.cost_usd,
             "latency_median_ms": (e.summary.get("latency") or {}).get("median_ms"),
             "latency_p95_ms": (e.summary.get("latency") or {}).get("p95_ms"), "answers": e.done}
            for e, n in finished[-60:]
        ],
    }  # fmt: skip
