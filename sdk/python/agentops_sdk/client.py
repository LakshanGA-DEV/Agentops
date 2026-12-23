"""Client, runs and spans.

Design rules: reporting never raises into the agent, never blocks it for long, and never loses data silently.
Events are queued, sent in batches by a background thread, retried with backoff, and counted when dropped.
"""

from __future__ import annotations

import atexit
import functools
import json
import logging
import os
import random
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("agentops_sdk")
SCHEMA_VERSION = "1.0"
BATCH = 200

_current_run: ContextVar[Run | None] = ContextVar("agentops_run", default=None)
_current_span: ContextVar[Span | None] = ContextVar("agentops_span", default=None)

# The server redacts too. Doing it here as well keeps secrets from ever leaving this process.
_SECRET = re.compile(
    r"\bsk-[A-Za-z0-9_\-]{20,}|\bAIza[\w\-]{30,}|\bgh[pousr]_[A-Za-z0-9]{30,}|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\baok_[\w\-]{20,}|(?i:\bbearer\s+[\w.~+/\-]{16,}=*)"
)
_SECRET_KEY = re.compile(
    r"^(.*[_\-.])?(password|passwd|secret|api[_-]?key|authorization|access[_-]?token|refresh[_-]?token|private[_-]?key"
    r"|client[_-]?secret|cookie|token|pwd|secret[_-]?key|secret[_-]?access[_-]?key)$",
    re.IGNORECASE,
)


def _is_secret_key(key: str) -> bool:
    return bool(_SECRET_KEY.match(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key)))


def redact(value: Any, depth: int = 0) -> Any:
    """Copy a value into plain JSON types, with recognisable secrets removed."""
    if depth > 30:
        return "[TRUNCATED]"
    if isinstance(value, str):
        return _SECRET.sub("[REDACTED]", value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if isinstance(k, str) and _is_secret_key(k) and v else redact(v, depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [redact(v, depth + 1) for v in value]
    return redact(repr(value), depth + 1)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ApprovalDenied(Exception):
    """A reviewer rejected the action. Do not perform it."""


class ApprovalTimeout(ApprovalDenied):
    """Nobody decided in time. Do not perform the action."""


class AgentOps:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        *,
        enabled: bool = True,
        capture_payloads: bool = True,
        redactor: Callable[[Any], Any] = redact,
        flush_interval: float = 1.0,
        max_queue: int = 10_000,
        max_retries: int = 5,
        timeout: float = 10.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("AGENTOPS_BASE_URL") or "http://localhost:8000").rstrip("/")
        self.api_key = api_key or os.environ.get("AGENTOPS_API_KEY") or ""
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        self.enabled = enabled and bool(self.api_key)
        if enabled and not self.api_key:
            log.warning("No API key was given, so runs will not be reported")
        self.capture_payloads, self.redactor = capture_payloads, redactor
        self.flush_interval, self.max_queue = flush_interval, max_queue
        self.max_retries, self.timeout = max_retries, timeout
        self.sent = self.dropped = self.rejected = 0
        self._queue: deque[dict[str, Any]] = deque()
        self._lock = threading.Lock()
        self._sending = threading.Lock()
        self._wake = threading.Event()
        self._closed = False
        self._worker: threading.Thread | None = None
        atexit.register(self.close)

    # ------------------------------------------------------------ recording

    @contextmanager
    def run(
        self,
        agent: str,
        input: Any = None,
        *,
        framework: str = "custom",
        metadata: dict[str, Any] | None = None,
        run_id: str | None = None,
    ) -> Iterator[Run]:
        """Record one agent execution. An exception marks the run as failed and is then raised again."""
        run = Run(self, agent, input, framework, metadata or {}, run_id)
        token = _current_run.set(run)
        try:
            yield run
        except BaseException as exc:
            run.end("failed", error=exc)
            raise
        else:
            run.end()
        finally:
            _current_run.reset(token)

    def trace(self, agent: str, *, framework: str = "custom") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator form: the arguments become the input and the return value becomes the output."""

        def decorate(function: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(function)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                shown: Any = {"args": list(args), "kwargs": kwargs} if kwargs or len(args) != 1 else args[0]
                with self.run(agent, shown, framework=framework) as run:
                    run.output = function(*args, **kwargs)
                    return run.output

            return wrapper

        return decorate

    def payload(self, value: Any) -> Any:
        if value is None:
            return None
        if not self.capture_payloads:
            return {"_not_captured": True}
        try:
            return self.redactor(value)
        except Exception:  # a broken custom redactor must not leak the original
            log.exception("redactor failed; the payload was dropped")
            return {"_not_captured": True, "reason": "redactor failed"}

    def emit(self, type_: str, run: Run, span: Span | None = None, **data: Any) -> None:
        if not self.enabled or self._closed:
            return
        event: dict[str, Any] = {
            "event_id": secrets.token_hex(12),
            "type": type_,
            "timestamp": _now(),
            "run_id": run.id,
            "trace_id": run.trace_id,
            "data": data,
        }
        if span is not None:
            event["span_id"], event["parent_span_id"] = span.id, span.parent_id
        with self._lock:
            if len(self._queue) >= self.max_queue:
                self._queue.popleft()
                self.dropped += 1
                if self.dropped == 1:
                    log.warning("The event queue is full. The oldest events are being dropped.")
            self._queue.append(event)
            if self._worker is None:
                self._worker = threading.Thread(target=self._loop, name="agentops-sdk", daemon=True)
                self._worker.start()
        if len(self._queue) >= BATCH:
            self._wake.set()

    # ------------------------------------------------------------ sending

    def _loop(self) -> None:
        while not self._closed:
            self._wake.wait(self.flush_interval)
            self._wake.clear()
            self._drain(time.monotonic() + 15)

    def flush(self, timeout: float = 10.0) -> bool:
        """Send everything now. Returns False when events are still waiting after the timeout."""
        self._drain(time.monotonic() + timeout)
        return not self._queue

    def close(self) -> None:
        if not self._closed:
            self.flush(5.0)
            self._closed = True
            self._wake.set()

    def _drain(self, deadline: float) -> None:
        if not self._sending.acquire(timeout=max(0.0, deadline - time.monotonic())):
            return
        try:
            while self._queue and time.monotonic() < deadline:
                with self._lock:
                    batch = [self._queue[i] for i in range(min(BATCH, len(self._queue)))]
                if not self._send(batch, deadline):
                    return  # kept in the queue for the next attempt
                sent = {e["event_id"] for e in batch}
                with self._lock:
                    while self._queue and self._queue[0]["event_id"] in sent:
                        self._queue.popleft()
        finally:
            self._sending.release()

    def _send(self, batch: list[dict[str, Any]], deadline: float) -> bool:
        """True when the batch is finished with: stored, or refused in a way that a retry cannot fix."""
        body = {"schema_version": SCHEMA_VERSION, "sdk": {"name": "python", "version": "0.1.0"}, "events": batch}
        for attempt in range(self.max_retries + 1):
            try:
                reply = self._request("POST", "/api/v1/ingest/events", body)
                self.sent += reply["accepted"]
                if reply["rejected"]:
                    self.rejected += len(reply["rejected"])
                    log.warning("The server rejected %d events: %s", len(reply["rejected"]), reply["rejected"][0])
                return True
            except urllib.error.HTTPError as exc:
                if exc.code not in (408, 429) and exc.code < 500:
                    log.error("The server refused a batch (HTTP %d). %d events were dropped.", exc.code, len(batch))
                    self.dropped += len(batch)
                    return True
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
                log.debug("could not reach the server: %s", exc)
            wait = min(0.25 * 2**attempt, 5) * (0.5 + random.random() / 2)  # noqa: S311
            if attempt == self.max_retries or time.monotonic() + wait > deadline:
                return False
            time.sleep(wait)
        return False

    def _request(self, method: str, path: str, body: Any = None) -> Any:
        request = urllib.request.Request(  # noqa: S310
            self.base_url + path,
            method=method,
            data=json.dumps(body, default=str).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
            return json.loads(response.read())

    # ------------------------------------------------------------ approvals

    def require_approval(
        self,
        action: str,
        payload: Any = None,
        *,
        reason: str = "",
        category: str = "other",
        risk: str = "medium",
        timeout: float = 3600.0,
        poll_interval: float = 2.0,
    ) -> str:
        """Block until a person approves the action. Raises if it is rejected, times out or cannot be requested.

        This call deliberately fails closed: without a clear approval it always raises.
        """
        if not self.enabled:
            raise ApprovalDenied("AgentOps is not enabled, so nobody can approve this action")
        run = _current_run.get()
        body = {
            "action": action,
            "payload": self.redactor(payload),
            "reason": reason,
            "category": category,
            "risk": risk,
            "agent": run.agent if run else "",
            "run_id": run.id if run else None,
            "expires_in_s": max(30, int(timeout)),
        }
        try:
            created = self._request("POST", "/api/v1/agent/approvals", body)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise ApprovalDenied(f"Approval could not be requested: {exc}") from exc
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                state = self._request("GET", f"/api/v1/agent/approvals/{created['id']}")
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                state = {"status": "pending"}
            if state["status"] == "approved" and state["payload_hash"] == created["payload_hash"]:
                return str(created["id"])
            if state["status"] == "expired":
                raise ApprovalTimeout("The approval request expired")
            if state["status"] != "pending":
                raise ApprovalDenied(state.get("note") or "The action was rejected")
            time.sleep(poll_interval)
        raise ApprovalTimeout(f"No decision within {timeout:g} seconds")


class Run:
    def __init__(
        self,
        client: AgentOps,
        agent: str,
        input: Any,
        framework: str,
        metadata: dict[str, Any],
        run_id: str | None = None,
    ) -> None:
        self.client, self.agent = client, agent
        self.id = run_id or secrets.token_hex(16)
        self.trace_id = secrets.token_hex(16)
        self.output: Any = None
        self._ended = False
        client.emit(
            "run.start",
            self,
            agent=agent,
            framework=framework,
            input=client.payload(input),
            metadata=client.redactor(metadata),
        )
        client.emit("trace.start", self, name=agent)

    def span(self, name: str, kind: str = "step", input: Any = None, **options: Any) -> Span:
        """Start a span. Use it as a context manager, or call .end() yourself."""
        return Span(self, name, kind, input, **options)

    def tool(self, name: str, input: Any = None, **options: Any) -> Span:
        return Span(self, name, "tool", input, **options)

    def model(self, provider: str, model: str, input: Any = None, **options: Any) -> Span:
        return Span(self, options.pop("name", model), "model", input, provider=provider, model=model, **options)

    def event(self, name: str, level: str = "info", **attributes: Any) -> None:
        span = _current_span.get()
        self.client.emit(
            "span.event",
            self,
            span if span and span.run is self else None,
            name=name,
            level=level,
            attributes=self.client.redactor(attributes),
        )

    def end(self, status: str = "completed", *, output: Any = None, error: BaseException | str | None = None) -> None:
        if self._ended:
            return
        self._ended = True
        data: dict[str, Any] = {"status": status}
        final = output if output is not None else self.output
        data["output"] = self.client.payload(final)
        if error is not None:
            data["error"] = _error(error, self.client)
        self.client.emit("run.end", self, **data)


class Span:
    def __init__(
        self,
        run: Run,
        name: str,
        kind: str,
        input: Any = None,
        *,
        parent: Span | None = None,
        provider: str = "",
        model: str = "",
        attempt: int = 1,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        self.run, self.id = run, secrets.token_hex(8)
        ambient = _current_span.get()
        self.parent_id = parent.id if parent else ambient.id if ambient and ambient.run is run else None
        self.output: Any = None
        self.attributes: dict[str, Any] = {}
        self._usage: dict[str, int | None] | None = None
        self._ended = False
        self._token: Any = None
        run.client.emit(
            "span.start",
            run,
            self,
            name=name,
            kind=kind,
            input=run.client.payload(input),
            provider=provider,
            model=model,
            attempt=attempt,
            attributes=run.client.redactor(attributes or {}),
        )

    def usage(self, input_tokens: int | None = None, output_tokens: int | None = None) -> None:
        """Record the usage the provider reported. Leave this out when you do not know it; never guess."""
        self._usage = {"input_tokens": input_tokens, "output_tokens": output_tokens}

    def end(self, *, output: Any = None, error: BaseException | str | None = None) -> None:
        if self._ended:
            return
        self._ended = True
        client = self.run.client
        data: dict[str, Any] = {
            "status": "error" if error is not None else "ok",
            "output": client.payload(output if output is not None else self.output),
            "attributes": client.redactor(self.attributes),
        }
        if self._usage:
            data["usage"] = self._usage
        if error is not None:
            data["error"] = _error(error, client)
        client.emit("span.end", self.run, self, **data)

    def __enter__(self) -> Span:
        self._token = _current_span.set(self)
        return self

    def __exit__(self, kind: Any, error: BaseException | None, traceback: Any) -> None:
        _current_span.reset(self._token)
        self.end(error=error)


def _error(error: BaseException | str, client: AgentOps) -> dict[str, str]:
    if isinstance(error, TimeoutError):
        name = "timeout"
    else:
        name = type(error).__name__ if isinstance(error, BaseException) else "error"
    return {"type": name[:60], "message": str(client.redactor(str(error)))[:5000]}
