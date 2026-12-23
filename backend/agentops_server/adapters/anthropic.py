"""Anthropic Messages API."""

from __future__ import annotations

from typing import Any

from ..config import get_settings
from .base import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall, http_json, parse_arguments

# Version 2026-10-21 removed temperature, top_p and top_k; sending any of them returns a 400 error.
LAST_VERSION_WITH_SAMPLING = "2023-06-01"


class AnthropicAdapter(ProviderAdapter):
    name = "anthropic"
    supports_images = True
    default_url = "https://api.anthropic.com"

    def _headers(self) -> dict[str, str]:
        if not self.secret:
            raise ProviderError("auth", "Anthropic needs an API key")
        return {"x-api-key": self.secret, "anthropic-version": get_settings().anthropic_version}

    def complete(self, request: ModelRequest) -> ModelResponse:
        messages: list[dict[str, Any]] = []
        content: Any
        for m in request.messages:
            if m["role"] == "assistant":
                content = m.get("native")
                if not content:
                    content = [{"type": "text", "text": m["content"]}] if m.get("content") else []
                    content += [
                        {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"] or {}}
                        for c in m.get("tool_calls") or []
                    ]
                messages.append({"role": "assistant", "content": content})
            elif m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                # Results of parallel calls belong together in one user message.
                if messages and messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                    messages[-1]["content"].append(block)
                else:
                    messages.append({"role": "user", "content": [block]})
            else:
                content = m["content"]
                if m.get("images"):
                    content = [
                        {"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["data"]}}
                        for i in m["images"]
                    ] + [{"type": "text", "text": m["content"]}]
                messages.append({"role": "user", "content": content})
        body: dict[str, Any] = {"model": request.model, "max_tokens": request.max_tokens, "messages": messages}
        if request.system:
            body["system"] = request.system
        if request.tools:
            body["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                for t in request.tools
            ]
        ignored = []
        if request.temperature is not None:
            if get_settings().anthropic_version <= LAST_VERSION_WITH_SAMPLING:
                body["temperature"] = request.temperature
            else:
                ignored.append("temperature")
        if request.seed is not None:
            ignored.append("seed")
        url = (self.base_url or self.default_url) + "/v1/messages"
        data, headers = http_json("POST", url, self._headers(), body, request.timeout)
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError("bad_response", "The response has no content")
        calls = []
        for block in blocks:
            if block.get("type") == "tool_use":
                arguments, raw = parse_arguments(block.get("input", {}))
                calls.append(ToolCall(block["id"], block["name"], arguments, raw))
        usage = data.get("usage") or {}
        input_tokens = usage.get("input_tokens")
        if input_tokens is not None:
            input_tokens += (usage.get("cache_creation_input_tokens") or 0) + (
                usage.get("cache_read_input_tokens") or 0
            )
        return ModelResponse(
            text="".join(b.get("text", "") for b in blocks if b.get("type") == "text"),
            tool_calls=calls,
            input_tokens=input_tokens,
            output_tokens=usage.get("output_tokens"),
            usage_source="provider" if input_tokens is not None else "unavailable",
            finish_reason=data.get("stop_reason") or "",
            model=data.get("model") or request.model,
            request_id=headers.get("request-id", "") or data.get("id", ""),
            native=blocks,
            cached_tokens=usage.get("cache_read_input_tokens"),
            ignored_parameters=ignored,
        )

    def test_connection(self) -> dict[str, Any]:
        url = (self.base_url or self.default_url) + "/v1/models?limit=100"
        data, _ = http_json("GET", url, self._headers(), None, 15)
        models = [str(m.get("id")) for m in data.get("data", []) if m.get("id")]
        return {"detail": f"Connected. {len(models)} models available.", "models": models}
