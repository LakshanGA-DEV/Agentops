"""Workspaces, members, invitations and audit history."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..context import audit, current_user, workspace_member
from ..db import get_db, utcnow
from ..errors import bad_request, conflict, forbidden, not_found
from ..models import AuditLog, Invitation, Membership, Project, User, Workspace
from ..permissions import ROLES, matrix
from ..security import hash_token, new_token
from .auth import EMAIL
from .common import Body, row

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
Role = Literal["owner", "admin", "researcher", "developer", "reviewer", "viewer"]


class WorkspaceIn(Body):
    name: str = Field(min_length=1, max_length=120)
    organization: dict[str, str] = Field(default_factory=dict)


class WorkspacePatch(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    organization: dict[str, str] | None = None
    settings: dict[str, Any] | None = None
    onboarding: dict[str, Any] | None = None


class Invite(Body):
    email: str = Field(pattern=EMAIL, max_length=254)
    role: Role = "viewer"
    project_ids: list[str] | None = None


class MemberPatch(Body):
    role: Role | None = None
    status: Literal["active", "suspended"] | None = None
    all_projects: bool | None = None
    project_ids: list[str] | None = None


@router.post("", status_code=201)
def create(body: WorkspaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    workspace = Workspace(name=body.name, organization=body.organization, onboarding={"step": "project"})
    db.add(workspace)
    db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    audit(db, workspace.id, user, "workspace.created", workspace.name)
    db.commit()
    return row(workspace, role="owner", projects=[])


@router.patch("/{workspace_id}")
def update(
    workspace_id: str,
    body: WorkspacePatch,
    member: Membership = Depends(workspace_member("settings.write")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    workspace = db.get(Workspace, workspace_id)
    assert workspace is not None
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(workspace, key, {**getattr(workspace, key), **value} if isinstance(value, dict) else value)
    if set(changes) - {"onboarding"}:
        audit(db, workspace_id, user, "workspace.updated", workspace.name, fields=sorted(changes))
    db.commit()
    return row(workspace, role=member.role)


@router.get("/{workspace_id}/permissions")
def permissions(member: Membership = Depends(workspace_member("project.read"))) -> dict[str, Any]:
    return {"roles": ROLES, "permissions": matrix(), "my_role": member.role}


@router.get("/{workspace_id}/members")
def members(
    workspace_id: str,
    member: Membership = Depends(workspace_member("project.read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == workspace_id)
        .order_by(Membership.created_at)
    )
    people = [row(m, name=u.name, email=u.email, is_me=m.id == member.id) for m, u in rows]
    invitations = []
    if member.role in {"owner", "admin"}:
        now = utcnow()
        query = select(Invitation).where(Invitation.workspace_id == workspace_id).order_by(Invitation.created_at.desc())
        for invitation in db.scalars(query):
            expired = invitation.status == "pending" and invitation.expires_at <= now
            invitations.append(row(invitation, status="expired" if expired else invitation.status))
    return {"members": people, "invitations": invitations}


def _check_projects(db: Session, workspace_id: str, project_ids: list[str] | None) -> None:
    if project_ids is None:
        return
    count = db.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.workspace_id == workspace_id, Project.id.in_(project_ids))
    )
    if count != len(set(project_ids)):
        raise bad_request("One of the selected projects is not in this workspace")


@router.post("/{workspace_id}/invitations", status_code=201)
def invite(
    workspace_id: str,
    body: Invite,
    member: Membership = Depends(workspace_member("member.manage")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.role == "owner" and member.role != "owner":
        raise forbidden("Only an owner can invite another owner")
    _within_reach(member, body.project_ids)
    _check_projects(db, workspace_id, body.project_ids)
    email = body.email.lower()
    already = db.scalar(
        select(Membership)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == workspace_id, User.email == email)
    )
    if already:
        raise conflict(f"{email} is already a member")
    for old in db.scalars(
        select(Invitation).where(
            Invitation.workspace_id == workspace_id, Invitation.email == email, Invitation.status == "pending"
        )
    ):
        old.status = "revoked"
    token = new_token()
    invitation = Invitation(
        workspace_id=workspace_id,
        email=email,
        role=body.role,
        project_ids=body.project_ids,
        token_hash=hash_token(token),
        invited_by=user.id,
        expires_at=utcnow() + timedelta(days=7),
    )
    db.add(invitation)
    audit(db, workspace_id, user, "member.invited", email, role=body.role)
    db.commit()
    # AgentOps does not send email. The link is shown once, for the inviter to pass on.
    return row(invitation, token=token)


@router.delete("/{workspace_id}/invitations/{invitation_id}")
def revoke(
    workspace_id: str,
    invitation_id: str,
    member: Membership = Depends(workspace_member("member.manage")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.workspace_id != workspace_id:
        raise not_found("Invitation")
    _within_reach(member, invitation.project_ids)
    if invitation.status == "pending":
        invitation.status = "revoked"
        audit(db, workspace_id, user, "member.invitation_revoked", invitation.email)
    db.commit()
    return {"ok": True}


def _within_reach(actor: Membership, project_ids: list[str] | None) -> None:
    """Someone limited to some projects may only hand out, or change, access to those projects."""
    if actor.project_ids is None:
        return
    if project_ids is None or not set(project_ids) <= set(actor.project_ids):
        raise forbidden("Your access is limited to some projects, so you cannot manage access beyond them")


def _target(db: Session, workspace_id: str, membership_id: str) -> tuple[Membership, User]:
    target = db.get(Membership, membership_id)
    person = db.get(User, target.user_id) if target else None
    if target is None or person is None or target.workspace_id != workspace_id:
        raise not_found("Member")
    return target, person


def _protect_owner(db: Session, actor: Membership, target: Membership) -> None:
    if target.role != "owner":
        return
    if actor.role != "owner":
        raise forbidden("Only an owner can change another owner")
    owners = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(
            Membership.workspace_id == target.workspace_id,
            Membership.role == "owner",
            Membership.status == "active",
        )
    )
    if owners == 1 and target.status == "active":
        raise conflict("A workspace needs at least one active owner. Make someone else an owner first.")


@router.patch("/{workspace_id}/members/{membership_id}")
def change_member(
    workspace_id: str,
    membership_id: str,
    body: MemberPatch,
    member: Membership = Depends(workspace_member("member.manage")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target, person = _target(db, workspace_id, membership_id)
    if target.role == "owner" and member.role != "owner":
        raise forbidden("Only an owner can change another owner")
    _within_reach(member, target.project_ids)
    if body.all_projects:
        _within_reach(member, None)
    elif body.project_ids is not None:
        _within_reach(member, body.project_ids)
    if (body.role and body.role != target.role) or (body.status and body.status != target.status):
        _protect_owner(db, member, target)
    if body.role == "owner" and member.role != "owner":
        raise forbidden("Only an owner can make someone an owner")
    if body.role:
        target.role = body.role
    if body.status:
        target.status = body.status
    if body.all_projects:
        target.project_ids = None
    elif body.project_ids is not None:
        _check_projects(db, workspace_id, body.project_ids)
        target.project_ids = body.project_ids
    audit(db, workspace_id, user, "member.updated", person.email, **body.model_dump(exclude_none=True))
    db.commit()
    return row(target, name=person.name, email=person.email)


@router.delete("/{workspace_id}/members/{membership_id}")
def remove_member(
    workspace_id: str,
    membership_id: str,
    member: Membership = Depends(workspace_member("member.manage")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    target, person = _target(db, workspace_id, membership_id)
    _within_reach(member, target.project_ids)
    _protect_owner(db, member, target)
    db.delete(target)
    audit(db, workspace_id, user, "member.removed", person.email)
    db.commit()
    return {"ok": True}


@router.get("/{workspace_id}/audit")
def audit_history(
    workspace_id: str,
    action: str = Query("", max_length=80),
    q: str = Query("", max_length=120),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    member: Membership = Depends(workspace_member("audit.read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    query = select(AuditLog).where(AuditLog.workspace_id == workspace_id)
    if member.project_ids is not None:
        query = query.where(AuditLog.project_id.is_(None) | AuditLog.project_id.in_(member.project_ids))
    if action:
        query = query.where(AuditLog.action.startswith(action, autoescape=True))
    if q:
        query = query.where(
            AuditLog.target.icontains(q, autoescape=True) | AuditLog.actor.icontains(q, autoescape=True)
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset))
    return {"total": total, "items": [row(r) for r in rows]}
