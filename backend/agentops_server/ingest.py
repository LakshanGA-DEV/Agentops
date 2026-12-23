"""Stores events from the SDK and spans from OpenTelemetry. Safe to repeat: resending a batch changes nothing."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import utcnow
from .demo import add_agent_version
from .engine.finalize import allocate_numbers, finalize_run
from .events import (
    DATA_MODELS,
    MAX_TOKENS,
    NEEDS_SPAN,
    Event,
    RunEnd,
    RunStart,
    SpanEnd,
    SpanNote,
    SpanStart,
    TraceStart,
)
from .models import Agent, Project, Run, Span, SpanEvent, Trace
from .pricing import current_prices, estimate_cost, find_price
from .redaction import redact_text, sanitize_payload

INT_MAX = 2**31 - 1
ENDED = {"completed", "failed", "cancelled"}


@dataclass
class Result:
    accepted: int = 0
    rejected: list[dict[str, Any]] = field(default_factory=list)
    runs: list[str] = field(default_factory=list)


class Store:
    """Caches rows for one batch, so ingestion needs a handful of queries instead of one per event."""

    def __init__(self, db: Session, project: Project, source: str) -> None:
        self.db, self.project, self.source = db, project, source
        self.runs: dict[str, Run] = {}
        self.spans: dict[tuple[str, str], Span] = {}
        self.traces: set[tuple[str, str]] = set()
        self.notes: set[tuple[str, str]] = set()
        self.agents: dict[str, Agent] = {}
        self.newly_ended: set[str] = set()

    def preload(self, run_ids: set[str]) -> None:
        for run in self.db.scalars(select(Run).where(Run.project_id == self.project.id, Run.external_id.in_(run_ids))):
            assert run.external_id
            self.runs[run.external_id] = run
        internal = [r.id for r in self.runs.values()]
        if internal:
            for span in self.db.scalars(select(Span).where(Span.run_id.in_(internal))):
                self.spans[(span.run_id, span.span_id)] = span
            for run_id, trace_id in self.db.execute(
                select(Trace.run_id, Trace.trace_id).where(Trace.run_id.in_(internal))
            ):
                self.traces.add((run_id, trace_id))
            for run_id, event_id in self.db.execute(
                select(SpanEvent.run_id, SpanEvent.event_id).where(SpanEvent.run_id.in_(internal))
            ):
                self.notes.add((run_id, event_id))

    def clean(self, value: Any) -> Any:
        return sanitize_payload(value, self.project.settings)

    def attributes(self, value: dict[str, Any]) -> dict[str, Any]:
        """Attributes are metadata, so they are redacted but kept even when payload capture is off."""
        privacy = {**(self.project.settings or {}).get("privacy", {}), "capture_payloads": True}
        return sanitize_payload(value, {"privacy": privacy}) or {}

    def agent(self, name: str, framework: str) -> Agent:
        name = name[:120]
        if name in self.agents:
            return self.agents[name]
        agent = self.db.scalar(select(Agent).where(Agent.project_id == self.project.id, Agent.name == name))
        if agent is None:
            agent = Agent(
                project_id=self.project.id,
                name=name,
                kind="sdk",
                framework=framework[:60] or "custom",
                description="Registered automatically when its first run arrived",
            )
            self.db.add(agent)
            self.db.flush()
            add_agent_version(self.db, agent, {"provider": "external", "model": ""}, "Created from incoming telemetry")
        self.agents[name] = agent
        return agent

    def run(self, external_id: str, at: datetime, agent: str = "unknown-agent", framework: str = "custom") -> Run:
        run = self.runs.get(external_id)
        if run is None:
            owner = self.agent(agent, framework)
            run = Run(
                project_id=self.project.id,
                number=allocate_numbers(self.db, self.project.id, 1),
                external_id=external_id,
                agent_id=owner.id,
                agent_version_id=owner.current_version_id,
                source=self.source,
                status="running",
                started_at=at,
                meta={"placeholder_agent": True} if agent == "unknown-agent" else {},
            )
            self.db.add(run)
            self.db.flush()
            self.runs[external_id] = run
        return run

    def trace(self, run: Run, trace_id: str, at: datetime, name: str = "") -> None:
        if (run.id, trace_id) not in self.traces:
            self.traces.add((run.id, trace_id))
            self.db.add(Trace(run_id=run.id, trace_id=trace_id, name=name, started_at=at))

    def span(self, run: Run, span_id: str, trace_id: str, at: datetime) -> Span:
        span = self.spans.get((run.id, span_id))
        if span is None:
            span = Span(
                project_id=self.project.id,
                run_id=run.id,
                trace_id=trace_id,
                span_id=span_id,
                status="running",
                started_at=at,
                attributes={},
            )
            self.db.add(span)
            self.spans[(run.id, span_id)] = span
            self.trace(run, trace_id, at)
        return span

    # ------------------------------------------------------------ after the batch

    def settle(self) -> None:
        """Recompute totals for every touched run from its spans, so late or repeated events cannot double count."""
        self.db.flush()
        prices = current_prices(self.db, self.project.id)
        grouped: dict[str, list[Span]] = defaultdict(list)
        for (run_id, _), span in self.spans.items():
            grouped[run_id].append(span)
        for run in self.runs.values():
            spans = sorted(grouped[run.id], key=lambda s: (s.started_at, s.sequence))
            for index, span in enumerate(spans, 1):
                span.sequence = index
            models = [s for s in spans if s.kind == "model"]
            tools = [s for s in spans if s.kind == "tool"]
            run.model_calls, run.tool_calls = len(models), len(tools)
            run.tool_errors = sum(s.status == "error" for s in tools)
            run.retries = sum(s.attempt > 1 for s in spans)
            with_usage = [s for s in models if s.input_tokens is not None]
            run.input_tokens = min(INT_MAX, sum(s.input_tokens or 0 for s in with_usage)) if with_usage else None
            run.output_tokens = min(INT_MAX, sum(s.output_tokens or 0 for s in with_usage)) if with_usage else None
            run.usage_complete = bool(models) and len(with_usage) == len(models)
            costs = []
            for span in models:
                price = find_price(prices, span.provider, span.model)
                cost = estimate_cost(price, span.input_tokens, span.output_tokens)
                span.attributes = {**span.attributes, "cost_usd": cost}
                if cost is not None:
                    costs.append(cost)
            run.cost_usd = sum(costs) if costs else None
            run.price_version_id = prices.id if prices else None
            run.meta = {**run.meta, "cost_complete": bool(models) and len(costs) == len(models)}
            if models and not run.model:
                run.provider, run.model = models[0].provider, models[0].model
            if run.status in ENDED:
                finalize_run(self.db, run, [], alert=run.id in self.newly_ended)


def ingest_events(db: Session, project: Project, raw_events: list[dict[str, Any]]) -> Result:
    result = Result()
    parsed: list[tuple[Event, Any]] = []
    for index, raw in enumerate(raw_events):
        try:
            event = Event.model_validate(raw)
            if event.type in NEEDS_SPAN and not event.span_id:
                raise ValueError("span_id is required for this event type")
            parsed.append((event, DATA_MODELS[event.type].model_validate(event.data)))
        except ValidationError as exc:
            first = exc.errors()[0]
            result.rejected.append(
                {"index": index, "error": f"{'.'.join(map(str, first['loc'])) or 'event'}: {first['msg']}"}
            )
        except ValueError as exc:
            result.rejected.append({"index": index, "error": str(exc)})
    if not parsed:
        return result

    store = Store(db, project, "sdk")
    store.preload({e.run_id for e, _ in parsed})
    # Starting a run first means its agent is known before any of its spans are stored.
    for event, data in sorted(parsed, key=lambda p: p[0].type != "run.start"):
        _apply(store, event, data)
        result.accepted += 1
    store.settle()
    result.runs = [r.id for r in store.runs.values()]
    return result


def _apply(store: Store, event: Event, data: Any) -> None:
    at = event.timestamp
    if isinstance(data, RunStart):
        run = store.run(event.run_id, at, data.agent, data.framework)
        if run.meta.get("placeholder_agent"):  # spans arrived before the run was announced
            agent = store.agent(data.agent, data.framework)
            run.agent_id, run.agent_version_id = agent.id, agent.current_version_id
            run.meta = {k: v for k, v in run.meta.items() if k != "placeholder_agent"}
        run.started_at = at
        run.input = store.clean(data.input)
        run.meta = {**run.meta, "metadata": store.attributes(data.metadata)}
        if run.ended_at:
            run.duration_ms = max(0.0, (run.ended_at - run.started_at).total_seconds() * 1000)
        return
    run = store.run(event.run_id, at)
    trace_id = event.trace_id or event.run_id[:32]
    if isinstance(data, RunEnd):
        if run.status not in ENDED:
            store.newly_ended.add(run.id)
        run.status, run.ended_at = data.status, at
        run.duration_ms = max(0.0, (at - run.started_at).total_seconds() * 1000)
        run.output = store.clean(data.output)
        if data.error:
            run.error_type, run.error_message = data.error.type, redact_text(data.error.message)[:2000]
    elif isinstance(data, TraceStart):
        store.trace(run, trace_id, at, data.name)
    elif isinstance(data, SpanStart):
        span = store.span(run, event.span_id or "", trace_id, at)
        span.started_at, span.parent_span_id = at, event.parent_span_id
        span.name, span.kind, span.attempt = data.name, data.kind, data.attempt
        span.provider, span.model = data.provider, data.model
        span.input = store.clean(data.input)
        span.attributes = {**store.attributes(data.attributes), **span.attributes}
        _duration(span)
    elif isinstance(data, SpanEnd):
        span = store.span(run, event.span_id or "", trace_id, at)
        span.ended_at, span.status = at, "error" if data.error else data.status
        span.output = store.clean(data.output)
        if data.error:
            span.error_type, span.error_message = data.error.type, redact_text(data.error.message)[:2000]
        if data.usage:
            span.input_tokens, span.output_tokens = data.usage.input_tokens, data.usage.output_tokens
        span.attributes = {
            **span.attributes,
            **store.attributes(data.attributes),
            "usage_source": "provider" if data.usage and data.usage.input_tokens is not None else "unavailable",
        }
        _duration(span)
    elif isinstance(data, SpanNote) and (run.id, event.event_id) not in store.notes:
        store.notes.add((run.id, event.event_id))
        store.db.add(
            SpanEvent(
                run_id=run.id,
                span_id=event.span_id or "",
                event_id=event.event_id,
                name=data.name,
                level=data.level,
                timestamp=at,
                attributes=store.attributes(data.attributes),
            )
        )


def _duration(span: Span) -> None:
    if span.ended_at:
        span.duration_ms = max(0.0, (span.ended_at - span.started_at).total_seconds() * 1000)


# ---------------------------------------------------------------- OpenTelemetry

_OPERATIONS = {
    "chat": "model",
    "text_completion": "model",
    "generate_content": "model",
    "execute_tool": "tool",
    "invoke_agent": "agent",
    "create_agent": "agent",
    "invoke_workflow": "agent",
}
_OPENINFERENCE = {"LLM": "model", "TOOL": "tool", "AGENT": "agent", "CHAIN": "step", "RETRIEVER": "tool"}


def _value(value: Any) -> Any:
    kind = value.WhichOneof("value")
    if kind is None:
        return None
    if kind == "array_value":
        return [_value(v) for v in value.array_value.values]
    if kind == "kvlist_value":
        return {kv.key: _value(kv.value) for kv in value.kvlist_value.values}
    if kind == "bytes_value":
        return value.bytes_value.hex()
    return getattr(value, kind)


def _first(attributes: dict[str, Any], *names: str) -> Any:
    return next((attributes[n] for n in names if attributes.get(n) is not None), None)


def _maybe_json(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _integer(value: Any) -> int | None:
    return (
        int(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= MAX_TOKENS
        else None
    )


def _time(nanoseconds: int) -> datetime:
    return datetime.fromtimestamp(nanoseconds / 1e9, UTC) if nanoseconds else utcnow()


def ingest_otlp(db: Session, project: Project, request: ExportTraceServiceRequest) -> Result:
    """Map OpenTelemetry spans to runs: one trace becomes one run.

    Understands the GenAI semantic conventions (gen_ai.*), which are still in development, their older token
    names, and OpenInference attributes.
    """
    store = Store(db, project, "otlp")
    result = Result()
    items = []
    for resource in request.resource_spans:
        resource_attributes = {kv.key: _value(kv.value) for kv in resource.resource.attributes}
        for scope in resource.scope_spans:
            items += [(resource_attributes, s) for s in scope.spans if s.trace_id and s.span_id]
    store.preload({s.trace_id.hex() for _, s in items})
    for resource_attributes, s in items:
        attributes = {kv.key: _value(kv.value) for kv in s.attributes}
        trace_id, start = s.trace_id.hex(), _time(s.start_time_unix_nano)
        root = not s.parent_span_id
        agent_name = _first(attributes, "gen_ai.agent.name", "agent.name") if root or not store.runs else None
        run = store.run(
            trace_id,
            start,
            str(agent_name or resource_attributes.get("service.name") or "otel-agent"),
            "OpenTelemetry",
        )
        span = store.span(run, s.span_id.hex(), trace_id, start)
        operation = str(attributes.get("gen_ai.operation.name", ""))
        span.kind = _OPERATIONS.get(operation) or _OPENINFERENCE.get(
            str(attributes.get("openinference.span.kind", "")).upper(), "agent" if root else "step"
        )
        span.name = s.name[:200]
        span.parent_span_id = s.parent_span_id.hex() or None
        span.started_at, span.ended_at = start, _time(s.end_time_unix_nano)
        span.provider = str(_first(attributes, "gen_ai.provider.name", "gen_ai.system", "llm.provider") or "")[:40]
        span.model = str(_first(attributes, "gen_ai.response.model", "gen_ai.request.model", "llm.model_name") or "")[
            :120
        ]
        used = (
            "gen_ai.usage.input_tokens",
            "gen_ai.usage.prompt_tokens",
            "llm.token_count.prompt",
            "gen_ai.usage.output_tokens",
            "gen_ai.usage.completion_tokens",
            "llm.token_count.completion",
        )
        span.input_tokens = _integer(_first(attributes, *used[:3]))
        span.output_tokens = _integer(_first(attributes, *used[3:]))
        payload_in = ("gen_ai.input.messages", "gen_ai.tool.call.arguments", "input.value", "gen_ai.prompt")
        payload_out = ("gen_ai.output.messages", "gen_ai.tool.call.result", "output.value", "gen_ai.completion")
        span.input = store.clean(_maybe_json(_first(attributes, *payload_in)))
        span.output = store.clean(_maybe_json(_first(attributes, *payload_out)))
        hidden = {*payload_in, *payload_out, "gen_ai.system_instructions"}
        span.attributes = store.attributes({k: v for k, v in attributes.items() if k not in hidden})
        failed = s.status.code == 2
        span.status = "error" if failed else "ok"
        if failed:
            span.error_type = str(attributes.get("error.type") or "error")[:60]
            span.error_message = redact_text(s.status.message)[:2000]
        _duration(span)
        for index, e in enumerate(s.events):
            event_id = f"{span.span_id}-{index}"
            if (run.id, event_id) not in store.notes:
                store.notes.add((run.id, event_id))
                db.add(
                    SpanEvent(
                        run_id=run.id,
                        span_id=span.span_id,
                        event_id=event_id,
                        name=e.name[:120] or "event",
                        level="error" if e.name == "exception" else "info",
                        timestamp=_time(e.time_unix_nano),
                        attributes=store.attributes({kv.key: _value(kv.value) for kv in e.attributes}),
                    )
                )
        if root:
            if run.status not in ENDED:
                store.newly_ended.add(run.id)
            if agent_name:
                owner = store.agent(str(agent_name), "OpenTelemetry")
                run.agent_id, run.agent_version_id = owner.id, owner.current_version_id
            run.status = "failed" if failed else "completed"
            run.started_at, run.ended_at, run.duration_ms = span.started_at, span.ended_at, span.duration_ms
            run.input, run.output = span.input, span.output
            run.error_type, run.error_message = span.error_type or "", span.error_message or ""
        result.accepted += 1
    store.settle()
    result.runs = [r.id for r in store.runs.values()]
    return result
