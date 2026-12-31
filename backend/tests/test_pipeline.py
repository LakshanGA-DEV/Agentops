"""Checked data from another program: lossless files, provenance, the verdict lock, and the API-key routes."""

from __future__ import annotations

import random

import pytest
from sqlalchemy import update

from agentops_server import datasets
from agentops_server.db import get_engine
from agentops_server.models import Benchmark

SHA = "a" * 64
CASES = [
    {"key": "r-1", "input": "What is the status of order ORD-1001?", "expected": "Order ORD-1001 is delivered."},
    {"key": "r-2", "input": "Say hello", "expected": "something the agent will never say"},
]


def source(verdict="PASS", sha=SHA, **extra):
    return {"dataset_id": "library:vega/x", "version": "v1", "sha256": sha, "verdict": verdict, **extra}


@pytest.fixture
def key(api):
    """Requests with an API key only, without the browser session."""

    def make(*scopes):
        token = api.post(api.p("/api-keys"), {"name": "join", "scopes": list(scopes)})["token"]
        return {"headers": {"Authorization": f"Bearer {token}"}}

    return make


@pytest.fixture
def full(key):
    return key("datasets", "read", "run")


def pin(api, auth, status=201, **changes):
    body = {"name": "Weather", "cases": CASES, "provenance": source(), **changes}
    return api.post("/ci/datasets", body, status, **auth)


# ---------------------------------------------------------------- CSV without losses

TRICKY = [
    "-2", "+91 98", "=SUM(1,2)", "@user", "'-2", "'quoted", "''=1", " =1", "\t-3", "5", "5.0", "true", "null", "[1]", '{"a": 1}',
    "{not json", "a;b", "a,b|c", 'say "hi"', "two\nlines", "வணக்கம்", "json:expected",
]  # fmt: skip


@pytest.mark.parametrize("text", TRICKY)
def test_csv_keeps_text_exactly(text):
    cases, _ = datasets.validate_cases([{"input": text, "expected": text, "category": text, "tags": [text]}])
    back, problems = datasets.parse_file(datasets.csv_text(cases), "csv")
    assert problems == []
    assert datasets.validate_cases(back)[0] == cases


@pytest.mark.parametrize("value", [5, -2, 2.5, True, False, 0, [1, "2"], {"a": [None, -1]}, None])
def test_csv_keeps_the_type_of_the_expected_answer(value):
    cases, _ = datasets.validate_cases([{"input": "q", "expected": value, "criteria": {"tools": []}}])
    back = datasets.validate_cases(datasets.parse_file(datasets.csv_text(cases), "csv")[0])[0]
    assert back == cases
    assert type(back[0]["expected"]) is type(cases[0]["expected"])


def test_csv_keeps_random_datasets():
    rng = random.Random(4)
    values = [*TRICKY, 5, -2, 1.5, True, None, [1], {"k": "=1"}]
    for _ in range(200):
        raw = [
            {
                "key": f"{rng.choice(['', '-', '=', chr(39)])}{i}",
                "input": rng.choice(TRICKY),
                "expected": rng.choice(values),
                "category": rng.choice(TRICKY),
                "tags": rng.sample(TRICKY, rng.randrange(3)),
                "variables": rng.choice([{}, {"x": "-1"}]),
            }
            for i in range(rng.randrange(1, 6))
        ]
        cases, _ = datasets.validate_cases(raw)
        assert datasets.validate_cases(datasets.parse_file(datasets.csv_text(cases), "csv")[0])[0] == cases


def test_plain_files_look_as_before():
    cases, _ = datasets.validate_cases([{"key": "a", "input": "q", "expected": "x", "tags": ["one", "two"]}])
    assert datasets.csv_text(cases) == (
        "key,input,expected,category,tags,criteria,variables\r\na,q,x,general,one;two,,\r\n"
    )


def test_a_file_from_a_person_is_read_as_before():
    rows, _ = datasets.parse_file("input,expected\nq,'-2\nr,[1]\n", "csv")
    assert rows == [{"input": "q", "expected": "'-2"}, {"input": "r", "expected": [1]}]


def test_export_and_import_give_the_same_content_hash(api):
    cases = [{"key": "n", "input": "-5 + 3 = ?", "expected": "-2"}, {"key": "m", "input": "2 + 3", "expected": 5}]
    first = api.post(api.p("/datasets"), {"name": "A", "cases": cases})
    text = api.get(api.p(f"/datasets/{first['id']}/export?format=csv"))
    second = api.post(api.p("/datasets"), {"name": "B"})
    version = api.post(api.p(f"/datasets/{second['id']}/import"), {"filename": "a.csv", "content": text})
    assert version["content_hash"] == api.get(api.p(f"/datasets/{first['id']}"))["version"]["content_hash"]


# ---------------------------------------------------------------- provenance and the lock


def test_provenance_travels_into_every_benchmark(api, agent, full):
    made = pin(api, full, provenance=source("WARNING", quality_score=92.5, findings=["No contract was applied"]))
    assert made["created"] is True
    evaluator = api.call("PUT", "/ci/evaluators", 200, json={"name": "Expected answer"}, **full)
    [entry] = [a for a in api.get("/ci/agents", **full) if a["id"] == agent["id"]]
    body = {
        "name": "Trail",
        "dataset_version_id": made["version"]["id"],
        "configurations": [{"agent_id": entry["id"]}],
        "evaluator_version_ids": [evaluator["version_id"]],
        "trials": 2,
    }
    started = api.post("/ci/benchmarks", body, 202, **full)
    result = api.get(f"/ci/benchmarks/{started['id']}/results", **full)
    assert result["status"] == "completed"
    kept = result["dataset"]["provenance"]
    assert (kept["dataset_id"], kept["version"], kept["sha256"], kept["verdict"]) == (
        "library:vega/x", "v1", SHA, "WARNING",
    )  # fmt: skip
    runs = api.get(f"/ci/benchmarks/{started['id']}/runs", params={"limit": 3}, **full)
    assert (len(runs["items"]), runs["total"]) == (3, 4)
    failed = [r for r in runs["items"] if r["case_key"] == "r-2"]
    assert all(r["outcome"] == "fail" and r["expected"] == CASES[1]["expected"] for r in failed)


def test_the_same_checked_data_is_stored_once(api, full):
    first, again = pin(api, full), pin(api, full)
    assert (again["created"], again["version"]["id"]) == (False, first["version"]["id"])
    # A new verdict on the same rows is a new fact, so it is a new version.
    assert pin(api, full, provenance=source("WARNING"))["version"]["number"] == 2


def test_blocked_data_is_refused_and_leaves_no_dataset(api, full):
    error = pin(api, full, 409, provenance=source("BLOCK"))
    assert error["error"]["code"] == "blocked_dataset"
    assert api.get(api.p("/datasets"))["items"] == []


def _block(version_id):
    from sqlalchemy import update

    from agentops_server.models import DatasetVersion

    with get_engine().begin() as connection:
        connection.execute(
            update(DatasetVersion).where(DatasetVersion.id == version_id).values(provenance=source("BLOCK"))
        )


def test_a_blocked_version_can_never_run(api, agent, full):
    version = pin(api, full)["version"]["id"]
    _block(version)  # as if its verdict had been stored by other means
    body = {"name": "x", "dataset_version_id": version, "configurations": [{"agent_id": agent["id"]}]}
    assert api.post("/ci/benchmarks", body, 409, **full)["error"]["code"] == "blocked_dataset"
    assert api.post(api.p("/benchmarks"), body, 409)["error"]["code"] == "blocked_dataset"


def test_a_project_can_demand_a_verdict(api, agent, full):
    plain = api.post(api.p("/datasets"), {"name": "Unchecked", "cases": CASES})
    body = {
        "name": "x",
        "dataset_version_id": plain["current_version_id"],
        "configurations": [{"agent_id": agent["id"]}],
    }
    settings = api.get(api.p())["settings"]
    assert settings["execution"]["require_verdict"] is False
    api.post(api.p("/benchmarks"), body, 202)
    settings["execution"]["require_verdict"] = True
    api.patch(api.p(), {"settings": settings})
    assert api.post(api.p("/benchmarks"), body, 409)["error"]["code"] == "unchecked_dataset"
    api.post(api.p("/benchmarks"), {**body, "dataset_version_id": pin(api, full)["version"]["id"]}, 202)


def test_editing_checked_cases_drops_the_verdict(api, full):
    made = pin(api, full)
    path = api.p(f"/datasets/{made['dataset_id']}")
    edited = api.post(path + "/versions", {"cases": [*CASES, {"input": "one more"}]})
    assert edited["provenance"] is None
    first = next(v for v in api.get(path)["versions"] if v["number"] == 1)
    assert first["provenance"]["verdict"] == "PASS"


# ---------------------------------------------------------------- keys


def test_every_route_needs_its_scope(api, key):
    for route, method, scope in (
        ("/ci/datasets", "POST", "datasets"),
        ("/ci/evaluators", "PUT", "datasets"),
        ("/ci/agents", "GET", "read"),
        ("/ci/benchmarks", "POST", "run"),
        ("/ci/benchmarks/x/results", "GET", "read"),
        ("/ci/benchmarks/x/runs", "GET", "read"),
        ("/ci/agents", "PUT", "agents"),
        ("/ci/benchmarks/x/cancel", "POST", "run"),
        ("/ci/benchmarks/x/resume", "POST", "run"),
    ):
        others = [s for s in ("ingest", "read", "approvals", "run", "datasets", "agents") if s != scope]
        body = {"name": "n", "cases": CASES, "provenance": source()} if route == "/ci/datasets" else {"name": "n"}
        if method == "PUT" and route == "/ci/agents":
            body = {"name": "n", "endpoint": "https://example.org/a"}
        if route == "/ci/benchmarks":
            body = {"name": "n", "dataset_version_id": "x", "configurations": [{"agent_id": "y"}]}
        kwargs = {} if method == "GET" else {"json": body}
        assert api.call(method, route, 403, **kwargs, **key(*others))["error"]["code"] == "missing_scope"


def test_a_key_sees_only_its_own_project(api, app, key, full):
    made = pin(api, full)
    from tests.conftest import Api

    other = Api(app)
    other.signup()
    workspace = other.post("/workspaces", {"name": "Else"})["id"]
    other.pid = other.post("/projects", {"workspace_id": workspace, "name": "P"})["id"]
    token = other.post(other.p("/api-keys"), {"name": "k", "scopes": ["run", "read"]})["token"]
    auth = {"headers": {"Authorization": f"Bearer {token}"}}
    body = {"name": "x", "dataset_version_id": made["version"]["id"], "configurations": [{"agent_id": "a"}]}
    other.post("/ci/benchmarks", body, 404, **auth)
    assert other.get("/ci/agents", **auth) == []


def test_bad_provenance_and_bad_cases_are_named(api, full):
    pin(api, full, 422, provenance=source(sha="short"))
    pin(api, full, 422, provenance={**source(), "verdict": "FINE"})
    twice = pin(api, full, 422, cases=[CASES[0], CASES[0]])
    assert "more than once" in twice["error"]["message"]


def test_the_evaluator_is_created_once_and_never_changed(api, full):
    first = api.call("PUT", "/ci/evaluators", 200, json={"name": "E"}, **full)
    assert api.call("PUT", "/ci/evaluators", 200, json={"name": "E"}, **full) == first
    api.call("PUT", "/ci/evaluators", 400, json={"name": "E", "type": "exact_match"}, **full)
    api.call("PUT", "/ci/evaluators", 422, json={"name": "F", "type": "python_code"}, **full)


# ---------------------------------------------------------------- agents, stopping and resuming


def connect(api, auth, status=200, **changes):
    body = {"name": "Forest", "endpoint": "https://93.184.216.34/forest", **changes}
    return api.call("PUT", "/ci/agents", status, json=body, **auth)


def test_an_http_agent_is_connected_once_and_follows_its_address(api, key):
    auth = key("agents", "read")
    first = connect(api, auth)
    assert connect(api, auth) == first
    moved = connect(api, auth, endpoint="https://93.184.216.34/other")
    assert (moved["id"], moved["version"]) == (first["id"], 2)
    [seen] = [a for a in api.get("/ci/agents", **auth) if a["name"] == "Forest"]
    assert (seen["kind"], seen["version_id"]) == ("http", moved["version_id"])


def test_a_key_cannot_take_over_another_kind_of_agent(api, agent, key):
    auth = key("agents")
    assert "not an HTTP agent" in connect(api, auth, 409, name=agent["name"])["error"]["message"]


@pytest.mark.parametrize("endpoint", ["ftp://example.org/x", "https://name:secret@example.org/x"])
def test_an_agent_needs_a_plain_web_address(api, key, endpoint):
    assert api.call("PUT", "/ci/agents", None, json={"name": "x", "endpoint": endpoint}, **key("agents"))["error"]


def test_an_agent_inside_the_network_is_never_called(api, full, key):
    """The address is checked at every call, as for agents that a person adds."""
    made = pin(api, full)
    inside = connect(api, key("agents"), endpoint="http://169.254.169.254/latest")
    body = {"name": "x", "dataset_version_id": made["version"]["id"], "configurations": [{"agent_id": inside["id"]}]}
    started = api.post("/ci/benchmarks", body, 202, **full)["id"]
    runs = api.get(f"/ci/benchmarks/{started}/runs", **full)["items"]
    assert runs
    assert all("private" in r["error"].lower() or "not allowed" in r["error"].lower() for r in runs), runs[0]["error"]


def test_a_benchmark_can_be_stopped_and_an_interrupted_one_resumed(api, agent, full, monkeypatch):
    from agentops_server.api import pipeline

    made = pin(api, full)
    waiting = []
    submit = pipeline.submit
    monkeypatch.setattr(pipeline, "submit", lambda *a: waiting.append(a))
    body = {"name": "x", "dataset_version_id": made["version"]["id"], "configurations": [{"agent_id": agent["id"]}]}
    one, two = (api.post("/ci/benchmarks", body, 202, **full)["id"] for _ in range(2))
    assert api.post(f"/ci/benchmarks/{one}/cancel", {}, 200, **full)["status"] == "cancelled"
    api.post(f"/ci/benchmarks/{one}/cancel", {}, 409, **full)
    api.post(f"/ci/benchmarks/{two}/resume", {}, 409, **full)
    with get_engine().begin() as connection:
        connection.execute(update(Benchmark).where(Benchmark.id == two).values(status="interrupted"))
    monkeypatch.setattr(pipeline, "submit", submit)
    api.post(f"/ci/benchmarks/{two}/resume", {}, 202, **full)
    assert api.get(f"/ci/benchmarks/{two}", **full)["status"] == "completed"
