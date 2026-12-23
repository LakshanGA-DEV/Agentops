"""OpenAI Chat Completions, and servers that implement the same API (vLLM, Ollama, LM Studio, llama.cpp ...)."""

from __future__ import annotations

from typing import Any

from .base import (
    ModelRequest,
    ModelResponse,
    ProviderAdapter,
    ProviderError,
    ToolCall,
    http_json,
    http_sse,
    parse_arguments,
)


class OpenAIAdapter(ProviderAdapter):
    name = "openai"
    supports_images = True
    supports_logprobs = True
    supports_streaming = True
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
                content: Any = m["content"]
                if m.get("images"):
                    content = [{"type": "text", "text": m["content"]}] + [
                        {"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['data']}"}}
                        for i in m["images"]
                    ]
                messages.append({"role": "user", "content": content})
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
        if request.logprobs:
            body["logprobs"] = True
        if request.stream and not request.tools:
            return self._stream(request, body)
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
            cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            token_logprobs=_logprobs([choice]),
        )

    def _stream(self, request: ModelRequest, body: dict[str, Any]) -> ModelResponse:
        body = {**body, "stream": True, "stream_options": {"include_usage": True}}
        events, first = http_sse(self._url("/chat/completions"), self._headers(), body, request.timeout)
        choices = [e["choices"][0] for e in events if e.get("choices")]
        if not choices:
            raise ProviderError("bad_response", "The stream has no choices")
        usage: dict[str, Any] = next((e["usage"] for e in reversed(events) if e.get("usage")), {})
        return ModelResponse(
            text="".join((c.get("delta") or {}).get("content") or "" for c in choices),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            usage_source="provider" if usage.get("prompt_tokens") is not None else "unavailable",
            finish_reason=next((c["finish_reason"] for c in reversed(choices) if c.get("finish_reason")), ""),
            model=next((e["model"] for e in events if e.get("model")), request.model),
            request_id=str(events[0].get("id", "")),
            cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
            ttft_ms=first,
            token_logprobs=_logprobs(choices),
        )

    def test_connection(self) -> dict[str, Any]:
        data, _ = http_json("GET", self._url("/models"), self._headers(), None, 15)
        models = sorted(str(m.get("id")) for m in data.get("data", []) if isinstance(m, dict) and m.get("id"))
        return {"detail": f"Connected. {len(models)} models available.", "models": models[:200]}


def _logprobs(choices: list[dict[str, Any]]) -> list[tuple[str, float]] | None:
    items = [i for c in choices for i in ((c.get("logprobs") or {}).get("content") or [])]
    return [(str(i["token"]), float(i["logprob"])) for i in items] or None


class OpenAICompatibleAdapter(OpenAIAdapter):
    name = "openai_compatible"
    default_url = ""
    token_parameter = "max_tokens"  # noqa: S105
