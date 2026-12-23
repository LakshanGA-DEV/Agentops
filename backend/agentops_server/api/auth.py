"""Accounts and sessions."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import SESSION_COOKIE, audit, client_ip, current_user, membership_for
from ..db import get_db, utcnow
from ..errors import AppError, bad_request, conflict, not_found
from ..models import AuthSession, Invitation, Membership, Project, User, Workspace
from ..security import hash_password, hash_token, limiter, new_token, verify_password
from .common import Body, row

router = APIRouter(prefix="/auth", tags=["auth"])
EMAIL = r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$"


def check_password(value: str) -> str:
    if len(set(value)) < 5:
        raise ValueError("choose a less repetitive password")
    return value


class SignUp(Body):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=EMAIL, max_length=254)
    password: str = Field(min_length=10, max_length=200)
    invitation: str | None = None
    _password = field_validator("password")(check_password)


class SignIn(Body):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class ChangePassword(Body):
    current: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)
    _password = field_validator("new")(check_password)


class Preferences(Body):
    name: str | None = Field(None, min_length=1, max_length=120)
    theme: str | None = Field(None, pattern="^(neon|dim)$")
    motion: str | None = Field(None, pattern="^(system|full|reduced)$")
    density: str | None = Field(None, pattern="^(compact|comfortable)$")


def start_session(db: Session, request: Request, response: Response, user: User) -> None:
    settings = get_settings()
    token = new_token()
    now = utcnow()
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            user_agent=request.headers.get("user-agent", "")[:255],
            expires_at=now + timedelta(hours=settings.session_hours),
        )
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.use_secure_cookie,
        samesite="lax",
        path="/",
    )


def pending_invitation(db: Session, token: str) -> Invitation:
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if invitation is None or invitation.status != "pending" or invitation.expires_at <= utcnow():
        raise AppError(404, "invitation_invalid", "This invitation has expired, was revoked or was already used")
    return invitation


def accept_invitation(db: Session, invitation: Invitation, user: User) -> None:
    if invitation.email != user.email:
        raise AppError(403, "wrong_account", f"This invitation is for {invitation.email}")
    existing = db.scalar(
        select(Membership).where(Membership.workspace_id == invitation.workspace_id, Membership.user_id == user.id)
    )
    if existing:
        raise conflict("You are already a member of this workspace")
    db.add(
        Membership(
            workspace_id=invitation.workspace_id,
            user_id=user.id,
            role=invitation.role,
            project_ids=invitation.project_ids,
        )
    )
    invitation.status = "accepted"
    audit(db, invitation.workspace_id, user, "member.joined", user.email, role=invitation.role)


def me_payload(db: Session, user: User) -> dict[str, Any]:
    memberships = db.execute(
        select(Membership, Workspace)
        .join(Workspace, Workspace.id == Membership.workspace_id)
        .where(Membership.user_id == user.id, Membership.status == "active")
        .order_by(Workspace.created_at)
    ).all()
    workspaces = []
    for member, workspace in memberships:
        projects = db.scalars(select(Project).where(Project.workspace_id == workspace.id).order_by(Project.created_at))
        workspaces.append(
            {
                **row(workspace),
                "role": member.role,
                "projects": [row(p) for p in projects if member.project_ids is None or p.id in member.project_ids],
            }
        )
    return {"user": row(user), "workspaces": workspaces}


@router.post("/signup", status_code=201)
def signup(body: SignUp, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    limiter.check(f"signup:{client_ip(request)}", get_settings().login_rate_per_minute)
    invitation = pending_invitation(db, body.invitation) if body.invitation else None
    if not get_settings().allow_signup and invitation is None:
        raise AppError(403, "signup_closed", "New accounts need an invitation on this server")
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise conflict("An account with this email already exists. Sign in instead.")
    user = User(name=body.name, email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    if invitation:
        accept_invitation(db, invitation, user)
    start_session(db, request, response, user)
    db.commit()
    return me_payload(db, user)


@router.post("/login")
def login(body: SignIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = body.email.strip().lower()
    limit = get_settings().login_rate_per_minute
    limiter.check(f"login:{email}", limit)
    limiter.check(f"login-ip:{client_ip(request)}", limit * 5)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None) or user is None:
        raise AppError(401, "bad_credentials", "The email or password is not correct")
    start_session(db, request, response, user)
    db.commit()
    return me_payload(db, user)


@router.post("/logout")
def logout(
    request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict[str, bool]:
    db.execute(delete(AuthSession).where(AuthSession.id == request.state.session_id))
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    return me_payload(db, user)


@router.patch("/me")
def update_me(body: Preferences, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    if "name" in changes:
        user.name = changes.pop("name")
    user.preferences = {**user.preferences, **changes}
    db.commit()
    return row(user)


@router.post("/password")
def change_password(
    body: ChangePassword, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict[str, bool]:
    limiter.check(f"login:{user.email}", get_settings().login_rate_per_minute)
    if not verify_password(body.current, user.password_hash):
        raise bad_request("Your current password is not correct")
    user.password_hash = hash_password(body.new)
    # A changed password ends every other session.
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != request.state.session_id))
    db.commit()
    return {"ok": True}


@router.get("/sessions")
def sessions(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[Any]:
    rows = db.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.expires_at > utcnow())
        .order_by(AuthSession.last_seen_at.desc())
    )
    return [row(s, "user_id", current=s.id == request.state.session_id) for s in rows]


@router.delete("/sessions/{session_id}")
def end_session(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, bool]:
    session = db.get(AuthSession, session_id)
    if session is None or session.user_id != user.id:
        raise not_found("Session")
    db.delete(session)
    db.commit()
    return {"ok": True}


class Token(Body):
    token: str = Field(min_length=10, max_length=200)


@router.post("/invitations/preview")
def preview_invitation(body: Token, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    limiter.check(f"invite:{client_ip(request)}", 30)
    invitation = pending_invitation(db, body.token)
    workspace = db.get(Workspace, invitation.workspace_id)
    return {"email": invitation.email, "role": invitation.role, "workspace": workspace.name if workspace else ""}


@router.post("/invitations/accept")
def accept(body: Token, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    invitation = pending_invitation(db, body.token)
    accept_invitation(db, invitation, user)
    db.commit()
    membership_for(db, invitation.workspace_id, user)
    return me_payload(db, user)
