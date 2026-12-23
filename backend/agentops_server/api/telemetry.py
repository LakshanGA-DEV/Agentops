"""Endpoints for external agents. They authenticate with an API key, never with a browser session."""

from __future__ import annotations

import zlib
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from google.protobuf import json_format
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from pydantic import Field
from sqlalchemy import select, update

from .. import EVENT_SCHEMA_VERSION, events
from ..config import get_settings
from ..context import KeyContext, api_key_access
from ..db import utcnow
from ..engine.agent_config import digest
from ..engine.runs import announce_approval, expire_approvals
from ..errors import AppError, bad_request, not_found
from ..ingest import Result, ingest_events, ingest_otlp
from ..models import ApiKey, Approval, Run
from ..redaction import sanitize_payload
from .common import Body, row

router = APIRouter(tags=["telemetry"])


def _count(ctx: KeyContext, result: Result) -> None:
    ctx.db.execute(
        update(ApiKey).where(ApiKey.id == ctx.key.id).values(event_count=ApiKey.event_count + result.accepted)
    )
    ctx.db.commit()


@router.get("/ingest/schema")
def schema() -> dict[str, Any]:
    return events.json_schema()


@router.post("/ingest/events")
def ingest(batch: events.Batch, ctx: KeyContext = Depends(api_key_access("ingest"))) -> dict[str, Any]:
    """Accept a batch. Valid events are stored even when others in the batch are rejected."""
    if batch.schema_version.split(".")[0] != EVENT_SCHEMA_VERSION.split(".")[0]:
        raise AppError(
            400, "unsupported_schema", f"Schema {batch.schema_version} is not supported. Use {EVENT_SCHEMA_VERSION}."
        )
    result = ingest_events(ctx.db, ctx.project, batch.events)
    _count(ctx, result)
    return {"accepted": result.accepted, "rejected": result.rejected, "runs": result.runs}


def _decompress(body: bytes, limit: int) -> bytes:
    engine = zlib.decompressobj(wbits=31)
    try:
        data = engine.decompress(body, limit)
    except zlib.error as exc:
        raise bad_request("The gzip data is damaged") from exc
    if engine.unconsumed_tail:
        raise AppError(413, "too_large", "The uncompressed request is too large")
    if not engine.eof or engine.unused_data:
        raise bad_request("The gzip data is incomplete or has extra bytes")
    return data


async def otlp_message(request: Request) -> ExportTraceServiceRequest:
    body = await request.body()
    if request.headers.get("content-encoding", "").lower() == "gzip":
        body = _decompress(body, get_settings().max_body_bytes * 4)
    message = ExportTraceServiceRequest()
    try:
        if "json" in request.headers.get("content-type", ""):
            json_format.Parse(_hex_ids(body), message, ignore_unknown_fields=True)
        else:
            message.ParseFromString(body)
    except (DecodeError, json_format.ParseError, ValueError) as exc:
        raise bad_request("This is not a valid OTLP trace request") from exc
    return message


def _hex_ids(body: bytes) -> str:
    """OTLP/JSON writes IDs in hex, while protobuf's JSON format expects base64."""
    import base64
    import json

    def fix(node: Any) -> Any:
        if isinstance(node, dict):
            return {
                k: base64.b64encode(bytes.fromhex(v)).decode()
                if k in {"traceId", "spanId", "parentSpanId"} and isinstance(v, str)
                else fix(v)
                for k, v in node.items()
            }
        return [fix(v) for v in node] if isinstance(node, list) else node

    return json.dumps(fix(json.loads(body)))


@router.post("/otlp/v1/traces")
def otlp(
    request: Request,
    ctx: KeyContext = Depends(api_key_access("ingest")),  # listed first: no parsing for unknown callers
    message: ExportTraceServiceRequest = Depends(otlp_message),
) -> Response:
    """OpenTelemetry OTLP over HTTP, as protobuf or JSON."""
    result = ingest_otlp(ctx.db, ctx.project, message)
    _count(ctx, result)
    reply = ExportTraceServiceResponse()
    if "json" in request.headers.get("content-type", ""):
        return Response(json_format.MessageToJson(reply), media_type="application/json")
    return Response(reply.SerializeToString(), media_type="application/x-protobuf")


@router.get("/ingest/runs/{external_id}")
def read_run(external_id: str, ctx: KeyContext = Depends(api_key_access("read"))) -> dict[str, Any]:
    run = ctx.db.scalar(select(Run).where(Run.project_id == ctx.project.id, Run.external_id == external_id))
    if run is None:
        raise not_found("Run")
    ctx.db.commit()
    return row(run)


class ApprovalIn(Body):
    action: str = Field(min_length=1, max_length=160)
    payload: Any = None
    reason: str = Field("", max_length=2000)
    category: Literal["financial", "deletion", "communication", "permission", "sensitive", "custom", "other"] = "other"
    risk: Literal["low", "medium", "high", "critical"] = "medium"
    agent: str = Field("", max_length=120)
    run_id: str | None = Field(None, max_length=64)
    expires_in_s: int = Field(3600, ge=30, le=7 * 86400)


@router.post("/agent/approvals", status_code=201)
def request_approval(body: ApprovalIn, ctx: KeyContext = Depends(api_key_access("approvals"))) -> dict[str, Any]:
    """Ask a person to approve an action. The caller must wait for the decision before acting."""
    run = None
    if body.run_id:
        run = ctx.db.scalar(select(Run).where(Run.project_id == ctx.project.id, Run.external_id == body.run_id))
    now = utcnow()
    approval = Approval(
        project_id=ctx.project.id,
        run_id=run.id if run else None,
        agent_name=body.agent,
        action=body.action,
        action_category=body.category,
        risk=body.risk,
        reason=body.reason,
        payload=sanitize_payload(
            body.payload, {"privacy": {**ctx.project.settings.get("privacy", {}), "capture_payloads": True}}
        ),  # fmt: skip
        payload_hash=digest(body.payload),
        requested_at=now,
        expires_at=now + timedelta(seconds=body.expires_in_s),
    )
    ctx.db.add(approval)
    ctx.db.flush()
    announce_approval(ctx.db, ctx.project, approval)
    ctx.db.commit()
    return {"id": approval.id, "status": approval.status, "payload_hash": approval.payload_hash}


@router.get("/agent/approvals/{approval_id}")
def approval_status(approval_id: str, ctx: KeyContext = Depends(api_key_access("approvals"))) -> dict[str, Any]:
    expire_approvals(ctx.db, ctx.project.id)
    approval = ctx.db.get(Approval, approval_id)
    if approval is None or approval.project_id != ctx.project.id:
        raise not_found("Approval")
    ctx.db.commit()
    return {
        "id": approval.id,
        "status": approval.status,
        "payload_hash": approval.payload_hash,
        "note": approval.decision_note,
        "decided_at": approval.decided_at,
    }
