"""Datasets, immutable versions, test cases, import, validation and export."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import Field
from sqlalchemy import func, select

from .. import datasets, demo
from ..context import ProjectContext, project_access
from ..errors import AppError, conflict, not_found
from ..models import Benchmark, Dataset, DatasetVersion, ModelEvaluation, TestCase
from ..reports import csv_safe
from .common import Body, owned, row

router = APIRouter(prefix="/projects/{project_id}/datasets", tags=["datasets"])


class DatasetIn(Body):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=4000)
    kind: str = Field("evaluation", max_length=30)
    cases: list[dict[str, Any]] = Field(default_factory=list)


class DatasetPatch(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=4000)
    archived: bool | None = None


class VersionIn(Body):
    cases: list[dict[str, Any]]
    note: str = Field("", max_length=500)


class FileIn(Body):
    filename: str = Field(max_length=255)
    content: str
    note: str = Field("", max_length=500)
    append: bool = False


def _kind(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _require_valid(problems: list[dict[str, Any]]) -> None:
    errors = [p for p in problems if p["level"] == "error"]
    if errors:
        first = errors[0]
        raise AppError(422, "invalid_dataset", f"Row {first['row']}: {first['message']}", problems[:200])


def _cases(ctx: ProjectContext, version_id: str | None) -> list[TestCase]:
    return list(ctx.db.scalars(select(TestCase).where(TestCase.version_id == version_id).order_by(TestCase.position)))


def _plain(case: TestCase) -> dict[str, Any]:
    return row(case, "id", "version_id", "position")


@router.get("")
def list_datasets(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    out = []
    for dataset in ctx.db.scalars(select(Dataset).where(Dataset.project_id == ctx.pid).order_by(Dataset.created_at)):
        version = ctx.db.get(DatasetVersion, dataset.current_version_id) if dataset.current_version_id else None
        out.append(
            row(
                dataset,
                version=version.number if version else 0,
                case_count=version.case_count if version else 0,
                updated_at=version.created_at if version else dataset.created_at,
            )
        )
    names = {d["name"] for d in out}
    builtin = [
        {"key": k, "name": v["name"], "description": v["description"], "installed": v["name"] in names}
        for k, v in datasets.BUILTIN.items()
    ]
    return {"items": out, "builtin": builtin}


@router.post("", status_code=201)
def create(body: DatasetIn, ctx: ProjectContext = Depends(project_access("dataset.write"))) -> dict[str, Any]:
    if ctx.db.scalar(select(Dataset).where(Dataset.project_id == ctx.pid, Dataset.name == body.name)):
        raise conflict(f"A dataset called '{body.name}' already exists")
    cases, problems = datasets.validate_cases(body.cases)
    _require_valid(problems)
    dataset = Dataset(project_id=ctx.pid, name=body.name, description=body.description, kind=body.kind)
    ctx.db.add(dataset)
    ctx.db.flush()
    datasets.add_version(ctx.db, dataset, cases, origin="manual", note="Initial version", created_by=ctx.user.id)
    ctx.audit("dataset.created", dataset.name, cases=len(cases))
    ctx.db.commit()
    return row(dataset, problems=problems)


@router.post("/builtin/{key}", status_code=201)
def install(key: str, ctx: ProjectContext = Depends(project_access("dataset.write"))) -> dict[str, Any]:
    if key not in datasets.BUILTIN:
        raise not_found("Built-in dataset")
    name = datasets.BUILTIN[key]["name"]
    if ctx.db.scalar(select(Dataset).where(Dataset.project_id == ctx.pid, Dataset.name == name)):
        raise conflict(f"'{name}' is already installed")
    dataset = demo.install_dataset(ctx.db, ctx.project, key, ctx.user.id)
    ctx.audit("dataset.created", dataset.name, builtin=key)
    ctx.db.commit()
    return row(dataset)


@router.post("/validate")
def validate(body: FileIn, ctx: ProjectContext = Depends(project_access("dataset.write"))) -> dict[str, Any]:
    """Check a file without storing anything."""
    rows, problems = datasets.parse_file(body.content, _kind(body.filename))
    cases, more = datasets.validate_cases(rows)
    problems += more
    return {
        "ok": bool(cases) and not any(p["level"] == "error" for p in problems),
        "rows": len(rows),
        "problems": problems[:200],
        "problem_count": len(problems),
        "preview": cases[:5],
    }


@router.get("/{dataset_id}")
def detail(dataset_id: str, version_id: str = "", ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    versions = list(
        ctx.db.scalars(
            select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id).order_by(DatasetVersion.number.desc())
        )
    )
    chosen = next((v for v in versions if v.id == (version_id or dataset.current_version_id)), None)
    if version_id and chosen is None:
        raise not_found("Dataset version")
    usage = {
        v: n
        for v, n in ctx.db.execute(
            select(Benchmark.dataset_version_id, func.count())
            .where(Benchmark.dataset_version_id.in_([v.id for v in versions]))
            .group_by(Benchmark.dataset_version_id)
        )
    }
    cases = _cases(ctx, chosen.id if chosen else None)
    return row(
        dataset,
        versions=[row(v, benchmarks=usage.get(v.id, 0), current=v.id == dataset.current_version_id) for v in versions],
        version=row(chosen) if chosen else None,
        cases=[row(c) for c in cases],
        problems=datasets.validate_cases([_plain(c) for c in cases])[1],
    )


@router.patch("/{dataset_id}")
def update(
    dataset_id: str, body: DatasetPatch, ctx: ProjectContext = Depends(project_access("dataset.write"))
) -> dict[str, Any]:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    changes = body.model_dump(exclude_none=True)
    if changes.get("name", dataset.name) != dataset.name:
        clash = select(Dataset).where(Dataset.project_id == ctx.pid, Dataset.name == changes["name"])
        if ctx.db.scalar(clash):
            raise conflict(f"A dataset called '{changes['name']}' already exists")
    for key, value in changes.items():
        setattr(dataset, key, value)
    ctx.audit("dataset.updated", dataset.name, fields=sorted(changes))
    ctx.db.commit()
    return row(dataset)


@router.post("/{dataset_id}/versions", status_code=201)
def new_version(
    dataset_id: str, body: VersionIn, ctx: ProjectContext = Depends(project_access("dataset.write"))
) -> dict[str, Any]:
    """Save edited cases as a new version. Earlier versions stay exactly as they were."""
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    cases, problems = datasets.validate_cases(body.cases)
    _require_valid(problems)
    version = datasets.add_version(ctx.db, dataset, cases, origin="manual", note=body.note, created_by=ctx.user.id)
    ctx.audit("dataset.version_created", dataset.name, version=version.number, cases=len(cases))
    ctx.db.commit()
    return row(version, problems=problems)


@router.post("/{dataset_id}/import", status_code=201)
def import_file(
    dataset_id: str, body: FileIn, ctx: ProjectContext = Depends(project_access("dataset.write"))
) -> dict[str, Any]:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    kind = _kind(body.filename)
    rows, problems = datasets.parse_file(body.content, kind)
    _require_valid(problems)
    if body.append:
        rows = [_plain(c) for c in _cases(ctx, dataset.current_version_id)] + rows
    cases, more = datasets.validate_cases(rows)
    _require_valid(more)
    if not cases:
        raise AppError(422, "invalid_dataset", "The file has no test cases")
    version = datasets.add_version(
        ctx.db,
        dataset,
        cases,
        origin=kind,
        note=body.note or f"Imported from {body.filename}",
        created_by=ctx.user.id,
    )
    ctx.audit("dataset.imported", dataset.name, version=version.number, cases=len(cases))
    ctx.db.commit()
    return row(version, problems=problems + more)


@router.get("/{dataset_id}/export")
def export(
    dataset_id: str,
    format: str = "jsonl",
    version_id: str = "",
    ctx: ProjectContext = Depends(project_access("data.export")),
) -> Response:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    version = ctx.db.get(DatasetVersion, version_id or dataset.current_version_id or "")
    if version is None or version.dataset_id != dataset.id:
        raise not_found("Dataset version")
    cases = [_plain(c) for c in _cases(ctx, version.id)]
    if format == "csv":
        buffer = io.StringIO()
        fields = ["key", "input", "expected", "category", "tags", "criteria", "variables"]
        writer = csv.DictWriter(buffer, fields)
        writer.writeheader()
        for case in cases:
            expected = case["expected"]
            writer.writerow(
                {
                    "key": csv_safe(case["key"]),
                    "input": csv_safe(case["input"]),
                    "expected": csv_safe(expected) if isinstance(expected, str) else json.dumps(expected),
                    "category": csv_safe(case["category"]),
                    "tags": csv_safe(";".join(case["tags"])),
                    "criteria": json.dumps(case["criteria"]) if case["criteria"] else "",
                    "variables": json.dumps(case["variables"]) if case["variables"] else "",
                }
            )
        return Response(buffer.getvalue(), media_type="text/csv")
    text = "\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n"
    return Response(text, media_type="application/x-ndjson")


@router.delete("/{dataset_id}")
def delete(dataset_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, bool]:
    dataset = owned(ctx.db, Dataset, dataset_id, ctx.pid, "Dataset")
    for model, what in ((Benchmark, "benchmarks"), (ModelEvaluation, "model evaluations")):
        used = ctx.db.scalar(
            select(func.count())
            .select_from(model)
            .join(DatasetVersion, DatasetVersion.id == model.dataset_version_id)
            .where(DatasetVersion.dataset_id == dataset.id)
        )
        if used:
            raise conflict(f"{used} {what} use this dataset. Archive it instead, so their results stay reproducible.")
    ctx.db.delete(dataset)
    ctx.audit("dataset.deleted", dataset.name)
    ctx.db.commit()
    return {"ok": True}
