"""Runs, traces, evaluations on runs, human review and deletion."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from .. import stats
from ..context import ProjectContext, project_access
from ..db import utcnow
from ..engine.finalize import evaluate_run, record_failures, set_outcome
from ..engine.runs import claim_run, close_approval
from ..errors import bad_request, conflict
from ..models import (
    Agent,
    AgentVersion,
    Approval,
    Benchmark,
    Evaluation,
    Evaluator,
    EvaluatorVersion,
    Failure,
    HumanReview,
    Run,
    Span,
    SpanEvent,
    TestCase,
    User,
)
from ..redaction import sanitize_payload
from ..reliability import TAXONOMY
from .common import Body, owned, row

router = APIRouter(prefix="/projects/{project_id}", tags=["runs"])
SUMMARY_SKIP = ("input", "output", "meta")


@router.get("/taxonomy")
def taxonomy(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, str]]:
    return [{"key": k, **v} for k, v in TAXONOMY.items()]


@router.get("/runs")
def list_runs(
    status: str = "",
    outcome: str = "",
    agent_id: str = "",
    model: str = "",
    source: str = "",
    failure: str = "",
    benchmark_id: str = "",
    tool: str = "",
    q: str = Query("", max_length=200),
    start: datetime | None = None,
    end: datetime | None = None,
    sort: Literal["newest", "slowest", "costliest"] = "newest",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    ctx: ProjectContext = Depends(project_access()),
) -> dict[str, Any]:
    query = select(Run, Agent.name).join(Agent, Agent.id == Run.agent_id).where(Run.project_id == ctx.pid)
    for column, value in (
        (Run.status, status),
        (Run.outcome, outcome),
        (Run.agent_id, agent_id),
        (Run.model, model),
        (Run.source, source),
        (Run.primary_failure, failure),
        (Run.benchmark_id, benchmark_id),
    ):
        if value:
            query = query.where(column == value)
    if start:
        query = query.where(Run.started_at >= start)
    if end:
        query = query.where(Run.started_at < end)
    if tool:
        query = query.where(
            Run.id.in_(select(Span.run_id).where(Span.project_id == ctx.pid, Span.kind == "tool", Span.name == tool))
        )
    if q:
        needle = q.lstrip("#")
        matches = [
            cast(Run.input, String).icontains(needle, autoescape=True),
            cast(Run.output, String).icontains(needle, autoescape=True),
            Run.error_message.icontains(needle, autoescape=True),
            Run.case_key.icontains(needle, autoescape=True),
            Run.id == needle,
        ]
        if needle.isdigit():
            matches.append(Run.number == int(needle))
        query = query.where(or_(*matches))
    total = ctx.db.scalar(select(func.count()).select_from(query.with_only_columns(Run.id).subquery()))
    order: tuple[Any, ...] = {
        "newest": (Run.started_at.desc(), Run.number.desc()),
        "slowest": (Run.duration_ms.desc().nulls_last(), Run.number.desc()),
        "costliest": (Run.cost_usd.desc().nulls_last(), Run.number.desc()),
    }[sort]
    rows = ctx.db.execute(query.order_by(*order).limit(limit).offset(offset))
    return {
        "total": total,
        "items": [
            row(
                r, *SUMMARY_SKIP, agent_name=name, preview=(r.input if isinstance(r.input, str) else str(r.input))[:160]
            )
            for r, name in rows
        ],
    }


@router.get("/runs/{run_id}")
def run_detail(run_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    db = ctx.db
    run = owned(db, Run, run_id, ctx.pid, "Run")
    agent = db.get(Agent, run.agent_id)
    version = db.get(AgentVersion, run.agent_version_id) if run.agent_version_id else None
    benchmark = db.get(Benchmark, run.benchmark_id) if run.benchmark_id else None
    case = db.get(TestCase, run.test_case_id) if run.test_case_id else None
    spans = db.scalars(select(Span).where(Span.run_id == run.id).order_by(Span.sequence, Span.started_at))
    events = db.scalars(select(SpanEvent).where(SpanEvent.run_id == run.id).order_by(SpanEvent.timestamp))
    evaluations = db.scalars(select(Evaluation).where(Evaluation.run_id == run.id).order_by(Evaluation.created_at))
    reviews = db.execute(
        select(HumanReview, User.name)
        .join(User, User.id == HumanReview.reviewer_id)
        .where(HumanReview.run_id == run.id)
        .order_by(HumanReview.created_at)
    )
    failures = db.scalars(select(Failure).where(Failure.run_id == run.id).order_by(Failure.is_primary.desc()))
    approvals = db.scalars(select(Approval).where(Approval.run_id == run.id).order_by(Approval.requested_at))
    return row(
        run,
        agent_name=agent.name if agent else "",
        agent_version=version.number if version else None,
        config=run.meta.get("config") or (version.config if version else None),
        benchmark_name=benchmark.name if benchmark else None,
        experiment_id=benchmark.experiment_id if benchmark else None,
        case=row(case) if case else None,
        spans=[row(s, "project_id", "run_id") for s in spans],
        events=[row(e, "run_id") for e in events],
        evaluations=[row(e) for e in evaluations],
        reviews=[row(r, reviewer=name) for r, name in reviews],
        failures=[row(f, "project_id") for f in failures],
        approvals=[row(a) for a in approvals],
    )


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    run = owned(ctx.db, Run, run_id, ctx.pid, "Run")
    if run.status not in {"queued", "awaiting_approval"} or not claim_run(
        ctx.db, run.id, run.status, status="cancelled", ended_at=utcnow(), state=None
    ):
        raise conflict("Only queued runs and runs waiting for approval can be cancelled")
    ctx.db.refresh(run)
    pending = select(Approval).where(Approval.run_id == run.id, Approval.status == "pending")
    for approval in ctx.db.scalars(pending).all():
        close_approval(ctx.db, approval.id, status="expired", decision_note="The run was cancelled")
    ctx.audit("run.cancelled", f"#{run.number}")
    ctx.db.commit()
    return row(run, *SUMMARY_SKIP)


@router.post("/runs/{run_id}/pin")
def pin(run_id: str, ctx: ProjectContext = Depends(project_access("review.write"))) -> dict[str, bool]:
    run = owned(ctx.db, Run, run_id, ctx.pid, "Run")
    run.pinned = not run.pinned
    ctx.db.commit()
    return {"pinned": run.pinned}


@router.delete("/runs/{run_id}")
def delete_run(run_id: str, ctx: ProjectContext = Depends(project_access("data.delete"))) -> dict[str, bool]:
    run = owned(ctx.db, Run, run_id, ctx.pid, "Run")
    if run.benchmark_id:
        raise conflict("This run belongs to a benchmark. Deleting it would change stored results.")
    ctx.db.delete(run)
    ctx.audit("run.deleted", f"#{run.number}")
    ctx.db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- evaluation of one run


class EvaluateIn(Body):
    evaluator_version_id: str
    repeats: int = Field(1, ge=1, le=20)


@router.post("/runs/{run_id}/evaluate")
def evaluate(
    run_id: str, body: EvaluateIn, ctx: ProjectContext = Depends(project_access("run.execute"))
) -> dict[str, Any]:
    run = owned(ctx.db, Run, run_id, ctx.pid, "Run")
    if run.status not in {"completed", "failed"}:
        raise conflict("Wait until the run has ended")
    version = ctx.db.get(EvaluatorVersion, body.evaluator_version_id)
    evaluator = owned(ctx.db, Evaluator, version.evaluator_id if version else None, ctx.pid, "Evaluator")
    assert version is not None
    first = ctx.db.scalar(
        select(func.max(Evaluation.repeat)).where(
            Evaluation.run_id == run.id, Evaluation.evaluator_version_id == version.id
        )
    )
    begin = 0 if first is None else first + 1
    records = [evaluate_run(ctx.db, run, version, begin + i) for i in range(body.repeats)]
    ctx.db.flush()
    if records[0].nature == "objective":
        set_outcome(ctx.db, run)
        record_failures(ctx.db, run)
    ctx.db.commit()
    scores = [r.score for r in records if r.score is not None]
    return {
        "evaluator": evaluator.name,
        "evaluations": [row(r) for r in records],
        "summary": {
            "count": len(scores),
            "mean": stats.mean(scores),
            "stdev": stats.stdev(scores),
            "min": min(scores, default=None),
            "max": max(scores, default=None),
        },
        "outcome": run.outcome,
    }


class ReviewIn(Body):
    evaluation_id: str | None = None
    score: float | None = Field(None, ge=0, le=1)
    passed: bool | None = None
    decision: Literal["accept", "reject", "none"] = "none"
    error_labels: list[str] = Field(default_factory=list, max_length=12)
    comment: str = Field("", max_length=4000)


@router.post("/runs/{run_id}/reviews", status_code=201)
def review(
    run_id: str, body: ReviewIn, ctx: ProjectContext = Depends(project_access("review.write"))
) -> dict[str, Any]:
    run = owned(ctx.db, Run, run_id, ctx.pid, "Run")
    unknown = set(body.error_labels) - set(TAXONOMY)
    if unknown:
        raise bad_request(f"Unknown error label: {', '.join(sorted(unknown))}")
    if body.evaluation_id:
        evaluation = ctx.db.get(Evaluation, body.evaluation_id)
        if evaluation is None or evaluation.run_id != run.id:
            raise bad_request("That evaluation belongs to a different run")
    if body.decision != "none" and not body.evaluation_id:
        raise bad_request("Choose the evaluation you are accepting or rejecting")
    if body.passed is None and body.score is None and body.decision == "none" and not body.comment:
        raise bad_request("Add a verdict, a score, a decision or a comment")
    record = HumanReview(
        run_id=run.id,
        reviewer_id=ctx.user.id,
        **{**body.model_dump(), "comment": sanitize_payload(body.comment, ctx.project.settings) or ""},
    )
    if not isinstance(record.comment, str):
        record.comment = ""
    ctx.db.add(record)
    ctx.audit("review.added", f"run #{run.number}", decision=body.decision)
    ctx.db.commit()
    return row(record, reviewer=ctx.user.name)


def agreement(db: Session, project_id: str) -> dict[str, Any]:
    """How often human verdicts match automated ones, per evaluator, with the disagreements listed."""
    query = (
        select(HumanReview, Run.number, User.name)
        .join(Run, Run.id == HumanReview.run_id)
        .join(User, User.id == HumanReview.reviewer_id)
        .where(Run.project_id == project_id)
        .order_by(HumanReview.created_at.desc())
    )
    latest: dict[tuple[str, str], tuple[HumanReview, int, str]] = {}
    for item in db.execute(query):
        latest.setdefault((item[0].run_id, item[0].reviewer_id), (item[0], item[1], item[2]))
    pairs: dict[str, list[tuple[bool, bool]]] = defaultdict(list)
    natures: dict[str, str] = {}
    conflicts = []
    for human, number, name in latest.values():
        evaluations = db.scalars(
            select(Evaluation)
            .where(Evaluation.run_id == human.run_id, Evaluation.status == "scored")
            .order_by(Evaluation.repeat)
        )
        seen = set()
        for e in evaluations:
            verdict = human.passed
            if human.evaluation_id == e.id and human.decision != "none":
                verdict = e.passed if human.decision == "accept" else not e.passed
            if verdict is None or e.passed is None or e.evaluator_name in seen:
                continue
            seen.add(e.evaluator_name)
            pairs[e.evaluator_name].append((verdict, e.passed))
            natures[e.evaluator_name] = e.nature
            if verdict != e.passed:
                conflicts.append(
                    {
                        "run_id": human.run_id,
                        "number": number,
                        "reviewer": name,
                        "evaluator": e.evaluator_name,
                        "human": verdict,
                        "automated": e.passed,
                        "comment": human.comment,
                        "created_at": human.created_at,
                    }
                )
    return {
        "reviews": len(latest),
        "evaluators": [
            {
                "evaluator": name,
                "nature": natures[name],
                "pairs": len(p),
                "agreement": sum(a == b for a, b in p) / len(p),
                "kappa": stats.cohen_kappa(p),
            }
            for name, p in sorted(pairs.items())
        ],
        "disagreements": conflicts[:50],
    }


@router.get("/reviews/agreement")
def review_agreement(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    return agreement(ctx.db, ctx.pid)


@router.get("/reviews/queue")
def review_queue(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    """Runs worth a human look: evaluators disagree with each other, or a run failed for no known reason."""
    reviewed = select(HumanReview.run_id)
    judged = (
        select(Run, Agent.name, Evaluation.evaluator_name, Evaluation.score)
        .join(Agent, Agent.id == Run.agent_id)
        .join(Evaluation, Evaluation.run_id == Run.id)
        .where(
            Run.project_id == ctx.pid,
            Run.id.not_in(reviewed),
            Evaluation.nature == "subjective",
            Evaluation.status == "scored",
            or_(
                (Run.outcome == "pass") & Evaluation.passed.is_(False),
                (Run.outcome == "fail") & Evaluation.passed.is_(True),
            ),
        )
        .order_by(Run.started_at.desc())
        .limit(25)
    )
    out = {
        r.id: row(
            r,
            *SUMMARY_SKIP,
            agent_name=name,
            preview=str(r.input)[:160],
            reason=f"{judge} scored {score:.2f}, but objective checks say {r.outcome}",
        )  # fmt: skip
        for r, name, judge, score in ctx.db.execute(judged)
    }
    unexplained = (
        select(Run, Agent.name)
        .join(Agent, Agent.id == Run.agent_id)
        .where(Run.project_id == ctx.pid, Run.primary_failure == "unclassified", Run.id.not_in(reviewed))
        .order_by(Run.started_at.desc())
        .limit(10)
    )
    for r, name in ctx.db.execute(unexplained):
        out.setdefault(
            r.id,
            row(r, *SUMMARY_SKIP, agent_name=name, preview=str(r.input)[:160], reason="Failed for no known reason"),
        )
    return list(out.values())
