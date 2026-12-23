"""Versioned event schema shared by the SDK and the ingestion API. Version 1.x only adds optional fields."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ID = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")]
SpanId = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_\-]+$")]
Kind = Literal["agent", "model", "tool", "step", "approval", "custom"]


class Data(BaseModel):
    model_config = ConfigDict(extra="ignore")  # newer SDKs may send fields this server does not know yet


class ErrorInfo(Data):
    type: str = Field("error", max_length=60)
    message: str = Field("", max_length=10_000)


MAX_TOKENS = 1_000_000_000  # one span; anything larger is a mistake and would overflow a database integer


class Usage(Data):
    input_tokens: int | None = Field(None, ge=0, le=MAX_TOKENS)
    output_tokens: int | None = Field(None, ge=0, le=MAX_TOKENS)


class RunStart(Data):
    agent: str = Field(min_length=1, max_length=120)
    framework: str = Field("custom", max_length=60)
    input: Any = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunEnd(Data):
    status: Literal["completed", "failed", "cancelled"] = "completed"
    output: Any = None
    error: ErrorInfo | None = None


class TraceStart(Data):
    name: str = Field("", max_length=200)


class SpanStart(Data):
    name: str = Field(min_length=1, max_length=200)
    kind: Kind = "custom"
    input: Any = None
    provider: str = Field("", max_length=40)
    model: str = Field("", max_length=120)
    attempt: int = Field(1, ge=1, le=1000)
    attributes: dict[str, Any] = Field(default_factory=dict)


class SpanEnd(Data):
    status: Literal["ok", "error"] = "ok"
    output: Any = None
    error: ErrorInfo | None = None
    usage: Usage | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class SpanNote(Data):
    name: str = Field(min_length=1, max_length=120)
    level: Literal["debug", "info", "warning", "error"] = "info"
    attributes: dict[str, Any] = Field(default_factory=dict)


DATA_MODELS: dict[str, type[Data]] = {
    "run.start": RunStart,
    "run.end": RunEnd,
    "trace.start": TraceStart,
    "span.start": SpanStart,
    "span.end": SpanEnd,
    "span.event": SpanNote,
}
NEEDS_SPAN = {"span.start", "span.end"}


class Event(BaseModel):
    model_config = ConfigDict(extra="ignore")
    event_id: ID
    type: Literal["run.start", "run.end", "trace.start", "span.start", "span.end", "span.event"]
    timestamp: datetime
    run_id: ID
    trace_id: SpanId | None = None
    span_id: SpanId | None = None
    parent_span_id: SpanId | None = None
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("needs a time zone")
        try:
            return value.astimezone(UTC)
        except OverflowError as exc:
            raise ValueError("is outside the supported date range") from exc


class Batch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_version: str = Field(pattern=r"^\d+\.\d+$")
    sdk: dict[str, str] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(min_length=1, max_length=1000)


def json_schema() -> dict[str, Any]:
    """The published contract, generated from the models that enforce it."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "AgentOps event batch",
        "version": "1.0",
        "batch": Batch.model_json_schema(),
        "event": Event.model_json_schema(),
        "data": {name: model.model_json_schema() for name, model in DATA_MODELS.items()},
    }
