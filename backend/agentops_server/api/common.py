"""Small helpers shared by the routers."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from ..db import Base, utcnow
from ..errors import bad_request, not_found

T = TypeVar("T", bound=Base)

# Never serialised, whatever the caller asks for.
_PRIVATE = {"password_hash", "token_hash", "key_hash", "secret_encrypted", "state"}


class Body(BaseModel):
    """Base for request bodies: unknown fields are rejected, so typos surface instead of being ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def row(obj: Base, *exclude: str, **extra: Any) -> dict[str, Any]:
    columns = inspect(type(obj)).columns.keys()
    data = {c: getattr(obj, c) for c in columns if c not in _PRIVATE and c not in exclude}
    return {**data, **extra}


def owned(db: Session, model: type[T], object_id: str | None, project_id: str, label: str) -> T:
    """Load an object only if it belongs to this project. Anything else looks like it does not exist."""
    obj = db.get(model, object_id) if object_id else None
    if obj is None or getattr(obj, "project_id", None) != project_id:
        raise not_found(label)
    return obj


def date_range(start: datetime | None, end: datetime | None, days: int = 7) -> tuple[datetime, datetime]:
    finish = end or utcnow()
    begin = start or finish - timedelta(days=days)
    if begin.tzinfo is None or finish.tzinfo is None:
        raise bad_request("Dates need a time zone, for example 2026-01-31T00:00:00Z")
    if begin >= finish:
        raise bad_request("The start date must be before the end date")
    if finish - begin > timedelta(days=400):
        raise bad_request("Choose a range of at most 400 days")
    return begin, finish
