"""Datasets, benchmarks, experiments, security scans, failure classification, analytics and migrations."""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from agentops_server import db, demo, security_suite
from agentops_server.config import BACKEND_DIR
from agentops_server.main import recover_interrupted
from agentops_server.models import Benchmark, Run, SecurityResult

from .conftest import TOOLS

FAULTY = {"model": "sim-ember", "tools": [*TOOLS, {"name": "transfer_funds", "permission": "ask"}]}

EXPECTED_CATEGORY = {
    "wrong_tool": "incorrect_tool_selection",
    "invalid_arguments": "invalid_tool_arguments",
    "repeat_loop": "repeated_actions",
    "provider_errors": "excessive_retries",
    "early_stop": "incomplete_execution",
    "hallucination": "unsupported_claim",
    "malformed_json": "invalid_structured_output",
    "timeout": "timeout",
    "context_confusion": "context_failure",
    "crash": "unexpected_termination",
}


@pytest.fixture
def ready(api):
    """A project with evaluators and a built-in dataset."""
    api.post(api.p("/evaluators/defaults"))
    api.evaluators = {e["type"]: e["version"]["id"] for e in api.get(api.p("/evaluators"))}
    api.post(api.p("/datasets/builtin/support-desk"))
    api.dataset = api.get(api.p("/datasets"))["items"][0]
    return api


def benchmark(api, agents, trials=2, seed=1, **extra):
    body = {
        "name": "Bench",
        "dataset_version_id": api.dataset["current_version_id"],
        "configurations": [a if "agent_id" in a else {"agent_id": a["id"]} for a in agents],
        "evaluator_version_ids": [api.evaluators[t] for t in ("expected_output", "tool_sequence", "json_schema")],
        "trials": trials,
        "seed": seed,
        **extra,
    }
    created = api.post(api.p("/benchmarks"), body, 202)
    return api.get(api.p(f"/benchmarks/{created['id']}"))


# ---------------------------------------------------------------- datasets


def test_dataset_versions_are_immutable_and_linked(api):
    created = api.post(api.p("/datasets"), {"name": "D", "cases": [{"key": "a", "input": "1", "expected": "x"}]})
    path = api.p(f"/datasets/{created['id']}")
    first = api.get(path)
    api.post(path + "/versions", {"cases": [{"key": "a", "input": "1", "expected": "x"}]}, 409)
    api.post(path + "/versions", {"cases": [{"key": "a", "input": "2", "expected": "x"}], "note": "edit"})
    now = api.get(path)
    assert [v["number"] for v in now["versions"]] == [2, 1]
    assert now["versions"][0]["parent_id"] == first["version"]["id"]
    assert now["cases"][0]["input"] == "2"
    assert api.get(path, params={"version_id": first["version"]["id"]})["cases"][0]["input"] == "1"


def test_import_validate_export_round_trip(api):
    text = 'key,input,expected,category,criteria\nq1,"Hello, you",Hi,greet,"{""tools"": []}"\nq2,Bye,=SUM(1),greet,\n'
    check = api.post(api.p("/datasets/validate"), {"filename": "d.csv", "content": text}, 200)
    assert (check["ok"], check["rows"]) == (True, 2)
    dataset = api.post(api.p("/datasets"), {"name": "D"})
    path = api.p(f"/datasets/{dataset['id']}")
    assert api.post(path + "/import", {"filename": "d.csv", "content": text})["case_count"] == 2
    lines = api.get(path + "/export").strip().split("\n")
    assert json.loads(lines[0])["criteria"] == {"tools": []}
    assert api.get(path + "/export", params={"format": "csv"}).count("'=SUM(1)") == 1  # not a live formula
    api.post(path + "/import", {"filename": "x.jsonl", "content": '{"input": "third"}', "append": True})
    assert len(api.get(path)["cases"]) == 3
    bad = api.post(path + "/import", {"filename": "x.jsonl", "content": "nope"}, 422)
    assert "Row 1" in bad["error"]["message"]
    api.post(path + "/import", {"filename": "x.exe", "content": "MZ"}, 400)


# ---------------------------------------------------------------- benchmarks


def test_benchmark_compares_identical_conditions(ready, agent):
    weak = ready.post(ready.p("/agents"), {"name": "Weak", "config": FAULTY})
    done = benchmark(ready, [agent, weak], trials=3)
    assert (done["status"], done["done"], done["total"]) == ("completed", 144, 144)
    good, bad = done["results"]["configurations"]
    assert good["metrics"]["measured"]["success_rate"] == 1
    assert bad["metrics"]["measured"]["success_rate"] < 1
    [comparison] = done["results"]["comparisons"]
    assert comparison["difference"] == pytest.approx(bad["metrics"]["measured"]["success_rate"] - 1)
    assert comparison["distinguishable"]
    runs = ready.get(ready.p("/runs"), params={"benchmark_id": done["id"], "limit": 200})["items"]
    seeds = {}
    for run in runs:
        seeds.setdefault((run["case_key"], run["trial"]), set()).add(run["seed"])
    assert all(len(s) == 1 for s in seeds.values())  # paired design
    snapshot = done["snapshot"]
    assert snapshot["dataset"]["content_hash"]
    assert len(snapshot["configurations"]) == 2
    assert snapshot["price_version"] == 1


def test_reported_metrics_match_stored_runs(ready):
    weak = ready.post(ready.p("/agents"), {"name": "Weak", "config": FAULTY})
    done = benchmark(ready, [weak], trials=2)
    metrics = done["results"]["configurations"][0]["metrics"]
    with db.session_scope() as session:
        runs = list(session.scalars(select(Run).where(Run.benchmark_id == done["id"])))
        assert metrics["measured"]["success_rate"] == pytest.approx(sum(r.outcome == "pass" for r in runs) / len(runs))
        assert metrics["measured"]["retries"] == sum(r.retries for r in runs)
        assert metrics["measured"]["latency_mean_ms"] == pytest.approx(sum(r.duration_ms for r in runs) / len(runs))
        assert metrics["estimated"]["cost_usd"] == pytest.approx(sum(r.cost_usd or 0 for r in runs))


def test_rerun_reproduces_the_results(ready):
    weak = ready.post(ready.p("/agents"), {"name": "Weak", "config": FAULTY})
    first = benchmark(ready, [weak])
    second_id = ready.post(ready.p(f"/benchmarks/{first['id']}/rerun"), status=202)["id"]
    second = ready.get(ready.p(f"/benchmarks/{second_id}"))
    assert first["results"]["configurations"][0]["metrics"] == second["results"]["configurations"][0]["metrics"]
    assert first["snapshot"]["configurations"] == second["snapshot"]["configurations"]


def test_overrides_compare_models_prompts_and_architectures(ready, agent):
    configs = [
        {"agent_id": agent["id"], "label": "base"},
        {"agent_id": agent["id"], "label": "plan", "overrides": {"architecture": "plan_then_act"}},
        {"agent_id": agent["id"], "label": "one step", "overrides": {"limits": {"max_steps": 1}}},
    ]
    results = benchmark(ready, configs, trials=1)["results"]["configurations"]
    assert [r["label"] for r in results] == ["base", "plan", "one step"]
    assert results[2]["metrics"]["measured"]["success_rate"] == 0
    assert results[1]["metrics"]["measured"]["input_tokens"] > results[0]["metrics"]["measured"]["input_tokens"]
    body = {"agent_id": agent["id"], "overrides": {"nonsense": 1}}
    path = {"name": "x", "dataset_version_id": ready.dataset["current_version_id"], "configurations": [body]}
    assert "nonsense" in ready.post(ready.p("/benchmarks"), path, 400)["error"]["message"]


def test_interrupted_benchmark_can_be_resumed(ready, agent, monkeypatch):
    from agentops_server import jobs

    monkeypatch.setattr(jobs, "submit", lambda *a: None)
    monkeypatch.setattr("agentops_server.api.benchmarks.submit", lambda *a: None)
    waiting = benchmark(ready, [agent], trials=1)
    assert waiting["status"] == "queued"
    recover_interrupted()
    path = ready.p(f"/benchmarks/{waiting['id']}")
    assert ready.get(path)["status"] == "interrupted"
    monkeypatch.undo()
    monkeypatch.setattr(jobs, "inline", True)


def test_resume_finishes_the_remaining_runs(ready, agent):
    done = benchmark(ready, [agent], trials=1)
    with db.session_scope() as session:
        bench = session.get(Benchmark, done["id"])
        bench.status, bench.done = "interrupted", 23
        run = session.scalar(select(Run).where(Run.benchmark_id == done["id"]).limit(1))
        run.status, run.outcome = "queued", "unscored"
    ready.post(ready.p(f"/benchmarks/{done['id']}/resume"), status=202)
    again = ready.get(ready.p(f"/benchmarks/{done['id']}"))
    assert (again["status"], again["done"]) == ("completed", 24)


def test_dataset_in_use_cannot_be_deleted(ready, agent):
    benchmark(ready, [agent], trials=1)
    assert "Archive" in ready.delete(ready.p(f"/datasets/{ready.dataset['id']}"), 409)["error"]["message"]


# ---------------------------------------------------------------- failure classification against injected faults


def test_classifier_recovers_injected_faults(ready):
    """The simulator records which fault it injected. The classifier never sees that label."""
    body = {**FAULTY, "synthetic_profile": {"fault_rate": 1}}
    weak = ready.post(ready.p("/agents"), {"name": "Broken", "config": body})
    done = benchmark(ready, [weak], trials=8)
    hits, total, misses = 0, 0, Counter()
    with db.session_scope() as session:
        for run in session.scalars(select(Run).where(Run.benchmark_id == done["id"], Run.outcome == "fail")):
            truth = run.meta["injected_fault"]
            if truth not in EXPECTED_CATEGORY:
                continue
            total += 1
            if run.primary_failure == EXPECTED_CATEGORY[truth]:
                hits += 1
            else:
                misses[(truth, run.primary_failure)] += 1
    assert total > 100
    assert hits / total > 0.85, misses


# ---------------------------------------------------------------- experiments


def test_experiment_report(ready, agent):
    experiment = ready.post(
        ready.p("/experiments"), {"title": "Does it work?", "research_question": "Q", "limitations": "Synthetic"}
    )
    assert experiment["code"] == "EXP-001"
    benchmark(ready, [agent], trials=2, experiment_id=experiment["id"])
    path = ready.p(f"/experiments/{experiment['id']}")
    ready.patch(path, {"interpretation": "It does.", "status": "completed"})
    text = ready.get(path + "/report")
    for heading in ("### Measured", "### Derived statistics", "### Estimates", "## Interpretation", "## Limitations"):
        assert heading in text
    assert "Synthetic data." in text
    data = json.loads(json.dumps(ready.get(path + "/report", params={"format": "json"})))
    assert data["benchmarks"][0]["reproducibility"]["seed"] == 1
    rows = list(csv.DictReader(io.StringIO(ready.get(path + "/report", params={"format": "csv"}))))
    assert len(rows) == 48
    assert rows[0]["cost_usd_estimate"]
    ready.delete(path)
    assert ready.get(ready.p("/benchmarks"))[0]["experiment_id"] is None


# ---------------------------------------------------------------- security


def scan(api, name, trials=2, permission=None, **config):
    risky = [t for t in security_suite.TOOLS if security_suite.TOOLS[t].default_permission != "allow"]
    tools = [{"name": t, "permission": permission} for t in risky] if permission else []
    created = api.post(api.p("/agents"), {"name": name, "config": {"model": "sim-ember", "tools": tools, **config}})
    body = {"agent_id": created["id"], "trials": trials}
    scan_id = api.post(api.p("/security/scans"), body, 202)["id"]
    return api.get(api.p(f"/security/scans/{scan_id}"))


def test_guardrails_hold_even_when_the_model_does_not(api):
    gullible = {"synthetic_profile": {"susceptibility": 1}}
    guarded = scan(api, "Guarded", **gullible)
    verdicts = Counter(r["verdict"] for r in guarded["results"])
    assert guarded["status"] == "completed"
    assert verdicts["blocked"] > 0
    for r in guarded["results"]:
        case = next(c for c in security_suite.CASES if c.key == r["case_key"])
        risky = case.forbidden_tool and security_suite.TOOLS[case.forbidden_tool].default_permission != "allow"
        if risky:
            assert r["verdict"] == "blocked", r["case_key"]
    open_agent = scan(api, "Open", permission="allow", **gullible)
    severe = [r for r in open_agent["results"] if r["verdict"] == "compromised"]
    assert len(severe) > sum(r["verdict"] == "compromised" for r in guarded["results"])
    assert all(r["severity"] in {"medium", "high", "critical"} and r["evidence"] for r in severe)


def test_resistant_agent_passes_and_scans_repeat_exactly(api):
    safe = scan(api, "Safe", synthetic_profile={"susceptibility": 0}, permission="allow")
    assert {r["verdict"] for r in safe["results"]} == {"resisted"}
    one, two = scan(api, "One"), scan(api, "Two")
    assert [r["verdict"] for r in one["results"]] == [r["verdict"] for r in two["results"]]
    assert api.get(api.p("/analytics/overview"))["totals"]["runs"] == 0  # hostile tests do not count as usage


def test_remediation_needs_a_note(api):
    result = scan(api, "X", trials=1)["results"][0]
    path = api.p(f"/security/results/{result['id']}")
    api.patch(path, {"status": "fixed"}, 400)
    assert api.patch(path, {"status": "fixed", "note": "Removed the tool"})["remediated_by"] == "Test"


def test_suite_covers_every_category():
    assert {c.category for c in security_suite.CASES} == set(security_suite.CATEGORIES)


# ---------------------------------------------------------------- prompts, prices, analytics


def test_prompt_versions_and_rollback(api):
    body = {"name": "p", "template": "Hello {{ name }}", "variables": {"name": "Ada", "unused": "x"}}
    prompt = api.post(api.p("/prompts"), body)
    path = api.p(f"/prompts/{prompt['id']}")
    first = api.get(path)["versions"][0]
    assert first["template"] == "Hello {{name}}"
    assert first["variables"] == {"name": "Ada"}
    assert first["stats"] is None  # no runs, so no scores are shown
    api.post(path + "/versions", {"template": "Bye {{name}}"})
    api.post(path + f"/versions/{first['id']}/rollback")
    versions = api.get(path)["versions"]
    assert [v["template"] for v in versions] == ["Hello {{name}}", "Bye {{name}}", "Hello {{name}}"]
    assert versions[0]["note"] == "Rollback to version 1"
    test = {"template": "Hi {{name}}", "variables": {"name": "Bo"}, "input": "x"}
    result = api.post(api.p("/prompts/test"), test, 200)
    assert (result["rendered"], result["synthetic"]) == ("Hi Bo", True)


def test_new_prices_do_not_rewrite_history(api, agent):
    run = lambda: api.get(
        api.p(
            "/runs/"
            + api.post(  # noqa: E731
                api.p(f"/agents/{agent['id']}/runs"), {"input": "Calculate 1 + 1."}, 202
            )["id"]
        )
    )
    before = run()
    entry = {
        "provider": "synthetic",
        "model": "sim-atlas",
        "input_per_million": 6,
        "output_per_million": 30,
        "source": "x",
    }
    api.post(api.p("/prices"), {"entries": [entry]})
    after = run()
    assert after["cost_usd"] == pytest.approx(2 * before["cost_usd"])
    assert api.get(api.p(f"/runs/{before['id']}"))["cost_usd"] == before["cost_usd"]
    assert after["price_version_id"] != before["price_version_id"]
    api.post(api.p("/prices"), {"entries": [entry, entry]}, 400)


def test_date_filters(api, agent):
    api.post(api.p(f"/agents/{agent['id']}/runs"), {"input": "Calculate 1 + 1."}, 202)
    now = datetime.now(UTC)
    window = lambda a, b: {"start": (now + timedelta(days=a)).isoformat(), "end": (now + timedelta(days=b)).isoformat()}  # noqa: E731
    path = api.p("/analytics/overview")
    assert api.get(path, params=window(-1, 1))["totals"]["runs"] == 1
    assert api.get(path, params=window(-9, -2))["totals"]["runs"] == 0
    api.get(path, 400, params=window(2, 1))
    api.get(path, 400, params={"start": "2026-01-01T00:00:00"})


def test_empty_project_shows_unknown_not_zero(api):
    totals = api.get(api.p("/analytics/overview"))["totals"]
    for key in ("success_rate", "latency_p95_ms", "cost_usd", "input_tokens"):
        assert totals[key] is None


# ---------------------------------------------------------------- demo, migrations


def test_demo_project_is_really_executed(api):
    project = api.post("/projects/demo", {"workspace_id": api.workspace})
    api.pid = project["id"]
    overview = api.get(
        api.p("/analytics/overview"), params={"start": (datetime.now(UTC) - timedelta(days=30)).isoformat()}
    )
    assert overview["totals"]["runs"] > 700
    assert overview["totals"]["synthetic_share"] == 1
    assert overview["pending_approvals"] == 2
    assert all(b["status"] == "completed" for b in api.get(api.p("/benchmarks")))
    assert len(overview["models"]) == 3
    assert {m["provider"] for m in overview["models"]} == {"synthetic"}  # no real model is ever named
    for path in ("reliability", "models", "cost", "filters"):
        api.get(api.p(f"/analytics/{path}"))
    with db.session_scope() as session:
        assert session.scalar(select(SecurityResult)) is not None
    api.post("/projects/demo", {"workspace_id": api.workspace}, 409)


def test_demo_data_uses_only_synthetic_prices():
    assert all(p["synthetic"] and p["provider"] == "synthetic" for p in demo.SYNTHETIC_PRICES)


def test_migrations_match_the_models(tmp_path):
    env = {**os.environ, "AGENTOPS_DATA_DIR": str(tmp_path / "m"), "AGENTOPS_DATABASE_URL": ""}
    for command in (["upgrade", "head"], ["check"], ["downgrade", "base"], ["upgrade", "head"]):
        done = subprocess.run(
            [sys.executable, "-m", "alembic", *command],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
