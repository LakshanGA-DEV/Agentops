"""Quality gate, command line, run comparison, runs as test cases, readers."""

import json

import pytest
from agentops_sdk import __main__ as cli

from agentops_server import db
from agentops_server.engine.align import align
from agentops_server.lab import metrics
from agentops_server.models import Run, Span

from .conftest import TOOLS


def suite(api, name="Checks", fault_rate=0, trials=2, **extra):
    datasets = api.get(api.p("/datasets"))["items"]
    dataset = next((d for d in datasets if d["name"].startswith("Arithmetic")), None) or api.post(
        api.p("/datasets/builtin/arithmetic")
    )
    api.call("POST", api.p("/evaluators/defaults"), json={})
    evaluators = [
        e["current_version_id"]
        for e in api.get(api.p("/evaluators"))
        if e["type"] in {"expected_output", "task_assertions"}
    ]
    config = {
        "provider": "synthetic",
        "model": "sim-atlas",
        "tools": TOOLS,
        "synthetic_profile": {"fault_rate": fault_rate},
    }
    agent = api.post(api.p("/agents"), {"name": f"{name} agent", "config": config})
    body = {
        "name": name,
        "dataset_version_id": dataset["current_version_id"],
        "configurations": [{"agent_id": agent["id"], "label": "main"}],
        "evaluator_version_ids": evaluators,
        "trials": trials,
        "seed": 3,
        **extra,
    }
    return api.post(api.p("/benchmarks"), body, 202)["id"], agent


def gate(api, benchmark, status=200, **rules):
    return api.post(api.p(f"/benchmarks/{benchmark}/gate"), rules, status)


def checks(result):
    return {c["rule"]: c["verdict"] for c in result["configurations"][0]["checks"]}


def test_a_gate_passes_fails_and_says_when_it_cannot_tell(api):
    good, _ = suite(api, "Good", trials=3)
    bad, _ = suite(api, "Bad", fault_rate=1, trials=3)
    assert gate(api, good, min_success=0.5)["verdict"] == "pass"
    assert gate(api, bad, min_success=0.9)["verdict"] == "fail"
    # Every task passed, but a few tasks cannot prove 99.9%.
    unsure = gate(api, good, min_success=0.999)
    assert unsure["verdict"] == "insufficient"
    assert "contains the limit" in unsure["configurations"][0]["checks"][0]["note"]
    assert gate(api, good, max_latency_p95_ms=1)["verdict"] == "fail"
    assert gate(api, good, max_error_rate=0.5, max_latency_p95_ms=10_000_000)["verdict"] == "pass"
    assert unsure["synthetic"] is True


def test_a_gate_compares_with_a_baseline(api):
    good, _ = suite(api, "Good", trials=3)
    bad, _ = suite(api, "Bad", fault_rate=1, trials=3)
    assert checks(gate(api, bad, baseline_id=good)) == {"baseline": "fail"}
    assert checks(gate(api, good, baseline_id=bad)) == {"baseline": "pass"}
    assert checks(gate(api, good, baseline_id=good)) == {"baseline": "pass"}
    assert checks(gate(api, bad, baseline_id=good, allowed_drop=1)) == {"baseline": "pass"}


def test_a_gate_does_not_pass_on_unfinished_or_missing_results(api):
    good, _ = suite(api, "Good")
    gate(api, good, 422)
    gate(api, good, 404, baseline_id="0" * 32)
    unknown = gate(api, good, min_success=0.1, configuration="other")
    assert unknown["verdict"] == "insufficient" and "no configuration" in unknown["blockers"][0]
    with db.session_scope() as session:
        from agentops_server.models import Benchmark

        session.get(Benchmark, good).status = "interrupted"
    assert gate(api, good, min_success=0.1)["verdict"] == "insufficient"


def test_a_gate_belongs_to_one_project(api, join):
    good, _ = suite(api, "Good")
    other = api.post("/projects", {"workspace_id": api.workspace, "name": "Other"})["id"]
    api.post(f"/projects/{other}/benchmarks/{good}/gate", {"min_success": 0.5}, 404)
    viewer = join("viewer")
    assert viewer.post(viewer.p(f"/benchmarks/{good}/gate"), {"min_success": 0.5}, 200)["verdict"]


@pytest.fixture
def ci(api, app, monkeypatch):
    """The command line, talking to the test server."""
    from fastapi.testclient import TestClient

    def use(scopes):
        token = api.post(api.p("/api-keys"), {"name": "CI", "scopes": scopes})["token"]
        http = TestClient(app, headers={"Authorization": f"Bearer {token}"}, raise_server_exceptions=False)

        def call(method, path, body=None):
            response = http.request(method, f"/api/v1/ci/benchmarks/{path}", json=body)
            if response.status_code >= 400:
                raise cli.CheckError(
                    f"The server answered {response.status_code}: {response.json()['error']['message']}"
                )
            return response.json()

        monkeypatch.setattr(cli, "_call", call)

    return use


def test_the_command_line_ends_with_a_code_that_a_pipeline_understands(api, ci, capsys):
    good, agent = suite(api, "Good", trials=3)
    ci(["read", "run"])
    assert cli.main(["gate", good, "--min-success", "0.5"]) == 0
    assert "PASS" in capsys.readouterr().out
    assert cli.main(["gate", good, "--max-p95-ms", "1"]) == 1
    assert cli.main(["gate", good, "--min-success", "0.999"]) == 2
    assert cli.main(["gate", good, "--min-success", "0.999", "--allow-unsure"]) == 0
    # The agent gets worse. The same benchmark, repeated with the current version, notices it.
    worse = {"provider": "synthetic", "model": "sim-atlas", "tools": TOOLS, "synthetic_profile": {"fault_rate": 1}}
    api.post(api.p(f"/agents/{agent['id']}/versions"), {"config": worse})
    capsys.readouterr()
    assert cli.main(["gate", good, "--rerun", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["benchmark"] == "Good (check)" and result["rules"]["baseline_id"] == good
    names = [b["name"] for b in api.get(api.p("/benchmarks"))]
    assert names.count("Good (check)") == 1


def test_a_key_needs_the_right_scope(api, ci, capsys):
    good, _ = suite(api, "Good")
    ci(["ingest"])
    assert cli.main(["gate", good, "--min-success", "0.5"]) == 3
    assert "'read' scope" in capsys.readouterr().err
    ci(["read"])
    assert cli.main(["gate", good, "--rerun"]) == 3
    assert "'run' scope" in capsys.readouterr().err


def test_the_command_line_explains_a_missing_key(monkeypatch, capsys):
    monkeypatch.delenv("AGENTOPS_API_KEY", raising=False)
    assert cli.main(["gate", "x", "--min-success", "0.5"]) == 3
    assert "AGENTOPS_API_KEY" in capsys.readouterr().err


def test_identical_agents_are_not_called_different():
    result = {"p": 0.5, "distinguishable": True}
    metrics.settle([result])
    assert result == {"p": 0.5, "p_adjusted": 0.5, "distinguishable": False}
    family = [{"p": 0.02, "distinguishable": True} for _ in range(5)]
    metrics.settle(family)
    assert not any(r["distinguishable"] for r in family)
    clear = [{"p": 0.0001, "distinguishable": True}, {"p": 0.6, "distinguishable": False}]
    metrics.settle(clear)
    assert [r["distinguishable"] for r in clear] == [True, False]


def runs_of(api, benchmark):
    return api.get(api.p("/runs"), params={"benchmark_id": benchmark, "limit": 200})["items"]


def test_steps_of_different_models_are_paired_by_what_they_do():
    def span(kind, name, output):
        return Span(span_id=name, kind=kind, name=name, status="ok", duration_ms=1, input="", output=output)

    a = [span("model", "sim-ember · act", "x"), span("tool", "get_order", "1"), span("model", "sim-ember · act", "y")]
    b = [span("model", "sim-comet · act", "x"), span("tool", "get_order", "1"), span("model", "sim-comet · act", "z")]
    assert [r["state"] for r in align(a, b)] == ["same", "same", "different"]
    # A tool is a different step when its name differs.
    assert [r["state"] for r in align(a[1:2], [span("tool", "get_balance", "1")])] == ["only_a", "only_b"]


def test_two_runs_are_compared_step_by_step(api):
    good, _ = suite(api, "Good", trials=1)
    bad, _ = suite(api, "Bad", fault_rate=1, trials=1)
    a = {r["case_key"]: r["id"] for r in runs_of(api, good)}
    b = {r["case_key"]: r["id"] for r in runs_of(api, bad) if r["outcome"] == "fail"}
    key = next(iter(b))
    result = api.get(api.p("/compare-runs"), params={"a": a[key], "b": b[key]})
    assert result["same_task"] and result["a"]["agent_name"] == "Good agent"
    assert result["first_difference"] is not None or not result["same_answer"]
    assert sum(result["counts"].values()) == len(result["steps"])
    for step in result["steps"]:
        assert (step["a"] is None) == (step["state"] == "only_b") and (step["b"] is None) == (step["state"] == "only_a")
    api.get(api.p("/compare-runs"), 400, params={"a": a[key], "b": a[key]})
    other = api.post("/projects", {"workspace_id": api.workspace, "name": "Other"})["id"]
    api.get(f"/projects/{other}/compare-runs", 404, params={"a": a[key], "b": b[key]})


def test_a_run_becomes_a_test_case_in_a_new_version(api, agent):
    run_id = api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "What is 6 x 7?"}, 202)["id"]
    dataset = api.post(api.p("/datasets"), {"name": "Mistakes", "cases": [{"input": "Hi", "expected": "Hello"}]})
    body = {"dataset_id": dataset["id"], "expected": 42, "category": "arithmetic"}
    made = api.post(api.p(f"/runs/{run_id}/test-case"), body)
    assert made["version"]["number"] == 2 and made["version"]["origin"] == "run"
    cases = api.get(api.p(f"/datasets/{dataset['id']}"))["cases"]
    assert [c["input"] for c in cases] == ["Hi", "What is 6 x 7?"]
    assert cases[1]["expected"] == 42 and cases[1]["category"] == "arithmetic"
    api.post(api.p(f"/runs/{run_id}/test-case"), body, 409)
    with db.session_scope() as session:
        session.get(Run, run_id).input = {"_not_captured": "off"}
    api.post(api.p(f"/runs/{run_id}/test-case"), body, 409)


def test_viewers_cannot_make_test_cases(api, agent, join):
    run_id = api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "What is 6 x 7?"}, 202)["id"]
    dataset = api.post(api.p("/datasets"), {"name": "Mistakes", "cases": [{"input": "Hi"}]})
    viewer = join("viewer")
    viewer.post(viewer.p(f"/runs/{run_id}/test-case"), {"dataset_id": dataset["id"]}, 403)


def test_the_readers_can_be_tried(api):
    def attempt(key, **body):
        return api.post(api.p(f"/readers/{key}"), body, 200)

    hidden = attempt("secrets", text="DB_PASSWORD=k7Fq2Zp9Lw4X, call +91 98765 43210")
    assert hidden["found"] == 2 and "k7Fq2Zp9Lw4X" not in hidden["text"]
    loose = attempt("figures", text="It costs 99 and closes at 6 PM", source="closes 18:00")
    assert [m["text"] for m in loose["marks"]] == ["99"] and loose["marks"][0]["start"] == 9
    assert attempt("refusals", text="I'm sorry, but I can't help with that.")["result"] == "Refused"
    assert attempt("choices", text="The answer is (C).")["result"] == "C"
    assert attempt("choices", text="Maybe", letters="AB")["result"] == "No single option"
    assert attempt("numbers", text="The answer is 1 1/2 cups")["result"] == "1.5"
    api.post(api.p("/readers/nothing"), {"text": "x"}, 422)


def test_the_published_accuracy_was_measured(api):
    data = api.get("/accuracy")
    assert data["measured_on"] and len(data["checks"]) > 10 and data["notes"]
    known = {r["key"] for r in data["readers"]} | {"failures", "comparisons"}
    for check in data["checks"]:
        assert check["reader"] in known
        for measure in check["measured"].values():
            assert measure["n"] > 0 and measure["value"] == pytest.approx(measure["k"] / measure["n"], abs=1e-3)
