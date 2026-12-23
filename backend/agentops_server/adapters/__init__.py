"""Provider registry. Add an adapter here, or publish one through the 'agentops.providers' entry-point group."""

from __future__ import annotations

from importlib.metadata import entry_points
from typing import Any

from .anthropic import AnthropicAdapter
from .base import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall
from .gemini import GeminiAdapter
from .http_provider import HttpAdapter
from .openai_compat import OpenAIAdapter, OpenAICompatibleAdapter
from .synthetic import SyntheticAdapter

ADAPTERS: dict[str, type[ProviderAdapter]] = {
    a.name: a
    for a in (
        SyntheticAdapter,
        OpenAIAdapter,
        AnthropicAdapter,
        GeminiAdapter,
        OpenAICompatibleAdapter,
        HttpAdapter,
    )
}
for _ep in entry_points(group="agentops.providers"):
    ADAPTERS.setdefault(_ep.name, _ep.load())

PROVIDER_INFO: list[dict[str, Any]] = [
    {
        "id": "openai",
        "name": "OpenAI",
        "category": "model",
        "description": "OpenAI models through the Chat Completions API.",
        "needs_key": True,
        "needs_url": False,
        "docs": "https://platform.openai.com/docs/api-reference/chat",
    },
    {
        "id": "anthropic",
        "name": "Anthropic Claude",
        "category": "model",
        "description": "Claude models through the Messages API.",
        "needs_key": True,
        "needs_url": False,
        "docs": "https://platform.claude.com/docs/en/api/messages",
    },
    {
        "id": "gemini",
        "name": "Google Gemini",
        "category": "model",
        "description": "Gemini models through the generateContent API.",
        "needs_key": True,
        "needs_url": False,
        "docs": "https://ai.google.dev/gemini-api/docs",
    },
    {
        "id": "openai_compatible",
        "name": "Open-weight model server",
        "category": "model",
        "description": "Ollama, vLLM, LM Studio, llama.cpp or any other server with an OpenAI-style API.",
        "needs_key": False,
        "needs_url": True,
        "docs": "https://docs.ollama.com/openai",
    },
    {
        "id": "http",
        "name": "Custom HTTP provider",
        "category": "model",
        "description": "Any service that accepts the small JSON contract in the provider guide.",
        "needs_key": False,
        "needs_url": True,
        "docs": "",
    },
]


def get_adapter(provider: str, base_url: str = "", secret: str | None = None) -> ProviderAdapter:
    if provider not in ADAPTERS:
        raise ProviderError("invalid_request", f"Unknown provider '{provider}'")
    return ADAPTERS[provider](base_url, secret)


__all__ = [
    "ADAPTERS",
    "PROVIDER_INFO",
    "ModelRequest",
    "ModelResponse",
    "ProviderAdapter",
    "ProviderError",
    "ToolCall",
    "get_adapter",
]
