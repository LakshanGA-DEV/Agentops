"""Single runs: create, execute in the background, and resume after an approval."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db import session_scope, utcnow
from ..errors import bad_request
from ..jobs import emit, notify, submit
from ..models import Agent, AgentVersion, Approval, Project, Run
from ..redaction import sanitize_payload
from .finalize import allocate_numbers, finalize_run
from .runtime import RunOptions, Runtime


def create_run(
    db: Session,
    project: Project,
    agent: Agent,
    version: AgentVersion,
    input: Any,
    *,
    seed: int = 0,
    config: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
    evaluator_version_ids: list[str] | None = None,
) -> Run:
    if agent.kind == "sdk":
        raise bad_request("This agent runs in your own process. Start it there, and its runs will appear here.")
    if agent.status != "active":
        raise bad_request("This agent is inactive. Activate it before running it.")
    run = Run(
        project_id=project.id,
        number=allocate_numbers(db, project.id, 1),
        agent_id=agent.id,
        agent_version_id=version.id,
        input=sanitize_payload(input, {"privacy": {**project.settings.get("privacy", {}), "capture_payloads": True}}),
        seed=seed,
        meta={
            **(meta or {}),
            "evaluators": evaluator_version_ids or [],
            **({"config": config} if config is not None else {}),
        },
    )
    db.add(run)
    db.flush()
    return run


def claim_run(db: Session, run_id: str, expected: str, **values: Any) -> bool:
    """Move a run out of a state in one statement, so of two callers at the same moment only one wins."""
    statement = update(Run).where(Run.id == run_id, Run.status == expected).values(**values)
    return bool(db.execute(statement).rowcount == 1)  # type: ignore[attr-defined]


def execute_run(run_id: str) -> None:
    with session_scope() as db:
        if not claim_run(db, run_id, "queued", status="running"):
            return
        db.commit()
        run = db.get(Run, run_id)
        assert run is not None
        Runtime(db, run, RunOptions()).execute()
        _after(db, run)


def resume_run(run_id: str) -> None:
    with session_scope() as db:
        if not claim_run(db, run_id, "awaiting_approval", status="running"):
            return
        db.commit()
        run = db.get(Run, run_id)
        assert run is not None
        Runtime(db, run, RunOptions()).resume()
        _after(db, run)


def _after(db: Session, run: Run) -> None:
    if run.status == "awaiting_approval":
        project = db.get(Project, run.project_id)
        approval = db.scalar(select(Approval).where(Approval.run_id == run.id, Approval.status == "pending").limit(1))
        assert project is not None and approval is not None
        announce_approval(db, project, approval)
        return
    finalize_run(db, run, run.meta.get("evaluators", []))


def announce_approval(db: Session, project: Project, approval: Approval) -> None:
    title = f"{approval.agent_name or 'An agent'} wants to use {approval.action} ({approval.risk} risk)"
    notify(db, project, "approval_requested", title, "/approvals")
    emit(
        db,
        project.id,
        "approval.requested",
        {"approval_id": approval.id, "action": approval.action, "risk": approval.risk, "run_id": approval.run_id},
    )


def close_approval(db: Session, approval_id: str, **values: Any) -> bool:
    """Decide a request only if it is still pending. False means someone else got there first."""
    statement = update(Approval).where(Approval.id == approval_id, Approval.status == "pending")
    result = db.execute(statement.values(decided_at=utcnow(), **values))
    return bool(result.rowcount == 1)  # type: ignore[attr-defined]


def expire_approvals(db: Session, project_id: str | None = None) -> None:
    """Close overdue requests, commit, and let the waiting runs continue without the action."""
    query = select(Approval).where(Approval.status == "pending", Approval.expires_at <= utcnow())
    if project_id:
        query = query.where(Approval.project_id == project_id)
    waiting = []
    for approval in db.scalars(query).all():
        claimed = close_approval(db, approval.id, status="expired", decision_note="No decision was made in time")
        if claimed and approval.run_id:
            waiting.append(approval.run_id)
    db.commit()
    for run_id in waiting:
        submit(resume_run, run_id)
