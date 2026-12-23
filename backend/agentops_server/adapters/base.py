"""Provider adapter contract. Nothing outside this package knows how a specific provider's API looks."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..errors import AppError
from ..netguard import MAX_RESPONSE_BYTES, BlockedAddressError, guarded_client
from ..redaction import redact_text


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None when the model produced arguments that are not a JSON object
    raw_arguments: str = ""


@dataclass
class ModelRequest:
    model: str
    messages: list[dict[str, Any]]
    # {"role": "user", "content": str, "images": [{"mime": str, "data": base64}]?}
    # {"role": "assistant", "content": str, "tool_calls": [...], "native": provider-specific content}
    # {"role": "tool", "tool_call_id": str, "name": str, "content": str}
    system: str = ""
    tools: list[dict[str, Any]] = field(default_factory=list)  # {name, description, parameters}
    temperature: float | None = None
    max_tokens: int = 1024
    seed: int | None = None
    timeout: float = 60.0
    logprobs: bool = False  # ask for the probability of the answer tokens, where the provider offers it
    stream: bool = False  # measure the time to first token, where the adapter supports streaming
    context: dict[str, Any] = field(default_factory=dict)  # used only by the synthetic provider


@dataclass
class ModelResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_source: str = "unavailable"  # provider | simulated | unavailable
    finish_reason: str = ""
    model: str = ""  # the exact model the provider says it used
    request_id: str = ""
    native: Any = None
    ignored_parameters: list[str] = field(default_factory=list)
    simulated_latency_ms: float | None = None
    cached_tokens: int | None = None
    ttft_ms: float | None = None
    token_logprobs: list[tuple[str, float]] | None = None


class ProviderError(Exception):
    def __init__(
        self,
        kind: str,  # auth | rate_limit | timeout | invalid_request | context_length | server | network | bad_response
        message: str,
        *,
        retryable: bool = False,
        status: int | None = None,
        simulated_latency_ms: float | None = None,
    ) -> None:
        super().__init__(message)
        self.kind, self.message, self.retryable, self.status = kind, message, retryable, status
        self.simulated_latency_ms = simulated_latency_ms


class ProviderAdapter(ABC):
    name: str = ""
    synthetic: bool = False
    supports_images: bool = False
    supports_logprobs: bool = False
    supports_streaming: bool = False

    def __init__(self, base_url: str = "", secret: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.secret = secret

    @abstractmethod
    def complete(self, request: ModelRequest) -> ModelResponse: ...

    @abstractmethod
    def test_connection(self) -> dict[str, Any]:
        """Make a real request. Returns {"detail": str, "models": [str]} or raises ProviderError."""


def parse_arguments(raw: Any) -> tuple[dict[str, Any] | None, str]:
    if isinstance(raw, dict):
        return raw, json.dumps(raw)
    text = raw if isinstance(raw, str) else json.dumps(raw)
    try:
        value = json.loads(text or "{}")
    except json.JSONDecodeError:
        return None, text
    return (value, text) if isinstance(value, dict) else (None, text)


def http_json(
    method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None, timeout: float
) -> tuple[Any, httpx.Headers]:
    """Send a request and translate every transport or HTTP failure into a ProviderError."""
    try:
        with guarded_client(timeout) as client, client.stream(method, url, headers=headers, json=body) as response:
            content = bytearray()
            for chunk in response.iter_bytes():
                content += chunk
                if len(content) > MAX_RESPONSE_BYTES:
                    raise ProviderError("bad_response", "The response was larger than 10 MB")
            status, response_headers = response.status_code, response.headers
    except BlockedAddressError as exc:
        raise ProviderError("network", str(exc)) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError("timeout", f"No response within {timeout:.0f} seconds", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError("network", f"Could not reach the endpoint: {exc}", retryable=True) from exc

    text = content.decode("utf-8", "replace")
    if not 200 <= status < 300:
        raise _http_error(status, text)
    try:
        return json.loads(text), response_headers
    except json.JSONDecodeError as exc:
        raise ProviderError("bad_response", "The endpoint did not return JSON") from exc


def _http_error(status: int, text: str) -> ProviderError:
    message = text[:400]
    try:
        payload = json.loads(text)
        error = payload.get("error", payload) if isinstance(payload, dict) else payload
        message = str(error.get("message", error) if isinstance(error, dict) else error)[:400]
    except (json.JSONDecodeError, AttributeError):
        pass
    message = redact_text(message)
    lowered = message.lower()
    if status in (401, 403):
        return ProviderError("auth", f"The provider rejected the credentials ({status}): {message}", status=status)
    if status == 429:
        return ProviderError("rate_limit", f"Rate limited: {message}", retryable=True, status=status)
    if status in (408, 504):
        return ProviderError("timeout", f"Provider timeout ({status}): {message}", retryable=True, status=status)
    if status >= 500:
        return ProviderError("server", f"Provider error ({status}): {message}", retryable=True, status=status)
    if "context" in lowered and ("length" in lowered or "window" in lowered or "maximum" in lowered):
        return ProviderError("context_length", message, status=status)
    if 300 <= status < 400:
        return ProviderError("invalid_request", "The endpoint redirected; redirects are not followed", status=status)
    return ProviderError("invalid_request", f"Request rejected ({status}): {message}", status=status)


def as_app_error(exc: ProviderError) -> AppError:
    return AppError(502, f"provider_{exc.kind}", exc.message)


def http_sse(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> tuple[list[dict[str, Any]], float | None]:
    """POST and read a server-sent event stream. Returns the JSON events and when the first content arrived (ms)."""
    events: list[dict[str, Any]] = []
    first: float | None = None
    began = time.perf_counter()
    size = 0
    try:
        with guarded_client(timeout) as client, client.stream("POST", url, headers=headers, json=body) as response:
            if not 200 <= response.status_code < 300:
                raise _http_error(response.status_code, response.read().decode("utf-8", "replace"))
            for line in response.iter_lines():
                size += len(line)
                if size > MAX_RESPONSE_BYTES:
                    raise ProviderError("bad_response", "The response was larger than 10 MB")
                if time.perf_counter() - began > timeout:
                    raise ProviderError("timeout", f"The answer took longer than {timeout:.0f} seconds", retryable=True)
                if not line.startswith("data:") or line[5:].strip() in ("", "[DONE]"):
                    continue
                event = json.loads(line[5:])
                delta = ((event.get("choices") or [{}])[0].get("delta") or {}) if isinstance(event, dict) else {}
                if first is None and delta.get("content"):
                    first = (time.perf_counter() - began) * 1000
                events.append(event)
    except BlockedAddressError as exc:
        raise ProviderError("network", str(exc)) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError("timeout", f"No response within {timeout:.0f} seconds", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError("network", f"Could not reach the endpoint: {exc}", retryable=True) from exc
    except json.JSONDecodeError as exc:
        raise ProviderError("bad_response", "The stream contained invalid JSON") from exc
    return events, first
