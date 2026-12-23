"""Provider adapters against a local mock server: exact request shapes, response parsing and error handling."""

from __future__ import annotations

import pytest

from agentops_server.adapters import ModelRequest, ProviderError, get_adapter
from agentops_server.config import get_settings

TOOL = {"name": "lookup", "description": "Look up", "parameters": {"type": "object", "properties": {}}}
HISTORY = [
    {"role": "user", "content": "hi"},
    {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": "c1", "name": "lookup", "arguments": {"a": 1}, "raw_arguments": '{"a": 1}'}],
    },
    {"role": "tool", "tool_call_id": "c1", "name": "lookup", "content": "result"},
]


def request(**kw):
    return ModelRequest(model="m-1", messages=HISTORY, system="sys", tools=[TOOL], temperature=0.2, seed=5, **kw)


def openai_reply(**message):
    return {
        "id": "x",
        "model": "m-1-2026",
        "choices": [{"message": {"content": None, **message}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 3},
    }


def test_openai(mock_server):
    call = {"id": "c2", "type": "function", "function": {"name": "lookup", "arguments": '{"q": "x"}'}}
    mock_server.replies = [(200, openai_reply(tool_calls=[call]))]
    response = get_adapter("openai", mock_server.url + "/v1", "key").complete(request(max_tokens=77))
    sent = mock_server.requests[0]
    assert sent["path"] == "/v1/chat/completions"
    assert sent["headers"]["authorization"] == "Bearer key"
    assert sent["headers"]["host"] == mock_server.url.removeprefix("http://")
    body = sent["body"]
    assert body["max_completion_tokens"] == 77
    assert "max_tokens" not in body
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool"]
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"a": 1}'
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "result"}
    assert body["tools"][0] == {"type": "function", "function": TOOL}
    assert (response.input_tokens, response.output_tokens, response.model) == (11, 3, "m-1-2026")
    assert response.tool_calls[0].arguments == {"q": "x"}


def test_openai_compatible_without_usage(mock_server):
    reply = openai_reply(content="hello")
    del reply["usage"]
    mock_server.replies = [(200, reply)]
    response = get_adapter("openai_compatible", mock_server.url).complete(request())
    assert "max_tokens" in mock_server.requests[0]["body"]
    assert "authorization" not in mock_server.requests[0]["headers"]
    assert response.input_tokens is None  # never invented
    assert response.usage_source == "unavailable"


def test_malformed_tool_arguments_are_kept_as_text(mock_server):
    call = {"id": "c", "function": {"name": "lookup", "arguments": "{not json"}}
    mock_server.replies = [(200, openai_reply(tool_calls=[call]))]
    result = get_adapter("openai", mock_server.url, "k").complete(request()).tool_calls[0]
    assert result.arguments is None
    assert result.raw_arguments == "{not json"


ANTHROPIC = {
    "id": "msg_1",
    "model": "claude-x",
    "stop_reason": "tool_use",
    "content": [
        {"type": "thinking", "thinking": "private", "signature": "s"},
        {"type": "text", "text": "Let me look."},
        {"type": "tool_use", "id": "t1", "name": "lookup", "input": {"q": 1}},
    ],
    "usage": {"input_tokens": 10, "output_tokens": 4, "cache_read_input_tokens": 90},
}


def test_anthropic(mock_server):
    mock_server.replies = [(200, ANTHROPIC)]
    response = get_adapter("anthropic", mock_server.url, "key").complete(request())
    sent = mock_server.requests[0]
    assert sent["path"] == "/v1/messages"
    assert sent["headers"]["x-api-key"] == "key"
    assert sent["headers"]["anthropic-version"] == "2026-10-21"
    body = sent["body"]
    # This API version answers 400 when a sampling parameter is present.
    assert not {"temperature", "top_p", "top_k", "seed"} & set(body)
    assert response.ignored_parameters == ["temperature", "seed"]
    assert body["system"] == "sys"
    assert body["tools"][0]["input_schema"] == TOOL["parameters"]
    assert body["messages"][1]["content"] == [{"type": "tool_use", "id": "c1", "name": "lookup", "input": {"a": 1}}]
    assert body["messages"][2]["content"][0]["type"] == "tool_result"
    assert response.text == "Let me look."
    assert response.input_tokens == 100
    assert response.native == ANTHROPIC["content"]


def test_anthropic_older_version_still_sends_temperature(mock_server, monkeypatch):
    monkeypatch.setenv("AGENTOPS_ANTHROPIC_VERSION", "2023-06-01")
    get_settings.cache_clear()
    mock_server.replies = [(200, ANTHROPIC)]
    get_adapter("anthropic", mock_server.url, "key").complete(request())
    assert mock_server.requests[0]["body"]["temperature"] == 0.2


def test_anthropic_groups_parallel_tool_results(mock_server):
    mock_server.replies = [(200, ANTHROPIC)]
    messages = [*HISTORY, {"role": "tool", "tool_call_id": "c9", "name": "lookup", "content": "second"}]
    get_adapter("anthropic", mock_server.url, "k").complete(ModelRequest(model="m", messages=messages))
    sent = mock_server.requests[0]["body"]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert len(sent[2]["content"]) == 2


def test_gemini_returns_native_parts_with_signatures(mock_server):
    parts = [
        {"thought": True, "text": "private"},
        {"functionCall": {"name": "lookup", "args": {"q": 1}, "id": "g1"}, "thoughtSignature": "sig"},
    ]
    mock_server.replies = [
        (
            200,
            {
                "candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 2, "thoughtsTokenCount": 5},
                "modelVersion": "gemini-x",
            },
        )
    ] * 2
    adapter = get_adapter("gemini", mock_server.url, "key")
    first = adapter.complete(ModelRequest(model="gem/x", messages=[{"role": "user", "content": "hi"}], tools=[TOOL]))
    sent = mock_server.requests[0]
    assert sent["path"] == "/models/gem%2Fx:generateContent"
    assert sent["headers"]["x-goog-api-key"] == "key"
    assert "key" not in sent["path"]
    assert sent["body"]["tools"][0]["functionDeclarations"][0]["parametersJsonSchema"] == TOOL["parameters"]
    assert first.text == ""  # thoughts are never shown as output
    assert first.output_tokens == 7
    history = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "", "native": first.native, "tool_calls": [vars(first.tool_calls[0])]},
        {"role": "tool", "tool_call_id": "g1", "name": "lookup", "content": "r"},
    ]
    adapter.complete(ModelRequest(model="g", messages=history))
    contents = mock_server.requests[1]["body"]["contents"]
    assert contents[1]["parts"] == parts
    assert contents[2]["parts"][0]["functionResponse"] == {"name": "lookup", "id": "g1", "response": {"result": "r"}}


def test_gemini_blocked_prompt(mock_server):
    mock_server.replies = [(200, {"promptFeedback": {"blockReason": "SAFETY"}})]
    with pytest.raises(ProviderError, match="SAFETY"):
        get_adapter("gemini", mock_server.url, "k").complete(request())


def test_custom_http_provider(mock_server):
    mock_server.replies = [
        (200, {"text": "hi", "tool_calls": [{"name": "lookup", "arguments": {"a": 1}}], "usage": {"input_tokens": 3}})
    ]
    response = get_adapter("http", mock_server.url, "tok").complete(request())
    assert (response.text, response.input_tokens, response.output_tokens) == ("hi", 3, None)
    assert "native" not in str(mock_server.requests[0]["body"])
    mock_server.replies = [(200, {"unexpected": 1})]
    with pytest.raises(ProviderError, match="'text'"):
        get_adapter("http", mock_server.url).complete(request())


@pytest.mark.parametrize(
    ("status", "body", "kind", "retryable"),
    [
        (401, {"error": {"message": "bad key sk-proj-" + "a1B2" * 8}}, "auth", False),
        (429, {"error": {"message": "slow down"}}, "rate_limit", True),
        (500, b"<html>oops</html>", "server", True),
        (504, {}, "timeout", True),
        (400, {"error": {"message": "maximum context length exceeded"}}, "context_length", False),
        (400, {"error": "nope"}, "invalid_request", False),
        (302, {}, "invalid_request", False),
        (200, b"not json", "bad_response", False),
        (200, {"choices": []}, "bad_response", False),
    ],
)
def test_error_mapping(mock_server, status, body, kind, retryable):
    mock_server.replies = [(status, body)]
    with pytest.raises(ProviderError) as info:
        get_adapter("openai", mock_server.url, "k").complete(request())
    assert (info.value.kind, info.value.retryable) == (kind, retryable)
    assert "a1B2a1B2" not in info.value.message  # an echoed key is redacted
    assert len(mock_server.requests) == 1  # redirects are not followed


def test_private_addresses_are_refused_by_default():
    with pytest.raises(ProviderError, match="private"):
        get_adapter("openai_compatible", "http://127.0.0.1:9/v1").complete(request())


def test_connection_tests(mock_server):
    mock_server.replies = [(200, {"data": [{"id": "b"}, {"id": "a"}]})]
    assert get_adapter("openai", mock_server.url, "k").test_connection()["models"] == ["a", "b"]
    mock_server.replies = [(200, {"models": [{"name": "models/g", "supportedGenerationMethods": ["generateContent"]}]})]
    assert get_adapter("gemini", mock_server.url, "k").test_connection()["models"] == ["g"]
    for provider in ("anthropic", "gemini"):
        with pytest.raises(ProviderError, match="needs an API key"):
            get_adapter(provider, mock_server.url).test_connection()
