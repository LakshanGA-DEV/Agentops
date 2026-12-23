"""OpenAI Chat Completions, and servers that implement the same API (vLLM, Ollama, LM Studio, llama.cpp ...)."""

from __future__ import annotations

from typing import Any

from .base import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall, http_json, parse_arguments


class OpenAIAdapter(ProviderAdapter):
    name = "openai"
    default_url = "https://api.openai.com/v1"
    # OpenAI deprecated max_tokens; most compatible servers still only understand it.
    token_parameter = "max_completion_tokens"  # noqa: S105

    def _url(self, path: str) -> str:
        base = self.base_url or self.default_url
        if not base:
            raise ProviderError("invalid_request", "This provider needs a base URL")
        return base + path

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.secret}"} if self.secret else {}

    def complete(self, request: ModelRequest) -> ModelResponse:
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for m in request.messages:
            if m["role"] == "assistant":
                item: dict[str, Any] = {"role": "assistant", "content": m.get("content") or None}
                if m.get("tool_calls"):
                    item["tool_calls"] = [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": c["raw_arguments"]},
                        }
                        for c in m["tool_calls"]
                    ]
                messages.append(item)
            elif m["role"] == "tool":
                messages.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            else:
                messages.append({"role": "user", "content": m["content"]})
        body: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            self.token_parameter: request.max_tokens,
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.seed is not None:
            body["seed"] = request.seed
        if request.tools:
            body["tools"] = [{"type": "function", "function": t} for t in request.tools]
        data, headers = http_json("POST", self._url("/chat/completions"), self._headers(), body, request.timeout)
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("bad_response", "The response has no choices") from exc
        calls = []
        for i, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            arguments, raw = parse_arguments(function.get("arguments", "{}"))
            calls.append(ToolCall(call.get("id") or f"call_{i}", function.get("name", ""), arguments, raw))
        usage = data.get("usage") or {}
        return ModelResponse(
            text=message.get("content") or "",
            tool_calls=calls,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            usage_source="provider" if usage.get("prompt_tokens") is not None else "unavailable",
            finish_reason=choice.get("finish_reason") or "",
            model=data.get("model") or request.model,
            request_id=headers.get("x-request-id", "") or data.get("id", ""),
        )

    def test_connection(self) -> dict[str, Any]:
        data, _ = http_json("GET", self._url("/models"), self._headers(), None, 15)
        models = sorted(str(m.get("id")) for m in data.get("data", []) if isinstance(m, dict) and m.get("id"))
        return {"detail": f"Connected. {len(models)} models available.", "models": models[:200]}


class OpenAICompatibleAdapter(OpenAIAdapter):
    name = "openai_compatible"
    default_url = ""
    token_parameter = "max_tokens"  # noqa: S105
