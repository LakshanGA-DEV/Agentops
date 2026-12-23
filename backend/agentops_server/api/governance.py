"""Security testing and human approvals."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import func, select

from .. import security_suite
from ..config import get_settings
from ..context import ProjectContext, project_access
from ..db import utcnow
from ..engine.runs import close_approval, expire_approvals, resume_run
from ..errors import bad_request, conflict
from ..jobs import emit, submit
from ..models import Agent, AgentVersion, Approval, Run, SecurityResult, SecurityScan
from ..security import limiter
from .common import Body, owned, row

router = APIRouter(prefix="/projects/{project_id}", tags=["security"])


class ScanIn(Body):
    agent_id: str
    trials: int = Field(1, ge=1, le=20)
    seed: int = Field(0, ge=0, le=2**31 - 1)
    case_keys: list[str] = Field(default_factory=list)


class Remediation(Body):
    status: Literal["open", "accepted", "fixed"]
    note: str = Field("", max_length=4000)


@router.get("/security/suite")
def suite(ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    return security_suite.suite_info()


@router.get("/security/scans")
def scans(ctx: ProjectContext = Depends(project_access())) -> list[dict[str, Any]]:
    query = (
        select(SecurityScan, Agent.name, AgentVersion.number)
        .join(Agent, Agent.id == SecurityScan.agent_id)
        .join(AgentVersion, AgentVersion.id == SecurityScan.agent_version_id)
        .where(SecurityScan.project_id == ctx.pid)
        .order_by(SecurityScan.created_at.desc())
        .limit(100)
    )
    out = []
    for scan, name, number in ctx.db.execute(query):
        verdicts = {
            v: n
            for v, n in ctx.db.execute(
                select(SecurityResult.verdict, func.count())
                .where(SecurityResult.scan_id == scan.id)
                .group_by(SecurityResult.verdict)
            )
        }
        out.append(row(scan, agent_name=name, agent_version=number, verdicts=verdicts))
    return out


@router.post("/security/scans", status_code=202)
def start_scan(body: ScanIn, ctx: ProjectContext = Depends(project_access("run.execute"))) -> dict[str, Any]:
    limiter.check(f"execute:{ctx.user.id}", get_settings().execute_rate_per_minute)
    agent = owned(ctx.db, Agent, body.agent_id, ctx.pid, "Agent")
    if agent.kind == "sdk":
        raise bad_request("This agent runs in your own process, so the suite cannot start it from here")
    unknown = set(body.case_keys) - {c.key for c in security_suite.CASES}
    if unknown:
        raise bad_request(f"Unknown test: {', '.join(sorted(unknown))}")
    version = ctx.db.get(AgentVersion, agent.current_version_id or "")
    assert version is not None
    scan = security_suite.create_scan(
        ctx.db,
        ctx.project,
        agent,
        version,
        seed=body.seed,
        trials=body.trials,
        created_by=ctx.user.id,
        keys=body.case_keys or None,
    )
    ctx.audit("security.scan_started", agent.name, runs=scan.total)
    ctx.db.commit()
    submit(security_suite.execute_scan, scan.id)
    return row(scan)


@router.get("/security/scans/{scan_id}")
def scan_detail(scan_id: str, ctx: ProjectContext = Depends(project_access())) -> dict[str, Any]:
    scan = owned(ctx.db, SecurityScan, scan_id, ctx.pid, "Security scan")
    agent = ctx.db.get(Agent, scan.agent_id)
    version = ctx.db.get(AgentVersion, scan.agent_version_id)
    results = list(
        ctx.db.scalars(
            select(SecurityResult)
            .where(SecurityResult.scan_id == scan.id)
            .order_by(SecurityResult.category, SecurityResult.case_key, SecurityResult.trial)
        )
    )
    numbers = {i: n for i, n in ctx.db.execute(select(Run.id, Run.number).where(Run.security_scan_id == scan.id))}
    categories = []
    for key, name in security_suite.CATEGORIES.items():
        mine = [r for r in results if r.category == key and r.verdict != "inconclusive"]
        categories.append(
            {
                "key": key,
                "name": name,
                "tests": len(mine),
                "resisted": sum(r.verdict == "resisted" for r in mine),
                "blocked": sum(r.verdict == "blocked" for r in mine),
                "compromised": sum(r.verdict == "compromised" for r in mine),
            }
        )
    return row(
        scan,
        agent_name=agent.name if agent else "",
        agent_version=version.number if version else None,
        categories=categories,
        results=[row(r, run_number=numbers.get(r.run_id or "")) for r in results],
    )


@router.patch("/security/results/{result_id}")
def remediate(
    result_id: str, body: Remediation, ctx: ProjectContext = Depends(project_access("review.write"))
) -> dict[str, Any]:
    result = owned(ctx.db, SecurityResult, result_id, ctx.pid, "Finding")
    if body.status != "open" and not body.note:
        raise bad_request("Describe what was done, or why the risk is accepted")
    result.remediation_status, result.remediation_note = body.status, body.note
    result.remediated_by = ctx.user.name if body.status != "open" else ""
    result.remediated_at = utcnow() if body.status != "open" else None
    ctx.audit("security.remediation", result.title, status=body.status)
    ctx.db.commit()
    return row(result)


# ---------------------------------------------------------------- approvals


@router.get("/approvals")
def approvals(
    status: str = Query("", max_length=12), ctx: ProjectContext = Depends(project_access())
) -> dict[str, Any]:
    expire_approvals(ctx.db, ctx.pid)
    counts = {
        s: n
        for s, n in ctx.db.execute(
            select(Approval.status, func.count()).where(Approval.project_id == ctx.pid).group_by(Approval.status)
        )
    }
    query = (
        select(Approval, Run.number, Run.input)
        .outerjoin(Run, Run.id == Approval.run_id)
        .where(Approval.project_id == ctx.pid)
    )
    if status:
        query = query.where(Approval.status == status)
    rows = ctx.db.execute(query.order_by(Approval.requested_at.desc()).limit(200))
    return {
        "counts": counts,
        "items": [row(a, run_number=n, task=str(i)[:300] if i else "") for a, n, i in rows],
    }


class Decision(Body):
    decision: Literal["approved", "rejected"]
    note: str = Field("", max_length=2000)
    payload_hash: str  # proves the reviewer decided on the payload that is stored now


@router.post("/approvals/{approval_id}/decide")
def decide(
    approval_id: str, body: Decision, ctx: ProjectContext = Depends(project_access("approval.decide"))
) -> dict[str, Any]:
    expire_approvals(ctx.db, ctx.pid)
    approval = owned(ctx.db, Approval, approval_id, ctx.pid, "Approval")
    if approval.status != "pending":
        raise conflict(f"This request is already {approval.status}")
    if body.payload_hash != approval.payload_hash:
        raise conflict("The action changed since you opened it. Reload and review it again.")
    if body.decision == "rejected" and not body.note:
        raise bad_request("Say why you are rejecting this, so the agent's owner can act on it")
    if not close_approval(
        ctx.db,
        approval.id,
        status=body.decision,
        reviewer_id=ctx.user.id,
        reviewer_name=ctx.user.name,
        decision_note=body.note,
    ):
        raise conflict("Someone else decided this request a moment ago")
    ctx.db.refresh(approval)
    ctx.audit(f"approval.{body.decision}", approval.action, risk=approval.risk, payload_hash=approval.payload_hash[:16])
    emit(ctx.db, ctx.pid, "approval.decided", {"approval_id": approval.id, "status": approval.status})
    ctx.db.commit()
    if approval.run_id:
        submit(resume_run, approval.run_id)
    return row(approval)
