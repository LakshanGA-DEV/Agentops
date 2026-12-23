"""Request context: who is calling, and which project they may touch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db, utcnow
from .errors import AppError, forbidden, not_found
from .models import ApiKey, AuditLog, AuthSession, Membership, Project, User
from .permissions import role_can
from .security import hash_token, limiter

SESSION_COOKIE = "agentops_session"
CSRF_HEADER = "x-agentops-csrf"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AppError(401, "not_signed_in", "Sign in to continue")
    # A custom header cannot be sent cross-site without a CORS preflight, which is refused.
    if request.method in UNSAFE and request.headers.get(CSRF_HEADER) != "1":
        raise AppError(403, "csrf", "Missing request header X-AgentOps-CSRF")
    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.token_hash == hash_token(token))
    ).first()
    now = utcnow()
    if row is None or row[0].expires_at <= now:
        raise AppError(401, "not_signed_in", "Your session has ended. Sign in again.")
    session, user = row
    if now - session.last_seen_at > timedelta(minutes=5):
        session.last_seen_at = now
        db.commit()
    request.state.session_id = session.id
    return user


@dataclass
class ProjectContext:
    db: Session
    project: Project
    user: User
    role: str

    @property
    def pid(self) -> str:
        return self.project.id

    def require(self, permission: str) -> None:
        if not role_can(self.role, permission):
            raise forbidden()

    def audit(self, action: str, target: str = "", **details: Any) -> None:
        audit(self.db, self.project.workspace_id, self.user, action, target, self.project.id, **details)


def audit(
    db: Session,
    workspace_id: str,
    user: User | None,
    action: str,
    target: str = "",
    project_id: str | None = None,
    **details: Any,
) -> None:
    db.add(
        AuditLog(
            workspace_id=workspace_id,
            project_id=project_id,
            actor_id=user.id if user else "",
            actor=user.email if user else "system",
            action=action,
            target=target[:254],
            details=details,
        )
    )


def membership_for(db: Session, workspace_id: str, user: User) -> Membership:
    member = db.scalar(select(Membership).where(Membership.workspace_id == workspace_id, Membership.user_id == user.id))
    if member is None or member.status != "active":
        raise not_found("Workspace")  # do not reveal that it exists
    return member


def workspace_member(permission: str) -> Callable[..., Membership]:
    def dependency(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Membership:
        member = membership_for(db, workspace_id, user)
        if not role_can(member.role, permission):
            raise forbidden()
        return member

    return dependency


def project_access(permission: str = "project.read") -> Callable[..., ProjectContext]:
    """Dependency that loads a project only when the signed-in user may use it with this permission."""

    def dependency(
        project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
    ) -> ProjectContext:
        project = db.get(Project, project_id)
        if project is None:
            raise not_found("Project")
        member = db.scalar(
            select(Membership).where(Membership.workspace_id == project.workspace_id, Membership.user_id == user.id)
        )
        if (
            member is None
            or member.status != "active"
            or (member.project_ids is not None and project.id not in member.project_ids)
        ):
            raise not_found("Project")
        if not role_can(member.role, permission):
            raise forbidden()
        return ProjectContext(db, project, user, member.role)

    return dependency


@dataclass
class KeyContext:
    db: Session
    project: Project
    key: ApiKey


def api_key_access(scope: str) -> Callable[..., KeyContext]:
    def dependency(request: Request, db: Session = Depends(get_db)) -> KeyContext:
        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else request.headers.get("x-api-key", "")
        if not token:
            raise AppError(401, "missing_api_key", "Send your API key as 'Authorization: Bearer <key>'")
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(token)))
        if key is None or key.revoked_at is not None:
            limiter.check(f"badkey:{client_ip(request)}", 30)
            raise AppError(401, "invalid_api_key", "This API key is not valid or has been revoked")
        if scope not in key.scopes:
            raise AppError(403, "missing_scope", f"This API key does not have the '{scope}' scope")
        limiter.check(f"key:{key.id}", get_settings().ingest_rate_per_minute)
        db.execute(
            update(ApiKey)
            .where(ApiKey.id == key.id)
            .values(last_used_at=utcnow(), request_count=ApiKey.request_count + 1)
        )
        project = db.get(Project, key.project_id)
        assert project is not None
        return KeyContext(db, project, key)

    return dependency
