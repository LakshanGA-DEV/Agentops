"""A minimal JSON contract for any other model server.

Request:  {"model", "system", "messages", "tools", "temperature", "max_tokens", "seed"}
Response: {"text": str, "tool_calls": [{"id", "name", "arguments"}], "usage": {"input_tokens", "output_tokens"}}
"""

from __future__ import annotations

from typing import Any

from .base import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall, http_json, parse_arguments


class HttpAdapter(ProviderAdapter):
    name = "http"

    def complete(self, request: ModelRequest) -> ModelResponse:
        if not self.base_url:
            raise ProviderError("invalid_request", "This provider needs a base URL")
        headers = {"Authorization": f"Bearer {self.secret}"} if self.secret else {}
        body = {
            "model": request.model,
            "system": request.system,
            "messages": [{k: v for k, v in m.items() if k != "native"} for m in request.messages],
            "tools": request.tools,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "seed": request.seed,
        }
        data, _ = http_json("POST", self.base_url, headers, body, request.timeout)
        if not isinstance(data, dict) or ("text" not in data and "tool_calls" not in data):
            raise ProviderError("bad_response", "The response needs a 'text' or 'tool_calls' field")
        calls = []
        for i, call in enumerate(data.get("tool_calls") or []):
            arguments, raw = parse_arguments(call.get("arguments", {}))
            calls.append(ToolCall(str(call.get("id") or f"call_{i}"), str(call.get("name", "")), arguments, raw))
        usage = data.get("usage") or {}
        return ModelResponse(
            text=str(data.get("text") or ""),
            tool_calls=calls,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            usage_source="provider" if usage.get("input_tokens") is not None else "unavailable",
            finish_reason=str(data.get("finish_reason") or ""),
            model=str(data.get("model") or request.model),
        )

    def test_connection(self) -> dict[str, Any]:
        self.complete(ModelRequest("ping", [{"role": "user", "content": "ping"}], max_tokens=5, timeout=15))
        return {"detail": "Connected. The endpoint answered a test message.", "models": []}
