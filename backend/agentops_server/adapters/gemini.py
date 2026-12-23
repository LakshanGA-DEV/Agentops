"""Google Gemini generateContent API."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from .base import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall, http_json, parse_arguments


class GeminiAdapter(ProviderAdapter):
    name = "gemini"
    supports_images = True
    default_url = "https://generativelanguage.googleapis.com/v1beta"

    def _headers(self) -> dict[str, str]:
        if not self.secret:
            raise ProviderError("auth", "Gemini needs an API key")
        return {"x-goog-api-key": self.secret}  # a header, so the key never appears in a URL or access log

    def complete(self, request: ModelRequest) -> ModelResponse:
        contents: list[dict[str, Any]] = []
        for m in request.messages:
            if m["role"] == "assistant":
                # Native parts carry thought signatures, which Gemini requires back unchanged and in order.
                parts = m.get("native")
                if not parts:
                    parts = [{"text": m["content"]}] if m.get("content") else []
                    parts += [
                        {"functionCall": {"name": c["name"], "args": c["arguments"] or {}}}
                        for c in m.get("tool_calls") or []
                    ]
                contents.append({"role": "model", "parts": parts})
            elif m["role"] == "tool":
                response: dict[str, Any] = {"name": m["name"], "response": {"result": m["content"]}}
                if not m["tool_call_id"].startswith("local_"):
                    response["id"] = m["tool_call_id"]
                part = {"functionResponse": response}
                last = contents[-1] if contents else None
                if last and last["role"] == "user" and "functionResponse" in last["parts"][0]:
                    last["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part]})
            else:
                images = [{"inlineData": {"mimeType": i["mime"], "data": i["data"]}} for i in m.get("images") or []]
                contents.append({"role": "user", "parts": [*images, {"text": m["content"]}]})
        config: dict[str, Any] = {"maxOutputTokens": request.max_tokens}
        if request.temperature is not None:
            config["temperature"] = request.temperature
        if request.seed is not None:
            config["seed"] = request.seed
        body: dict[str, Any] = {"contents": contents, "generationConfig": config}
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        if request.tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": t["name"], "description": t["description"], "parametersJsonSchema": t["parameters"]}
                        for t in request.tools
                    ]
                }
            ]
        url = f"{self.base_url or self.default_url}/models/{quote(request.model, safe='')}:generateContent"
        data, _ = http_json("POST", url, self._headers(), body, request.timeout)
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise ProviderError("bad_response", f"Gemini returned no answer: {reason}")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        calls = []
        for i, part in enumerate(parts):
            if "functionCall" in part:
                call = part["functionCall"]
                arguments, raw = parse_arguments(call.get("args") or {})
                calls.append(ToolCall(call.get("id") or f"local_{i}", call.get("name", ""), arguments, raw))
        usage = data.get("usageMetadata") or {}
        output = usage.get("candidatesTokenCount")
        if output is not None:
            output += usage.get("thoughtsTokenCount") or 0
        return ModelResponse(
            text="".join(p.get("text", "") for p in parts if not p.get("thought")),
            tool_calls=calls,
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=output,
            usage_source="provider" if usage.get("promptTokenCount") is not None else "unavailable",
            finish_reason=candidates[0].get("finishReason") or "",
            model=data.get("modelVersion") or request.model,
            request_id=data.get("responseId", ""),
            cached_tokens=usage.get("cachedContentTokenCount"),
            native=json.loads(json.dumps(parts)),
        )

    def test_connection(self) -> dict[str, Any]:
        data, _ = http_json(
            "GET", (self.base_url or self.default_url) + "/models?pageSize=200", self._headers(), None, 15
        )
        models = [
            str(m.get("name", "")).removeprefix("models/")
            for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
        return {"detail": f"Connected. {len(models)} models available.", "models": models}
