"""Evaluator registry, versions, and testing against sample data or a stored run."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import Field, ValidationError
from sqlalchemy import func, select

from ..config import get_settings
from ..context import ProjectContext, project_access
from ..demo import DEFAULT_EVALUATORS
from ..engine.finalize import eval_context
from ..engine.runtime import resolve_adapter
from ..errors import bad_request, conflict, not_found
from ..evaluation import REGISTRY, EvalContext
from ..evaluation.judge import DIMENSIONS
from ..evaluation.validation import validate_evaluator
from ..models import Evaluation, Evaluator, EvaluatorVersion, Run, TestCase
from ..security import limiter
from .common import Body, owned, row

router = APIRouter(prefix="/projects/{project_id}", tags=["evaluators"])


class VersionIn(Body):
    config: dict[str, Any] = Field(default_factory=dict)
    threshold: float = Field(1.0, ge=0, le=1)
    note: str = Field("", max_length=500)


class EvaluatorIn(VersionIn):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=4000)
    category: str = Field("general", max_length=60)
    type: str


class EvaluatorPatch(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=4000)
    category: str | None = Field(None, max_length=60)
    archived: bool | None = None


class TestIn(Body):
    type: str
    config: dict[str, Any] = Field(default_factory=dict)
    threshold: float = Field(1.0, ge=0, le=1)
    run_id: str | None = None
    input: Any = None
    output: Any = None
    expected: Any = None
    criteria: dict[str, Any] = Field(default_factory=dict)


def _validated(ctx: ProjectContext, kind: str, config: dict[str, Any]) -> dict[str, Any]:
    if kind not in REGISTRY:
        raise bad_request(f"Unknown evaluator type '{kind}'")
    if kind == "python_code":
        ctx.require("evaluator.code")
        if not get_settings().enable_code_evaluators:
            raise bad_request("Code evaluators are off. Set AGENTOPS_ENABLE_CODE_EVALUATORS=true to allow them.")
    try:
        return REGISTRY[kind].config_model.model_validate(config).model_dump(mode="json")
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(map(str, first["loc"]))
        raise bad_request(f"{field}: {first['msg']}" if field else first["msg"]) from exc


@router.get("/evaluator-types")
def types(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    return {
        "items": [
            {
                "type": e.type,
                "title": e.title,
                "description": e.description,
                "nature": e.nature,
                "default_threshold": e.default_threshold,
                "config_schema": e.config_model.model_json_schema(),
                "enabled": e.type != "python_code" or get_settings().enable_code_evaluators,
            }
            for e in REGISTRY.values()
        ],
        "dimensions": DIMENSIONS,
    }


@router.get("/evaluators")
def list_evaluators(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    usage = {
        k: (n, mean, passed)
        for k, n, mean, passed in ctx.db.execute(
            select(
                EvaluatorVersion.evaluator_id,
                func.count(Evaluation.score),
                func.avg(Evaluation.score),
                func.count().filter(Evaluation.passed.is_(True)),
            )
            .join(Evaluation, Evaluation.evaluator_version_id == EvaluatorVersion.id)
            .join(Evaluator, Evaluator.id == EvaluatorVersion.evaluator_id)
            .where(Evaluator.project_id == ctx.pid, Evaluation.status == "scored")
            .group_by(EvaluatorVersion.evaluator_id)
        )
    }
    out = []
    query = select(Evaluator).where(Evaluator.project_id == ctx.pid).order_by(Evaluator.created_at)
    for evaluator in ctx.db.scalars(query):
        version = ctx.db.get(EvaluatorVersion, evaluator.current_version_id) if evaluator.current_version_id else None
        count, mean, passed = usage.get(evaluator.id, (0, None, 0))
        implementation = REGISTRY.get(evaluator.type)
        out.append(
            row(
                evaluator,
                nature=implementation.nature if implementation else "unavailable",
                version=row(version) if version else None,
                scored=count,
                mean_score=float(mean) if mean is not None else None,
                pass_rate=passed / count if count else None,
            )
        )
    return out


@router.post("/evaluators/defaults", status_code=201)
def install_defaults(ctx: ProjectContext = Depends(project_access("evaluator.write"))) -> dict[str, int]:
    """Add the recommended starter evaluators that this project does not have yet."""
    existing = set(ctx.db.scalars(select(Evaluator.name).where(Evaluator.project_id == ctx.pid)))
    added = 0
    for spec in DEFAULT_EVALUATORS:
        if spec["name"] not in existing:
            _create(ctx, EvaluatorIn(**{**spec, "note": "Initial version"}))
            added += 1
    ctx.db.commit()
    return {"added": added}


def _create(ctx: ProjectContext, body: EvaluatorIn) -> Evaluator:
    config = _validated(ctx, body.type, body.config)
    evaluator = Evaluator(
        project_id=ctx.pid,
        name=body.name,
        description=body.description,
        category=body.category,
        type=body.type,
    )
    ctx.db.add(evaluator)
    ctx.db.flush()
    version = EvaluatorVersion(
        evaluator_id=evaluator.id,
        number=1,
        config=config,
        threshold=body.threshold,
        note=body.note or "Initial version",
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.db.flush()
    evaluator.current_version_id = version.id
    ctx.audit("evaluator.created", evaluator.name, type=body.type)
    return evaluator


@router.post("/evaluators", status_code=201)
def create(body: EvaluatorIn, ctx: ProjectContext = Depends(project_access("evaluator.write"))) -> dict[str, Any]:
    if ctx.db.scalar(select(Evaluator).where(Evaluator.project_id == ctx.pid, Evaluator.name == body.name)):
        raise conflict(f"An evaluator called '{body.name}' already exists")
    evaluator = _create(ctx, body)
    ctx.db.commit()
    return row(evaluator)


@router.post("/evaluators/test")
def test(body: TestIn, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    """Run an evaluator without saving anything, on typed-in data or on a stored run."""
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    config = _validated(ctx, body.type, body.config)
    if body.run_id:
        run = owned(ctx.db, Run, body.run_id, ctx.pid, "Run")
        context = eval_context(ctx.db, run, ctx.db.get(TestCase, run.test_case_id) if run.test_case_id else None)
    else:
        context = EvalContext(
            run_id="sample",
            input=body.input,
            output=body.output,
            expected=body.expected,
            criteria=body.criteria,
            resolve_adapter=lambda p, c: resolve_adapter(ctx.db, ctx.pid, p, c),
        )
    implementation = REGISTRY[body.type]
    result = implementation.evaluate(context, implementation.config_model.model_validate(config))
    return {
        "nature": implementation.nature,
        "status": result.status,
        "score": result.score,
        "passed": None if result.score is None else result.score >= body.threshold,
        "threshold": body.threshold,
        "criteria": result.criteria,
        "explanation": result.explanation,
        "evidence": result.evidence,
        "judge_model": result.judge_model,
        "judge_provider": result.judge_provider,
    }


@router.get("/evaluators/{evaluator_id}")
def detail(evaluator_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    evaluator = owned(ctx.db, Evaluator, evaluator_id, ctx.pid, "Evaluator")
    versions = ctx.db.scalars(
        select(EvaluatorVersion)
        .where(EvaluatorVersion.evaluator_id == evaluator.id)
        .order_by(EvaluatorVersion.number.desc())
    )
    usage = {
        k: {"count": n, "mean": float(mean) if mean is not None else None}
        for k, n, mean in ctx.db.execute(
            select(Evaluation.evaluator_version_id, func.count(Evaluation.score), func.avg(Evaluation.score))
            .join(EvaluatorVersion, EvaluatorVersion.id == Evaluation.evaluator_version_id)
            .where(EvaluatorVersion.evaluator_id == evaluator.id, Evaluation.status == "scored")
            .group_by(Evaluation.evaluator_version_id)
        )
    }
    implementation = REGISTRY.get(evaluator.type)
    bins = [0] * 10
    scores = ctx.db.scalars(
        select(Evaluation.score)
        .join(EvaluatorVersion, EvaluatorVersion.id == Evaluation.evaluator_version_id)
        .where(EvaluatorVersion.evaluator_id == evaluator.id, Evaluation.score.is_not(None))
    )
    for score in scores:
        bins[min(9, int((score or 0) * 10))] += 1
    return row(
        evaluator,
        nature=implementation.nature if implementation else "unavailable",
        versions=[
            row(v, current=v.id == evaluator.current_version_id, usage=usage.get(v.id, {"count": 0, "mean": None}))
            for v in versions
        ],
        distribution=[{"from": i / 10, "to": (i + 1) / 10, "count": n} for i, n in enumerate(bins)],
    )


@router.get("/evaluators/{evaluator_id}/validation")
def validation(evaluator_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    """Agreement with people, repeatability, self-judging and change between versions."""
    return validate_evaluator(ctx.db, owned(ctx.db, Evaluator, evaluator_id, ctx.pid, "Evaluator"))


@router.patch("/evaluators/{evaluator_id}")
def update(
    evaluator_id: str, body: EvaluatorPatch, ctx: ProjectContext = Depends(project_access("evaluator.write"))
) -> dict[str, Any]:
    evaluator = owned(ctx.db, Evaluator, evaluator_id, ctx.pid, "Evaluator")
    changes = body.model_dump(exclude_none=True)
    if changes.get("name", evaluator.name) != evaluator.name:
        clash = select(Evaluator).where(Evaluator.project_id == ctx.pid, Evaluator.name == changes["name"])
        if ctx.db.scalar(clash):
            raise conflict(f"An evaluator called '{changes['name']}' already exists")
    for key, value in changes.items():
        setattr(evaluator, key, value)
    ctx.audit("evaluator.updated", evaluator.name, fields=sorted(changes))
    ctx.db.commit()
    return row(evaluator)


@router.post("/evaluators/{evaluator_id}/versions", status_code=201)
def new_version(
    evaluator_id: str, body: VersionIn, ctx: ProjectContext = Depends(project_access("evaluator.write"))
) -> dict[str, Any]:
    evaluator = owned(ctx.db, Evaluator, evaluator_id, ctx.pid, "Evaluator")
    config = _validated(ctx, evaluator.type, body.config)
    current = ctx.db.get(EvaluatorVersion, evaluator.current_version_id or "")
    if current and current.config == config and current.threshold == body.threshold:
        raise conflict("Nothing changed compared with the current version")
    last = ctx.db.scalar(select(func.max(EvaluatorVersion.number)).where(EvaluatorVersion.evaluator_id == evaluator.id))
    version = EvaluatorVersion(
        evaluator_id=evaluator.id,
        number=(last or 0) + 1,
        config=config,
        threshold=body.threshold,
        note=body.note,
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.db.flush()
    evaluator.current_version_id = version.id
    ctx.audit("evaluator.version_created", evaluator.name, version=version.number)
    ctx.db.commit()
    return row(version)


@router.post("/evaluators/{evaluator_id}/versions/{version_id}/activate")
def activate(
    evaluator_id: str, version_id: str, ctx: ProjectContext = Depends(project_access("evaluator.write"))
) -> dict[str, Any]:
    evaluator = owned(ctx.db, Evaluator, evaluator_id, ctx.pid, "Evaluator")
    version = ctx.db.get(EvaluatorVersion, version_id)
    if version is None or version.evaluator_id != evaluator.id:
        raise not_found("Evaluator version")
    evaluator.current_version_id = version.id
    ctx.audit("evaluator.version_activated", evaluator.name, version=version.number)
    ctx.db.commit()
    return row(evaluator)
