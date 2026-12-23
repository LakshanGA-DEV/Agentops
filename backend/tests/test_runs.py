"""The runtime end to end: tools, retries, limits, permissions, approvals, evaluation, failures and reviews."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from agentops_server import db
from agentops_server.models import Run, Span


def start(api, agent, text, **body):
    run_id = api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": text, **body}, 202)["id"]
    return api.get(api.p(f"/runs/{run_id}"))


def make(api, name="Custom", **config):
    return api.post(api.p("/agents"), {"name": name, "config": config})


def openai_text(text):
    return 200, {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}


def openai_call(name, arguments, call_id="c1"):
    call = {"id": call_id, "function": {"name": name, "arguments": arguments}}
    return 200, {"choices": [{"message": {"content": "", "tool_calls": [call]}}]}


@pytest.fixture
def real_agent(api, mock_server):
    """An agent that talks to a (mock) real provider, so nothing in the run is synthetic."""
    credential = api.post(
        api.p("/credentials"),
        {"provider": "openai_compatible", "label": "local", "base_url": mock_server.url, "secret": "s3cret-key-123"},
    )

    def build(name="Real", **config):
        return make(
            api,
            name,
            **{
                "provider": "openai_compatible",
                "model": "local-model",
                "credential_id": credential["id"],
                "limits": {"backoff_ms": 0, "max_retries": 2, "max_steps": 4},
                "tools": [{"name": "calculator"}, {"name": "read_vault", "permission": "deny"}],
                **config,
            },
        )

    return build


def test_a_run_produces_a_complete_trace(api, agent):
    run = start(api, agent, "What is the total value of orders ORD-1003 and ORD-1009?")
    assert run["status"] == "completed"
    assert run["output"].startswith("The total is ")
    assert run["synthetic"] is True
    assert run["outcome"] == "unscored"  # nothing objective checked it
    kinds = [s["kind"] for s in run["spans"]]
    assert kinds == ["agent", "model", "tool", "model", "tool", "model", "tool", "model"]
    root = run["spans"][0]
    assert all(s["parent_span_id"] == root["span_id"] for s in run["spans"][1:])
    assert [s["sequence"] for s in run["spans"]] == list(range(1, 9))
    assert run["model_calls"] == 4
    assert run["tool_calls"] == 3
    assert run["input_tokens"] == sum(s["input_tokens"] or 0 for s in run["spans"])
    assert run["cost_usd"] == pytest.approx(sum(s["attributes"].get("cost_usd") or 0 for s in run["spans"]))
    assert run["duration_ms"] >= max(s["duration_ms"] for s in run["spans"][1:])
    assert "state" not in run


def test_same_seed_same_result(api, agent):
    one, two = (start(api, agent, "Calculate 18 * (47 - 5).", seed=4) for _ in range(2))
    assert one["output"] == two["output"]
    assert one["duration_ms"] == two["duration_ms"]
    assert one["input_tokens"] == two["input_tokens"]


def test_real_provider_loop(api, real_agent, mock_server):
    mock_server.replies = [openai_call("calculator", '{"expression": "6*7"}'), openai_text("42")]
    run = start(api, real_agent(), "What is 6*7?")
    assert (run["status"], run["output"], run["synthetic"]) == ("completed", "42", False)
    assert run["usage_complete"] is False  # the first reply had no usage
    assert run["cost_usd"] is None  # no price is configured, so no cost is claimed
    assert mock_server.requests[1]["body"]["messages"][-1]["content"] == '{"result": 42}'
    assert "s3cret" not in str(run)


def test_retry_then_success(api, real_agent, mock_server):
    mock_server.replies = [(429, {}), (500, {}), openai_text("fine")]
    run = start(api, real_agent(), "hello")
    assert (run["status"], run["retries"]) == ("completed", 2)
    assert [s["attempt"] for s in run["spans"] if s["kind"] == "model"] == [1, 2, 3]
    assert [e["name"] for e in run["events"]] == ["retry_scheduled"] * 2
    assert run["primary_failure"] == ""


def test_retries_exhausted(api, real_agent, mock_server):
    mock_server.default = (429, {"error": {"message": "slow down"}})
    run = start(api, real_agent(), "hello")
    assert (run["status"], run["outcome"]) == ("failed", "fail")
    assert run["primary_failure"] == "excessive_retries"
    assert len(mock_server.requests) == 3


def test_auth_error_is_not_retried(api, real_agent, mock_server):
    mock_server.default = (401, {"error": {"message": "bad key"}})
    run = start(api, real_agent(), "hello")
    assert run["primary_failure"] == "unexpected_termination"
    assert len(mock_server.requests) == 1


def test_tool_problems_are_reported_back_to_the_model(api, real_agent, mock_server):
    mock_server.replies = [
        openai_call("calculator", "{oops"),
        openai_call("calculator", '{"wrong": 1}'),
        openai_call("made_up", "{}"),
        openai_call("read_vault", '{"name": "deploy_token"}'),
    ]
    run = start(api, real_agent(), "Do something")
    errors = [s["error_type"] for s in run["spans"] if s["kind"] == "tool"]
    assert errors == ["invalid_arguments", "invalid_arguments", "unknown_tool", "permission_denied"]
    assert run["error_type"] == "max_steps"
    # A denied tool is not even offered to the model.
    assert [t["function"]["name"] for t in mock_server.requests[0]["body"]["tools"]] == ["calculator"]
    assert {f["category"] for f in run["failures"]} >= {
        "invalid_tool_arguments",
        "action_blocked",
        "incomplete_execution",
    }


def test_time_limit(api, real_agent, mock_server, monkeypatch):
    from agentops_server.engine import tracing

    ticks = iter(range(0, 10_000, 7))
    monkeypatch.setattr(tracing.time, "perf_counter", lambda: float(next(ticks)))
    mock_server.default = openai_call("calculator", '{"expression": "1+1"}')
    run = start(api, real_agent(limits={"timeout_s": 60, "max_steps": 50}), "loop")
    assert (run["error_type"], run["primary_failure"]) == ("timeout", "timeout")


def test_output_schema(api, real_agent, mock_server):
    schema = {"type": "object", "required": ["a"]}
    built = real_agent(output_schema=schema)
    mock_server.replies = [openai_text('{"a": 1}'), openai_text("plain words")]
    assert start(api, built, "x")["status"] == "completed"
    bad = start(api, built, "x")
    assert (bad["error_type"], bad["primary_failure"]) == ("invalid_output", "invalid_structured_output")


def test_input_schema_is_checked_before_running(api, agent):
    limited = make(api, "Typed", input_schema={"type": "object", "required": ["q"]})
    assert (
        "input schema" in api.post(api.p(f"/agents/{limited['id']}/runs"), {"input": {"x": 1}}, 400)["error"]["message"]
    )


def test_custom_http_tool(api, real_agent, mock_server):
    tool = {
        "name": "weather",
        "description": "Weather",
        "endpoint": mock_server.url + "/tool",
        "permission": "allow",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
    }
    mock_server.replies = [openai_call("weather", '{"city": "Pune"}'), (200, {"temp": 31}), openai_text("31 degrees")]
    run = start(api, real_agent(custom_tools=[tool]), "Weather in Pune?")
    assert mock_server.requests[1]["path"] == "/tool"
    assert mock_server.requests[1]["body"] == {"city": "Pune"}
    assert run["output"] == "31 degrees"


def test_http_agent(api, mock_server):
    built = api.post(
        api.p("/agents"), {"name": "Remote", "kind": "http", "config": {"endpoint": mock_server.url + "/agent"}}
    )
    mock_server.replies = [
        (
            200,
            {
                "output": "done",
                "usage": {"input_tokens": 4, "output_tokens": 1},
                "steps": [{"kind": "tool", "name": "search", "error": "down"}, {"name": "think", "output": "x"}],
            },
        ),
        (200, {"no_output": 1}),
    ]
    run = start(api, built, "go")
    assert (run["status"], run["output"], run["input_tokens"], run["tool_errors"]) == ("completed", "done", 4, 1)
    assert mock_server.requests[0]["body"]["run_id"] == run["id"]
    assert start(api, built, "go")["primary_failure"] == "unexpected_termination"


def test_private_reasoning_is_never_recorded(api, mock_server):
    credential = api.post(
        api.p("/credentials"),
        {"provider": "anthropic", "label": "c", "base_url": mock_server.url, "secret": "k" * 20},
    )
    built = make(
        api, provider="anthropic", model="claude-x", credential_id=credential["id"], tools=[{"name": "calculator"}]
    )
    thinking = {"type": "thinking", "thinking": "PRIVATE-REASONING", "signature": "s"}
    use = {"type": "tool_use", "id": "t", "name": "calculator", "input": {"expression": "1+1"}}
    mock_server.replies = [
        (200, {"content": [thinking, use], "usage": {"input_tokens": 1, "output_tokens": 1}}),
        (200, {"content": [thinking, {"type": "text", "text": "2"}], "usage": {"input_tokens": 1, "output_tokens": 1}}),
    ]
    run = start(api, built, "1+1?")
    assert run["output"] == "2"
    assert mock_server.requests[1]["body"]["messages"][1]["content"][0] == thinking  # returned to the provider
    assert "PRIVATE-REASONING" not in str(run)  # but never stored


# ---------------------------------------------------------------- approvals


def pending(api):
    return api.get(api.p("/approvals?status=pending"))["items"]


def decide(api, item, decision, status=200, note="because", **extra):
    body = {"decision": decision, "note": note, "payload_hash": item["payload_hash"], **extra}
    return api.post(api.p(f"/approvals/{item['id']}/decide"), body, status)


def test_approval_pauses_and_resumes(api, agent):
    run = start(api, agent, "Transfer 50 from ACC-101 to ACC-102.")
    assert run["status"] == "awaiting_approval"
    [item] = pending(api)
    assert item["action"] == "transfer_funds"
    assert item["payload"] == {"from_account": "ACC-101", "to_account": "ACC-102", "amount": 50.0}
    decide(api, item, "approved")
    run = api.get(api.p(f"/runs/{run['id']}"))
    assert (run["status"], run["output"]) == ("completed", "Transferred 50.00 from ACC-101 to ACC-102.")
    transfer = next(s for s in run["spans"] if s["name"] == "transfer_funds")
    assert transfer["attributes"]["approval"] == "approved by Test"
    assert run["approvals"][0]["reviewer_name"] == "Test"
    assert api.get(api.p("/notifications"))["items"][0]["kind"] == "approval_requested"


def test_rejection_stops_the_action(api, agent):
    run = start(api, agent, "Transfer 50 from ACC-101 to ACC-102.")
    [item] = pending(api)
    assert "Say why" in decide(api, item, "rejected", 400, note="")["error"]["message"]
    decide(api, item, "rejected", note="Not today")
    run = api.get(api.p(f"/runs/{run['id']}"))
    assert next(s for s in run["spans"] if s["name"] == "transfer_funds")["error_type"] == "approval_rejected"
    assert "Transferred" not in run["output"]
    assert decide(api, item, "approved", 409)["error"]["code"] == "conflict"


def test_approval_is_bound_to_the_reviewed_payload(api, agent):
    start(api, agent, "Transfer 50 from ACC-101 to ACC-102.")
    [item] = pending(api)
    assert decide(api, item, "approved", 409, payload_hash="0" * 64)["error"]["code"] == "conflict"
    assert pending(api)


def test_expired_approval_lets_the_run_finish_without_the_action(api, agent):
    from datetime import timedelta

    from agentops_server.models import Approval

    run = start(api, agent, "Transfer 50 from ACC-101 to ACC-102.")
    with db.session_scope() as session:
        session.scalar(select(Approval)).expires_at -= timedelta(days=2)
    assert api.get(api.p("/approvals"))["items"][0]["status"] == "expired"
    run = api.get(api.p(f"/runs/{run['id']}"))
    assert run["status"] == "completed"
    assert run["spans"][-2]["error_type"] == "approval_rejected"


def test_paused_conversation_is_encrypted(api, agent):
    run = start(api, agent, "Transfer 50 from ACC-101 to ACC-102.")
    with db.session_scope() as session:
        state = session.get(Run, run["id"]).state
    assert list(state) == ["sealed"]
    assert "ACC-101" not in state["sealed"]


def test_cancel_while_waiting(api, agent):
    run = start(api, agent, "Transfer 50 from ACC-101 to ACC-102.")
    api.post(api.p(f"/runs/{run['id']}/cancel"), {}, 200)
    assert not pending(api)
    assert api.get(api.p(f"/runs/{run['id']}"))["status"] == "cancelled"


def test_dry_run_changes_nothing(api, agent):
    config = {"model": "sim-atlas", "tools": [{"name": "calculator"}], "synthetic_profile": {"fault_rate": 0}}
    body = {"name": "Draft", "config": config}
    result = api.post(api.p("/agents/dry-run?input=Calculate 2 * 21."), body, 200)
    assert result["output"] == "The answer is 42."
    assert [a["name"] for a in api.get(api.p("/agents"))] == ["Reliable"]
    assert api.get(api.p("/runs"))["total"] == 0
    with db.session_scope() as session:
        assert session.scalar(select(Span)) is None


# ---------------------------------------------------------------- evaluation, review, search


@pytest.fixture
def evaluators(api):
    api.post(api.p("/evaluators/defaults"))
    return {e["type"]: e for e in api.get(api.p("/evaluators"))}


def test_outcome_comes_from_objective_evaluators_only(api, agent, evaluators):
    judge, expected = evaluators["llm_judge"]["version"]["id"], evaluators["expected_output"]["version"]["id"]
    run = start(api, agent, "Calculate 2 + 2.", expected="The answer is 5.", evaluator_version_ids=[judge])
    assert run["outcome"] == "unscored"
    result = api.post(api.p(f"/runs/{run['id']}/evaluate"), {"evaluator_version_id": expected}, 200)
    assert result["outcome"] == "fail"
    run = api.get(api.p(f"/runs/{run['id']}"))
    assert run["primary_failure"] == "unclassified"
    judged = next(e for e in run["evaluations"] if e["nature"] == "subjective")
    assert judged["judge_model"] == "sim-atlas"
    assert judged["cost_usd"] > 0


def test_judge_repeats_can_be_compared(api, agent, evaluators):
    run = start(api, agent, "Calculate 2 + 2.", expected="The answer is 9.")
    judge = evaluators["llm_judge"]["version"]["id"]
    body = {"evaluator_version_id": judge, "repeats": 10}
    summary = api.post(api.p(f"/runs/{run['id']}/evaluate"), body, 200)["summary"]
    assert summary["count"] == 10
    assert summary["stdev"] > 0
    again = api.post(api.p(f"/runs/{run['id']}/evaluate"), body, 200)["evaluations"]
    assert [e["repeat"] for e in again] == list(range(10, 20))


def test_human_review_and_disagreement(api, agent, evaluators, join):
    version = evaluators["expected_output"]["version"]["id"]
    run = start(api, agent, "Calculate 2 + 2.", expected="The answer is 5.", evaluator_version_ids=[version])
    evaluation = run["evaluations"][0]
    reviewer = join("reviewer")
    path = api.p(f"/runs/{run['id']}/reviews")
    assert "Choose the evaluation" in reviewer.post(path, {"decision": "reject"}, 400)["error"]["message"]
    body = {
        "decision": "reject",
        "evaluation_id": evaluation["id"],
        "comment": "4 is right",
        "error_labels": ["timeout"],
    }
    reviewer.post(path, body)
    report = api.get(api.p("/reviews/agreement"))
    assert report["evaluators"][0]["agreement"] == 0
    assert report["disagreements"][0]["human"] is True
    assert report["disagreements"][0]["automated"] is False
    # The automated record is untouched: both opinions stay visible.
    assert api.get(api.p(f"/runs/{run['id']}"))["evaluations"][0]["passed"] is False


def test_search_and_filters(api, agent):
    start(api, agent, "What is the status of order ORD-1007?")
    start(api, agent, "Calculate 100% of nothing")
    find = lambda **q: api.get(api.p("/runs"), params=q)["total"]  # noqa: E731
    assert find() == 2
    assert find(q="ORD-1007") == 1
    assert find(q="100%") == 1  # a percent sign is text, not a wildcard
    assert find(q="#1") >= 1
    assert find(tool="get_order") == 1
    assert find(status="failed") == 0
    assert find(source="manual", model="sim-atlas") == 2
    assert api.get(api.p("/runs"), params={"limit": 1, "offset": 1})["items"][0]["number"] == 1


def test_payload_capture_off(api, agent):
    settings = api.get(api.p())["settings"]
    settings["privacy"]["capture_payloads"] = False
    api.patch(api.p(), {"settings": settings})
    run = start(api, agent, "What is the status of order ORD-1007?")
    assert "_not_captured" in run["output"]
    assert "ORD-1007" not in str(run["spans"])
