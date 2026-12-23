"""Single runs: create, execute in the background, and resume after an approval."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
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


def execute_run(run_id: str) -> None:
    with session_scope() as db:
        run = db.get(Run, run_id)
        if run is None or run.status != "queued":
            return
        run.status = "running"
        db.commit()
        Runtime(db, run, RunOptions()).execute()
        _after(db, run)


def resume_run(run_id: str) -> None:
    with session_scope() as db:
        run = db.get(Run, run_id)
        if run is None or run.status != "awaiting_approval":
            return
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


def expire_approvals(db: Session, project_id: str | None = None) -> None:
    """Close overdue requests, commit, and let the waiting runs continue without the action."""
    query = select(Approval).where(Approval.status == "pending", Approval.expires_at <= utcnow())
    if project_id:
        query = query.where(Approval.project_id == project_id)
    waiting = []
    for approval in db.scalars(query):
        approval.status, approval.decided_at = "expired", utcnow()
        approval.decision_note = "No decision was made in time"
        if approval.run_id:
            waiting.append(approval.run_id)
    db.commit()
    for run_id in waiting:
        submit(resume_run, run_id)
