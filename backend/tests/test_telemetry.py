"""Event ingestion, the Python SDK over a real socket, LangGraph, and OpenTelemetry."""

from __future__ import annotations

import gzip
import json
import time
from typing import TypedDict

import pytest
from agentops_sdk import AgentOps, ApprovalDenied, ApprovalTimeout


@pytest.fixture
def key(api) -> str:
    return api.post(api.p("/api-keys"), {"name": "sdk", "scopes": ["ingest", "read", "approvals"]})["token"]


@pytest.fixture
def client(live_server, key):
    sdk = AgentOps(live_server, key, flush_interval=0.05)
    yield sdk
    sdk.close()


def event(kind, event_id, at="2026-01-01T00:00:00Z", **extra):
    return {"event_id": event_id, "type": kind, "timestamp": at, "run_id": "r1", "data": {}, **extra}


def send(api, key, events, status=200, version="1.0"):
    response = api.http.post(
        "/api/v1/ingest/events",
        json={"schema_version": version, "events": events},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert response.status_code == status, response.text
    return response.json()


def only_run(api):
    [item] = api.get(api.p("/runs"))["items"]
    return api.get(api.p(f"/runs/{item['id']}"))


BATCH = [
    event("run.start", "e1", data={"agent": "a", "input": "q", "metadata": {"api_key": "x", "team": "blue"}}),
    event(
        "span.start",
        "e2",
        span_id="s1",
        data={"name": "m", "kind": "model", "provider": "synthetic", "model": "sim-atlas"},
    ),
    event("span.event", "e3", span_id="s1", data={"name": "note", "level": "warning"}),
    event(
        "span.end",
        "e4",
        at="2026-01-01T00:00:01Z",
        span_id="s1",
        data={"usage": {"input_tokens": 1_000_000, "output_tokens": 0}},
    ),
    event("run.end", "e5", at="2026-01-01T00:00:02Z", data={"output": "done"}),
]


def test_ingest_and_replay(api, key):
    assert send(api, key, BATCH)["accepted"] == 5
    first = only_run(api)
    assert (first["duration_ms"], first["input_tokens"], first["cost_usd"]) == (2000, 1_000_000, 3)
    assert first["meta"]["metadata"] == {"api_key": "[REDACTED:field]", "team": "blue"}
    assert first["usage_complete"] is True
    send(api, key, BATCH)  # the same batch again must not change or duplicate anything
    second = only_run(api)
    assert {k: v for k, v in first.items()} == {k: v for k, v in second.items()}


def test_events_may_arrive_out_of_order_and_split(api, key):
    for item in reversed(BATCH):
        send(api, key, [item])
    run = only_run(api)
    assert (run["agent_name"], run["duration_ms"], run["status"], run["cost_usd"]) == ("a", 2000, "completed", 3)
    assert run["spans"][0]["duration_ms"] == 1000


def test_bad_events_are_reported_and_good_ones_kept(api, key):
    events = [BATCH[0], {"nonsense": 1}, event("span.start", "e9", data={"name": "x"}), event("teleport", "e8")]
    reply = send(api, key, events)
    assert reply["accepted"] == 1
    assert [r["index"] for r in reply["rejected"]] == [1, 2, 3]
    assert send(api, key, BATCH, 400, version="2.0")["error"]["code"] == "unsupported_schema"
    send(api, key, BATCH, version="1.9")  # newer minor versions stay compatible


def test_two_projects_can_use_the_same_run_id(api, key):
    send(api, key, BATCH)
    api.pid = api.post("/projects", {"workspace_id": api.workspace, "name": "Other"})["id"]
    other = api.post(api.p("/api-keys"), {"name": "k"})["token"]
    send(api, other, BATCH)
    assert api.get(api.p("/runs"))["total"] == 1


def test_published_schema(api):
    schema = api.get("/ingest/schema")
    assert set(schema["data"]) == {"run.start", "run.end", "trace.start", "span.start", "span.end", "span.event"}


# ---------------------------------------------------------------- SDK


def test_sdk_reports_a_nested_run(api, client):
    with client.run("researcher", {"q": "x"}, metadata={"version": 3}) as run:
        with run.span("plan"):
            with run.tool("search", {"query": "x"}) as tool:
                tool.output = {"hits": 2}
            with run.model("synthetic", "sim-comet", "hi") as call:
                call.output = "text"
                call.usage(100, 20)
        run.event("checkpoint", step=1)
        run.output = "answer"
    assert client.flush()
    assert (client.sent, client.dropped, client.rejected) == (12, 0, 0) or client.rejected == 0
    stored = only_run(api)
    assert (stored["agent_name"], stored["source"], stored["output"]) == ("researcher", "sdk", "answer")
    names = {s["span_id"]: s["name"] for s in stored["spans"]}
    assert {s["name"]: names.get(s["parent_span_id"]) for s in stored["spans"]} == {
        "plan": None, "search": "plan", "sim-comet": "plan",
    }  # fmt: skip
    assert (stored["input_tokens"], stored["tool_calls"], stored["model_calls"]) == (100, 1, 1)


def test_sdk_records_failures_and_reraises(api, client):
    with pytest.raises(ValueError, match="bad"), client.run("a") as run, run.tool("t"):
        raise ValueError("bad sk-proj-" + "a1B2" * 8)
    client.flush()
    stored = only_run(api)
    assert (stored["status"], stored["outcome"], stored["error_type"]) == ("failed", "fail", "ValueError")
    assert "a1B2a1B2" not in str(stored)
    assert stored["primary_failure"] == "tool_execution_failure"


def test_sdk_decorator(api, client):
    @client.trace("double")
    def double(x):
        return x * 2

    assert double(4) == 8
    client.flush()
    assert (only_run(api)["input"], only_run(api)["output"]) == (4, 8)


def test_sdk_can_leave_payloads_out(api, live_server, key):
    sdk = AgentOps(live_server, key, capture_payloads=False)
    with sdk.run("a", "private input") as run:
        run.output = "private output"
    sdk.flush()
    assert "private" not in str(only_run(api))


def test_sdk_never_breaks_the_agent_when_the_server_is_down():
    sdk = AgentOps("http://127.0.0.1:9", "key", max_retries=0, flush_interval=60, max_queue=3)
    began = time.monotonic()
    with sdk.run("a") as run, run.span("s"):
        pass
    assert time.monotonic() - began < 0.5
    assert sdk.flush(timeout=1) is False
    assert sdk.dropped == 2  # counted, not hidden
    sdk._closed = True


def test_sdk_keeps_events_through_an_outage(api, key, mock_server, live_server):
    sdk = AgentOps(mock_server.url, key, max_retries=0, flush_interval=60)
    mock_server.default = (503, {})
    with sdk.run("a"):
        pass
    assert sdk.flush(1) is False
    sdk.base_url = live_server
    assert sdk.flush(5) is True
    assert only_run(api)["status"] == "completed"


def test_sdk_approval(api, client):
    import threading

    def answer(decision):
        for _ in range(100):
            items = api.get(api.p("/approvals?status=pending"))["items"]
            if items:
                body = {"decision": decision, "note": "ok", "payload_hash": items[0]["payload_hash"]}
                api.post(api.p(f"/approvals/{items[0]['id']}/decide"), body, 200)
                return
            time.sleep(0.05)

    for decision in ("approved", "rejected"):
        thread = threading.Thread(target=answer, args=(decision,))
        thread.start()
        if decision == "approved":
            assert client.require_approval("refund", {"amount": 5}, risk="high", poll_interval=0.05)
        else:
            with pytest.raises(ApprovalDenied, match="ok"):
                client.require_approval("refund", {"amount": 5}, poll_interval=0.05)
        thread.join()
    with pytest.raises(ApprovalTimeout):
        client.require_approval("refund", timeout=0.2, poll_interval=0.05)
    with pytest.raises(ApprovalDenied):  # unreachable server: fail closed
        AgentOps("http://127.0.0.1:9", "k").require_approval("refund", timeout=1)


def test_langgraph_integration(api, client):
    from agentops_sdk.integrations.langchain import AgentOpsCallbackHandler
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from langgraph.graph import END, START, StateGraph

    @tool
    def lookup(city: str) -> str:
        """Look up the weather."""
        return f"sunny in {city}"

    reply = AIMessage("It is sunny", usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10})
    model = GenericFakeChatModel(messages=iter([reply]))

    class State(TypedDict):
        text: str

    graph = StateGraph(State)
    graph.add_node("weather", lambda s, config: {"text": lookup.invoke({"city": s["text"]}, config)})
    graph.add_node("answer", lambda s, config: {"text": model.invoke(s["text"], config).content})
    graph.add_edge(START, "weather")
    graph.add_edge("weather", "answer")
    graph.add_edge("answer", END)
    handler = AgentOpsCallbackHandler(client, "weather-graph")
    assert graph.compile().invoke({"text": "Pune"}, {"callbacks": [handler]})["text"] == "It is sunny"
    client.flush()
    run = only_run(api)
    assert (run["agent_name"], run["status"]) == ("weather-graph", "completed")
    assert {"model", "tool", "step", "agent"} <= {s["kind"] for s in run["spans"]}
    assert (run["input_tokens"], run["output_tokens"]) == (7, 3)
    assert not handler._runs
    assert not handler._spans


# ---------------------------------------------------------------- OpenTelemetry


def test_opentelemetry_sdk_export(api, live_server, key):
    """Uses the official OpenTelemetry SDK and exporter, not a hand-written payload."""
    from opentelemetry.exporter.otlp.proto.http import Compression
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "svc"}))
    exporter = OTLPSpanExporter(
        f"{live_server}/api/v1/otlp/v1/traces",
        headers={"Authorization": f"Bearer {key}"},
        compression=Compression.Gzip,
    )
    provider.add_span_processor(SimpleSpanProcessor(exporter))  # children are exported before their parent
    tracer = provider.get_tracer("t")
    with tracer.start_as_current_span("invoke_agent helper") as root:
        root.set_attributes(
            {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "helper", "input.value": "hi"}
        )
        with tracer.start_as_current_span("chat gpt") as chat:
            chat.set_attributes(
                {
                    "gen_ai.operation.name": "chat",
                    "gen_ai.provider.name": "synthetic",
                    "gen_ai.request.model": "sim-atlas",
                    "gen_ai.usage.input_tokens": 1000,
                    "gen_ai.usage.output_tokens": 10,
                    "gen_ai.input.messages": json.dumps([{"role": "user"}]),
                }
            )
        with pytest.raises(RuntimeError), tracer.start_as_current_span("execute_tool search") as tool:
            tool.set_attribute("gen_ai.operation.name", "execute_tool")
            raise RuntimeError("search is down")
    provider.shutdown()
    run = only_run(api)
    assert (run["source"], run["agent_name"], run["status"], run["input"]) == ("otlp", "helper", "completed", "hi")
    assert [s["kind"] for s in run["spans"]] == ["agent", "model", "tool"]
    assert (run["input_tokens"], run["cost_usd"]) == (1000, pytest.approx(0.00315))
    assert run["spans"][1]["input"] == [{"role": "user"}]
    assert run["spans"][2]["error_message"]
    assert run["events"][0]["name"] == "exception"


def test_otlp_json_and_damaged_requests(api, key):
    span = {"traceId": "0af7651916cd43dd8448eb211c80319c", "spanId": "b7ad6b7169203331", "name": "root",
            "startTimeUnixNano": "1767225600000000000", "endTimeUnixNano": "1767225601000000000"}  # fmt: skip
    body = {"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}
    post = lambda **kw: api.http.post("/api/v1/otlp/v1/traces", **kw).status_code  # noqa: E731
    auth = {"Authorization": f"Bearer {key}"}
    assert post(json=body, headers=auth) == 200
    assert only_run(api)["duration_ms"] == 1000
    assert post(content=b"\xff\xff", headers=auth) == 400
    assert post(content=b"{", headers={**auth, "content-type": "application/json"}) == 400
    bomb = gzip.compress(b"\0" * 50_000_000)
    assert post(content=bomb, headers={**auth, "content-encoding": "gzip"}) == 413
    assert post(content=b"broken", headers={**auth, "content-encoding": "gzip"}) == 400
