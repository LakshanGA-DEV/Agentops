"""Collects spans for one run and writes them in one go.

Real runs use the wall clock. Synthetic runs use a virtual clock driven by simulated latency, so a demo benchmark
finishes in seconds while its traces keep realistic shapes. Synthetic runs are flagged in the database and the UI.
"""

from __future__ import annotations

import secrets
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Run, Span, SpanEvent, Trace
from ..redaction import redact_text, sanitize_payload


class Clock:
    """Active time only: waiting for a human approval does not count towards duration or timeout."""

    def __init__(self, *, virtual: bool, start: datetime | None = None, elapsed_ms: float = 0.0) -> None:
        self.virtual = virtual
        self._start = start or utcnow()
        self._offset = elapsed_ms
        self._ticks = time.perf_counter()
        self._advanced = 0.0

    def _since_start(self) -> float:
        return self._advanced if self.virtual else (time.perf_counter() - self._ticks) * 1000

    @property
    def elapsed_ms(self) -> float:
        return self._offset + self._since_start()

    def now(self) -> datetime:
        return self._start + timedelta(milliseconds=self._since_start())

    def advance(self, ms: float) -> None:
        if self.virtual:
            self._advanced += ms

    def sleep(self, ms: float) -> None:
        if self.virtual:
            self._advanced += ms
        else:
            time.sleep(ms / 1000)


class TraceRecorder:
    def __init__(self, db: Session, run: Run, clock: Clock, settings: dict[str, Any], sequence: int = 0) -> None:
        self.db, self.run, self.clock, self.settings = db, run, clock, settings
        self.trace_id = secrets.token_hex(16)
        self._sequence = sequence
        self.spans: list[Span] = []

    @property
    def sequence(self) -> int:
        return self._sequence

    def open_trace(self, name: str) -> None:
        self.db.add(Trace(run_id=self.run.id, trace_id=self.trace_id, name=name, started_at=self.clock.now()))

    def start(self, kind: str, name: str, parent: Span | None = None, *, input: Any = None, **fields: Any) -> Span:
        self._sequence += 1
        span = Span(
            project_id=self.run.project_id,
            run_id=self.run.id,
            trace_id=self.trace_id,
            span_id=secrets.token_hex(8),
            parent_span_id=parent.span_id if parent else None,
            sequence=self._sequence,
            kind=kind,
            name=name,
            status="running",
            started_at=self.clock.now(),
            input=sanitize_payload(input, self.settings),
            attributes=fields.pop("attributes", {}),
            **fields,
        )
        self.spans.append(span)
        self.db.add(span)
        return span

    def end(self, span: Span, *, output: Any = None, error: tuple[str, str] | None = None) -> None:
        span.ended_at = self.clock.now()
        span.duration_ms = round((span.ended_at - span.started_at).total_seconds() * 1000, 2)
        if output is not None:
            span.output = sanitize_payload(output, self.settings)
        if error:
            span.status, span.error_type = "error", error[0]
            span.error_message = redact_text(error[1])[:2000]
        else:
            span.status = "ok"

    def event(self, span: Span, name: str, level: str = "info", **attributes: Any) -> None:
        self.db.add(
            SpanEvent(
                run_id=self.run.id,
                span_id=span.span_id,
                name=name,
                level=level,
                timestamp=self.clock.now(),
                attributes=sanitize_payload(attributes, self.settings) or {},
            )
        )
