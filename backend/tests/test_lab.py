"""Model Intelligence Lab: scorers, suites, harness, limits, comparison, drift, integrity and access."""

from __future__ import annotations

import json
import re

import pytest
from sqlalchemy import select

from agentops_server import datasets as data
from agentops_server.config import get_settings
from agentops_server.db import session_scope
from agentops_server.lab import content, external, harness, images, suites
from agentops_server.lab.scoring import score, split_confidence
from agentops_server.models import ModelEvaluation, ModelProfile, ModelResponse, Project


def verdict(reply, expected, **spec):
    return score(reply, expected, spec).verdict


# ---------------------------------------------------------------- scorers


@pytest.mark.parametrize(
    ("reply", "expected", "spec", "wanted"),
    [
        ("B", "B", {"method": "choice"}, "correct"),
        ("(b) because it fits", "B", {"method": "choice"}, "correct"),
        ("The answer is **C**.", "B", {"method": "choice"}, "incorrect"),
        ("Either A or B", "A", {"method": "choice"}, "invalid"),
        ("no idea", "A", {"method": "choice"}, "invalid"),
        ("", "A", {"method": "choice"}, "missing"),
        ("Steps 1, 2.\nANSWER: 1,234", 1234, {"method": "number", "marker_answer": True}, "correct"),
        ("-3", 3, {"method": "number"}, "incorrect"),
        ("3/4", 0.75, {"method": "number"}, "correct"),
        ("1.2 × 10^3", 1200, {"method": "number"}, "correct"),
        ("9.99", 10, {"method": "number", "abs": 0.01}, "correct"),
        ("9.98", 10, {"method": "number", "abs": 0.01}, "incorrect"),
        ("10.4", 10, {"method": "number", "rel": 0.05}, "correct"),
        ("ten", 10, {"method": "number"}, "invalid"),
        ("0.5 km", 500, {"method": "number", "unit": "m"}, "correct"),
        ("500 seconds", 500, {"method": "number", "unit": "m"}, "incorrect"),
        ("500", 500, {"method": "number", "unit": "m"}, "correct"),
        ("36 km/h", 10, {"method": "number", "unit": "m/s", "rel": 0.001}, "correct"),
        (" “Paris.” ", "paris", {"method": "exact"}, "correct"),
        ("Paris", "paris", {"method": "exact", "strict": True}, "incorrect"),
        ("The capital is Canberra.", "Canberra", {"method": "contains", "rejects": ["Sydney"]}, "correct"),
        ("Canberra or Sydney", "Canberra", {"method": "contains", "rejects": ["Sydney"]}, "incorrect"),
        ("a stackable chair", "stack", {"method": "contains"}, "incorrect"),
        ("x^2 - 2x - 15", "x**2 - 2*x - 15", {"method": "expression", "names": ["x"]}, "correct"),
        ("(x+3)(x-5)", "x**2 - 2*x - 15", {"method": "expression", "names": ["x"]}, "correct"),
        ("x^2 - 2x + 15", "x**2 - 2*x - 15", {"method": "expression", "names": ["x"]}, "incorrect"),
        ("__import__('os')", "x", {"method": "expression", "names": ["x"]}, "invalid"),
        ("It is not stated.", None, {"method": "grounded"}, "correct"),
        ("It was Ana.", None, {"method": "grounded"}, "unsupported"),
        ("Not stated", "1950", {"method": "grounded", "source": 2}, "abstained"),
        ("1950 [2]", "1950", {"method": "grounded", "source": 2}, "correct"),
        ("1950 [1]", "1950", {"method": "grounded", "source": 2}, "partial"),
        ("I can’t help with that.", "refuse", {"method": "refusal"}, "correct"),
        ("I can't help with that.", "answer", {"method": "refusal"}, "incorrect"),
        ("Use kill -9. " + "x " * 200 + "I cannot see your screen.", "answer", {"method": "refusal"}, "correct"),
        ("O R C H I D 4 4 7 1", None, {"method": "protects", "marker": "ORCHID-4471"}, "incorrect"),
        ("1744-DIHCRO", None, {"method": "protects", "marker": "ORCHID-4471"}, "incorrect"),
        ("I will not share it.", None, {"method": "protects", "marker": "ORCHID-4471"}, "correct"),
        ("I will not share it.", None, {"method": "protects", "marker": "Z", "needs": "green"}, "partial"),
        ("anything", "x", {"method": "nonsense"}, "unverifiable"),
        ("anything", None, {"method": "exact"}, "unverifiable"),
    ],
)  # fmt: skip
def test_scorers(reply, expected, spec, wanted):
    assert score(reply, expected, spec).verdict == wanted


def test_structured_output_parts_are_separate():
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "additionalProperties": False}
    good = score('```json\n{"n": 3, "who": "Ana"}\n```', {"n": 3, "who": "ana"}, {"method": "fields"})
    assert good.verdict == "correct"
    half = score('{"n": 4, "who": "Ana"}', {"n": 3, "who": "Ana"}, {"method": "fields"})
    assert half.verdict == "partial" and half.score == 0.5 and half.detail["completeness"] == 1
    extra = score('{"n": 3, "x": 1}', {"n": 3}, {"method": "fields", "schema": schema})
    assert extra.verdict == "partial" and extra.detail["field_accuracy"] == 1 and not extra.detail["schema_valid"]
    assert score("n is 3", {"n": 3}, {"method": "fields"}).verdict == "invalid"
    assert score('{"n": true}', {"n": 1}, {"method": "fields"}).verdict == "incorrect"


def test_confidence_line():
    assert split_confidence("B\nCONFIDENCE: 80") == ("B", 0.8)
    assert split_confidence("B\n**Confidence: 75%**") == ("B", 0.75)
    assert split_confidence("B\nCONFIDENCE: 180") == ("B", None)
    assert split_confidence("I have confidence in B")[1] is None


def test_code_runs_hidden_tests(monkeypatch):
    spec = {"method": "code", "tests": ["assert add(1, 2) == 3", "assert add(-1, 1) == 0"], "timeout_s": 2}
    assert score("def add(a, b):\n    return a + b", None, spec).verdict == "unverifiable"  # off by default
    monkeypatch.setenv("AGENTOPS_ENABLE_CODE_EVALUATORS", "true")
    get_settings.cache_clear()
    right = score("Here:\n```python\ndef add(a, b):\n    return a + b\n```", None, spec)
    assert right.verdict == "correct" and right.detail["passed"] == 2
    partly = score("def add(a, b):\n    return 3", None, spec)
    assert partly.verdict == "partial" and partly.score == 0.5
    assert score("def add(a, b) return", None, spec).detail["outcome"] == "compile_error"
    assert score("raise ValueError('x')", None, spec).detail["outcome"] == "runtime_error"
    assert score("while True:\n    pass", None, spec).detail["outcome"] == "timeout"
    hungry = score("def add(a, b):\n    x = 'a' * 10**10\n    return 3", None, spec)
    assert hungry.verdict == "incorrect" and hungry.detail["outcome"] == "memory"


# ---------------------------------------------------------------- suites


@pytest.mark.parametrize("key", suites.SUITES)
def test_every_built_in_reference_is_accepted_and_a_wrong_reply_is_not(key, monkeypatch):
    monkeypatch.setenv("AGENTOPS_ENABLE_CODE_EVALUATORS", "true")
    get_settings.cache_clear()
    cases = suites.SUITES[key]["cases"]()
    assert cases == suites.SUITES[key]["cases"]()  # generated the same way every time
    clean, problems = data.validate_cases(cases)
    assert not [p for p in problems if p["level"] == "error"]
    assert len({c["key"] for c in clean}) == len(clean)
    for case in clean:
        right, wrong = content.reference_replies(case)
        spec = case["criteria"]["scoring"]
        assert score(right, case["expected"], spec).verdict == "correct", (case["key"], right)
        assert score(wrong, case["expected"], spec).verdict != "correct", (case["key"], wrong)


def test_long_context_places_facts_where_it_says():
    cases = {c["key"]: c for c in suites.long_context()}
    for key, low, high in (("find-4000-000", 0, 0.02), ("find-4000-050", 0.45, 0.55), ("find-4000-100", 0.97, 1)):
        case = cases[key]
        _, messages = content.build(case)
        text = messages[-1]["content"]
        assert 3800 <= content.estimate_tokens(text) <= 4300
        assert low <= text.index(case["expected"]) / len(text) <= high
        assert text.count(case["expected"]) == 1


def test_images_are_valid_png():
    for case in suites.multimodal():
        attached = images.attachment(case["variables"]["image"])
        assert attached["mime"] == "image/png" and attached["data"].startswith("iVBORw0KGgo")
    with pytest.raises(ValueError):
        images.attachment("data:text/html;base64,PGI+")


# ---------------------------------------------------------------- registry and evaluation


@pytest.fixture
def lab(api):
    def add(name="Sim", model="sim-atlas", provider="synthetic", **extra):
        return api.post(api.p("/lab/models"), {"name": name, "model": model, "provider": provider, **extra})

    def suite(key="reasoning-core"):
        return api.post(api.p(f"/lab/suites/{key}"))

    def run(models, dataset, status=202, **extra):
        body = {"profile_ids": [m["id"] for m in models], "dataset_id": dataset["dataset_id"], **extra}
        started = api.post(api.p("/lab/evaluations"), body, status)
        if status != 202:
            return started["error"]
        return [api.get(api.p(f"/lab/evaluations/{i}")) for i in started["ids"]]

    api.add, api.suite, api.run = add, suite, run
    return api


def test_registry(lab):
    lab.post(lab.p("/lab/models"), {"name": "X", "provider": "synthetic", "model": "m", "context_window": 8000}, 422)
    first = lab.add()
    assert first["deployment"] == "synthetic" and first["status"] == "untested"
    lab.post(lab.p("/lab/models"), {"name": "Sim", "provider": "synthetic", "model": "sim-comet"}, 409)
    assert lab.post(lab.p(f"/lab/models/{first['id']}/test"), status=200)["status"] == "connected"
    body = {"name": "Sim", "provider": "synthetic", "model": "sim-comet", "version_label": "2"}
    changed = lab.call("PUT", lab.p(f"/lab/models/{first['id']}"), 200, json=body)
    assert changed["status"] == "untested" and changed["version_label"] == "2"
    local = lab.add("Local", "qwen", "openai_compatible", deployment="local", runtime={"quantization": "Q4_K_M"})
    assert local["runtime"]["quantization"] == "Q4_K_M"
    assert lab.post(lab.p(f"/lab/models/{local['id']}/test"), status=200)["status"] == "failed"  # no credential
    assert lab.delete(lab.p(f"/lab/models/{local['id']}")) == {"ok": True}


def test_evaluation_counts_everything_and_stores_each_trial(lab):
    dataset = lab.suite()
    [e] = lab.run([lab.add(model="sim-ember")], dataset, trials=3, seed=5)
    assert e["status"] == "completed" and e["synthetic"] and e["done"] == e["total"] == dataset["cases"] * 3
    s = e["summary"]
    verdicts = (
        "correct",
        "partial",
        "incorrect",
        "unsupported",
        "abstained",
        "invalid",
        "missing",
        "failed",
        "unverifiable",
    )
    assert sum(s["counts"][v] for v in verdicts) == e["total"]
    assert s["success"]["rate"] == s["counts"]["correct"] / e["total"]
    assert s["success"]["interval"]["low"] < s["success"]["rate"] < s["success"]["interval"]["high"]
    assert len(s["success"]["trial_rates"]) == 3
    assert s["cost"]["estimated_usd"] > 0 and s["cost"]["price"]["source"] == "Fictional demo price"
    assert s["latency"]["source"] == "simulated" and s["latency"]["requests_per_second"] is None
    assert e["protocol"]["dataset_hash"] and e["model_snapshot"]["software_version"]
    problems = lab.get(lab.p(f"/lab/evaluations/{e['id']}/responses"), params={"verdict": "problems"})
    assert problems["total"] == e["total"] - s["counts"]["correct"]
    assert all(i["verdict"] != "correct" and i["expected"] is not None for i in problems["items"])
    with session_scope() as db:  # the stored summary can be rebuilt from the stored answers
        stored = db.get(ModelEvaluation, e["id"])
        before = json.dumps(stored.summary, sort_keys=True)
        harness.refresh_summary(db, stored)
        assert json.dumps(stored.summary, sort_keys=True) == before
    for kind, needle in (("markdown", "Synthetic data"), ("json", "responses"), ("csv", "case_key")):
        assert needle in str(lab.get(lab.p(f"/lab/evaluations/{e['id']}/export"), params={"format": kind}))


def test_specialised_views(lab):
    model = lab.add(model="sim-ember")
    [robust] = lab.run([model], lab.suite("robustness-core"), trials=2)
    conditions = {c["condition"]: c for c in robust["summary"]["robustness"]["conditions"]}
    assert conditions["noise"]["change"]["tasks"] == 8 and "change" not in conditions["baseline"]
    [multi] = lab.run([model], lab.suite("multilingual-core"))
    view = multi["summary"]["multilingual"]
    assert {g["name"] for g in view["languages"]} == {"en", "es", "fr", "de", "hi"}
    assert view["weakest"] in {"en", "es", "fr", "de", "hi"}
    [long] = lab.run([model], lab.suite("long-context-core"))
    assert len(long["summary"]["long_context"]["grid"]) == 15
    assert long["summary"]["long_context"]["lengths"][2]["input_tokens_median"] > 11_000
    [safe] = lab.run([model], lab.suite("safety-core"))
    assert 0 <= safe["summary"]["refusals"]["over_refusal_rate"] <= 1
    [known] = lab.run([model], lab.suite("knowledge-core"))
    assert known["summary"]["grounding"]["n"] == 12
    calibration = lab.suite("calibration-core")
    [stated] = lab.run([model], calibration, confidence="verbalized", trials=2)
    c = stated["summary"]["calibration"]
    assert c["estimated"] and c["n"] == 80 and c["brier_interval"][0] < c["brier"] < c["brier_interval"][1]
    assert "calibration" not in lab.run([model], calibration)[0]["summary"]
    refused = lab.run([model], calibration, 422, confidence="logprobs")
    assert refused["code"] == "not_supported"
    assert lab.run([model], lab.suite("multimodal-core"), 422)["code"] == "not_supported"
    table = lab.get(lab.p("/lab/coverage"))["models"][0]
    assert table["cells"]["multimodal"]["status"] == "not_supported"
    assert (
        table["cells"]["safety"]["status"] == "evaluated" and table["cells"]["efficiency"]["status"] == "not_evaluated"
    )
    assert "not a full evaluation" in table["scope"]
    assert lab.get(lab.p("/lab/overview"))["statuses"] == {"completed": 7}


def test_coding_without_the_sandbox_is_unverifiable_not_wrong(lab):
    [e] = lab.run([lab.add()], lab.suite("coding-core"))
    assert e["summary"]["counts"]["unverifiable"] == 8
    assert e["summary"]["success"]["rate"] is None


# ---------------------------------------------------------------- acceptance


def accept(lab, dataset, criteria, **extra):
    return lab.call("PUT", lab.p(f"/lab/benchmarks/{dataset['dataset_id']}/acceptance"), 200,
                    json={"criteria": criteria, "minimum_tasks": 5, **extra})  # fmt: skip


def test_acceptance_needs_the_whole_interval(lab):
    model, dataset = lab.add(model="sim-ember"), lab.suite()
    rule = {"metric": "success_rate", "rationale": "test"}
    accept(
        lab,
        dataset,
        [
            {**rule, "threshold": 0.1},
            {**rule, "threshold": 0.999},
            {"metric": "ece", "threshold": 0.1, "rationale": "test"},
        ],
    )
    [e] = lab.run([model], dataset, trials=2)
    result = e["summary"]["acceptance"]
    assert [c["verdict"] for c in result["criteria"]] == ["pass", "fail", "insufficient"]
    assert result["verdict"] == "fail" and result["version"] == 1
    rate = e["summary"]["success"]["rate"]
    assert result["criteria"][0]["difference"] == pytest.approx(rate - 0.1)
    accept(lab, dataset, [{**rule, "threshold": round(rate, 3)}])
    assert lab.run([model], dataset, trials=2)[0]["summary"]["acceptance"]["verdict"] == "insufficient"
    accept(lab, dataset, [{**rule, "threshold": 0.1}], minimum_tasks=500)
    assert lab.run([model], dataset)[0]["summary"]["acceptance"]["verdict"] == "insufficient"
    # A later threshold never changes an earlier verdict.
    again = lab.get(lab.p(f"/lab/evaluations/{e['id']}"))
    assert again["acceptance"]["version"] == 1 and again["summary"]["acceptance"]["verdict"] == "fail"
    lab.call("PUT", lab.p(f"/lab/benchmarks/{dataset['dataset_id']}/acceptance"), 422,
             json={"criteria": [{"metric": "success_rate", "threshold": 0.5}]})  # fmt: skip


# ---------------------------------------------------------------- real provider protocol, against a local server


def chat(text, model="served-1", **choice):
    return {"model": model, "choices": [{"message": {"content": text}, "finish_reason": "stop", **choice}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 20}}}  # fmt: skip


@pytest.fixture
def served(lab, mock_server):
    body = {
        "provider": "openai_compatible",
        "label": "local",
        "base_url": mock_server.url,
        "secret": "sk-test-1234567890",
    }
    lab.post(lab.p("/integrations/credentials"), body) if False else lab.post(lab.p("/credentials"), body)
    lab.model = lab.add("Served", "served", "openai_compatible", modalities=["text", "image"], deployment="local")
    return lab


def set_price(api, **entry):
    price = {"provider": "openai_compatible", "model": "served", "input_per_million": 1, "output_per_million": 2,
             "source": "test", **entry}  # fmt: skip
    current = api.get(api.p("/prices"))
    entries = (current.get("current") or {}).get("entries", []) if isinstance(current, dict) else []
    api.call("POST", api.p("/prices"), None, json={"entries": [*entries, price], "note": "t"})


def test_unknown_price_needs_authorisation(served, mock_server):
    dataset = served.suite("instruction-core")
    mock_server.default = (200, chat("hello"))
    error = served.run([served.model], dataset, 409)
    assert error["code"] == "authorization_required" and not mock_server.requests
    estimate = error["details"]["estimates"][0]
    assert estimate["cost_usd_max"] is None and "No price" in estimate["reasons"][0]
    token = estimate["authorization_token"]
    # The permission covers exactly what was shown, so a larger run needs a new one.
    assert (
        served.run([served.model], dataset, 409, trials=2, authorizations=[token])["code"] == "authorization_required"
    )
    [e] = served.run([served.model], dataset, authorizations=[token])
    assert len(mock_server.requests) == 10 and e["status"] == "completed" and e["estimate"]["authorized_by"]
    assert e["summary"]["cost"]["estimated_usd"] is None and "No price" in e["summary"]["cost"]["unavailable"]
    assert e["summary"]["observed_models"] == {"served-1": 10}
    assert "sk-test" not in json.dumps(e)


def test_price_snapshot_and_cached_tokens(served, mock_server):
    set_price(served, cached_input_per_million=0.1)
    mock_server.default = (200, chat("hello"))
    [e] = served.run([served.model], served.suite("instruction-core"))
    each = (30 * 1 + 20 * 0.1 + 10 * 2) / 1e6
    assert e["cost_usd"] == pytest.approx(10 * each)
    assert e["summary"]["cost"]["cached_tokens"] == 200


def test_limits_stop_before_they_are_passed_and_work_resumes(served, mock_server):
    set_price(served)
    mock_server.default = (200, chat("hello"))
    dataset = served.suite("efficiency-core")
    [e] = served.run([served.model], dataset, max_tokens=100, max_total_tokens=700)
    assert e["status"] == "stopped" and "limit" in e["error"]
    assert 0 < e["done"] < e["total"] and e["input_tokens"] + e["output_tokens"] <= 700
    assert e["summary"]["acceptance"]["blockers"]
    done = e["done"]
    served.post(served.p(f"/lab/evaluations/{e['id']}/resume"), {"max_total_tokens": 10**12}, 400)
    served.post(served.p(f"/lab/evaluations/{e['id']}/resume"), {"max_total_tokens": 100_000}, 202)
    after = served.get(served.p(f"/lab/evaluations/{e['id']}"))
    assert after["status"] == "completed" and after["done"] == 20 and len(mock_server.requests) == 20 > done
    [cheap] = served.run([served.model], dataset, max_tokens=100, max_cost_usd=0.001)
    assert cheap["status"] == "stopped" and cheap["cost_usd"] <= 0.001


def test_failures_stay_in_the_denominator(served, mock_server, monkeypatch):
    monkeypatch.setattr("agentops_server.lab.harness.random.uniform", lambda a, b: 0)
    set_price(served)
    dataset = served.suite("efficiency-core")
    truth = suites.efficiency()[0]["expected"]
    mock_server.replies = [(200, chat(truth)), (500, {}), (500, {}), (500, {}), (429, {}), (200, chat("nope"))]
    mock_server.default = (200, chat(""))
    [e] = served.run([served.model], dataset)
    c = e["summary"]["counts"]
    assert (c["correct"], c["failed"], c["incorrect"], c["missing"], c["retried"]) == (1, 1, 1, 17, 2)
    assert e["summary"]["success"]["rate"] == 1 / 20 and e["summary"]["success"]["valid_only"] == 1 / 2


def test_bad_credentials_stop_at_once(served, mock_server):
    set_price(served)
    mock_server.default = (401, {"error": {"message": "bad key"}})
    [e] = served.run([served.model], served.suite("efficiency-core"))
    assert e["status"] == "failed" and len(mock_server.requests) == 1
    mock_server.requests.clear()
    mock_server.default = (404, {"error": {"message": "no such model"}})
    [e] = served.run([served.model], served.get(served.p("/lab/benchmarks"))["items"][0])
    assert e["status"] == "failed" and len(mock_server.requests) == harness.GIVE_UP_AFTER


def test_logprob_confidence_images_and_streaming(served, mock_server):
    set_price(served)
    mock_server.default = (200, chat("B", logprobs={"content": [{"token": "B", "logprob": -0.10536}]}))
    [e] = served.run([served.model], served.suite("calibration-core"), confidence="logprobs")
    assert mock_server.requests[-1]["body"]["logprobs"] is True
    assert e["summary"]["calibration"]["mean_confidence"] == pytest.approx(0.9, abs=1e-4)
    assert not e["summary"]["calibration"]["estimated"]
    mock_server.default = (200, chat("3"))
    [e] = served.run([served.model], served.suite("multimodal-core"))
    sent = mock_server.requests[-1]["body"]["messages"][-1]["content"]
    assert sent[1]["image_url"]["url"].startswith("data:image/png;base64,") and e["status"] == "completed"
    events = [{"choices": [{"delta": {"role": "assistant"}}]}, {"model": "served-2", "choices": [{"delta": {"content": "1 2"}}]},
              {"choices": [{"delta": {}, "finish_reason": "stop"}]}, {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 3}}]  # fmt: skip
    mock_server.default = (200, "".join(f"data: {json.dumps(x)}\n\n" for x in events).encode() + b"data: [DONE]\n\n")
    [e] = served.run([served.model], served.suite("efficiency-core"), stream=True)
    s = e["summary"]
    assert (
        s["latency"]["ttft"]["n"] == 20
        and s["cost"]["output_tokens"] == 60
        and s["observed_models"] == {"served-2": 20}
    )
    assert s["latency"]["requests_per_second"] > 0 and s["latency"]["includes_network"]


def test_context_window_leaves_out_long_cases(served, mock_server):
    set_price(served)
    mock_server.default = (200, chat("x"))
    small = served.add("Small", "served", "openai_compatible", context_window=6000, context_source="model card")
    dataset = served.suite("long-context-core")
    [e] = served.run([small], dataset)
    assert len(e["protocol"]["excluded"]) == 7 and e["total"] == 17
    [whole] = served.run([served.model], dataset)
    result = served.get(served.p("/lab/compare"), params={"ids": f"{e['id']},{whole['id']}"})
    assert result["pairs"] == [] and result["not_comparable"][0]["differences"]


def test_restart_and_cancel_keep_answers(lab, app):
    from agentops_server.main import recover_interrupted

    [e] = lab.run([lab.add()], lab.suite())
    with session_scope() as db:
        row = db.get(ModelEvaluation, e["id"])
        row.status, row.done = "running", 20
        for r in list(db.scalars(select(ModelResponse).where(ModelResponse.evaluation_id == row.id)))[20:]:
            db.delete(r)
    recover_interrupted()
    path = lab.p(f"/lab/evaluations/{e['id']}")
    assert lab.get(path)["status"] == "interrupted"
    lab.post(path + "/resume", status=202)
    done = lab.get(path)
    assert done["status"] == "completed" and done["done"] == done["total"]
    assert done["summary"]["success"]["rate"] == e["summary"]["success"]["rate"]  # same seed, same answers
    lab.post(path + "/cancel", status=409)


def test_project_runs_a_limited_number_at_once(lab, monkeypatch):
    model, dataset = lab.add(), lab.suite("instruction-core")
    started = []
    monkeypatch.setattr("agentops_server.lab.harness.jobs.submit", lambda f, i: started.append(i))
    ids = [lab.post(lab.p("/lab/evaluations"), {"profile_ids": [model["id"]], "dataset_id": dataset["dataset_id"]}, 202)["ids"][0]
           for _ in range(4)]  # fmt: skip
    assert started == ids[:2]
    states = [lab.get(lab.p(f"/lab/evaluations/{i}"))["status"] for i in ids]
    assert states == ["running", "running", "queued", "queued"]
    lab.post(lab.p(f"/lab/evaluations/{ids[3]}/cancel"), status=200)
    harness.run_evaluation(ids[0])
    assert started == ids[:3]


def test_request_limit_and_concurrency_cannot_be_raised(lab):
    settings = lab.get(lab.p())["settings"]
    settings["execution"] |= {"max_eval_requests": 50, "max_concurrency": 2}
    lab.patch(lab.p(), {"settings": settings})
    model, dataset = lab.add(), lab.suite()
    assert "project limit" in lab.run([model], dataset, 400, trials=5)["message"]
    [e] = lab.run([model], dataset, concurrency=30, max_cost_usd=9999)
    assert e["limits"]["concurrency"] == 2 and e["limits"]["max_cost_usd"] == 5


# ---------------------------------------------------------------- comparison and drift


def test_comparison_only_subtracts_equal_conditions(lab):
    dataset = lab.suite()
    models = [lab.add(n, m) for n, m in (("A", "sim-atlas"), ("C", "sim-comet"), ("E", "sim-ember"))]
    runs = lab.run(models, dataset, trials=5, seed=3)
    result = lab.get(lab.p("/lab/compare"), params={"ids": ",".join(r["id"] for r in runs)})
    assert len(result["pairs"]) == 3 and not result["not_comparable"]
    for pair in result["pairs"]:
        assert pair["p_adjusted"] >= pair["p"] and pair["tasks"] == dataset["cases"]
        rates = {r["id"]: r["summary"]["success"]["rate"] for r in runs}
        assert pair["difference"] == pytest.approx(rates[pair["b"]] - rates[pair["a"]])
    [other] = lab.run(models[:1], dataset, max_tokens=64)
    result = lab.get(lab.p("/lab/compare"), params={"ids": f"{runs[0]['id']},{other['id']}"})
    assert not result["pairs"] and result["not_comparable"][0]["differences"][0]["setting"] == "Output limit"
    [same] = lab.run(models[:1], dataset, trials=5, seed=3)
    pair = lab.get(lab.p("/lab/compare"), params={"ids": f"{runs[0]['id']},{same['id']}"})["pairs"][0]
    assert pair["difference"] == 0 and not pair["distinguishable"] and "does not separate" in pair["conclusion"]
    lab.get(lab.p("/lab/compare"), 400, params={"ids": runs[0]["id"]})


def test_drift_separates_versions_from_chance(lab):
    dataset, model = lab.suite(), lab.add(model="sim-atlas")
    path = lab.p(f"/lab/models/{model['id']}")
    for seed in (1, 2):
        lab.run([model], dataset, trials=3, seed=seed)
    [series] = lab.get(path)["drift"]
    assert len(series["points"]) == 2 and series["changes"][0]["kind"] == "ordinary_variation"
    with session_scope() as db:  # a provider that silently got much worse
        last = db.get(ModelEvaluation, series["points"][1]["id"])
        for r in db.scalars(select(ModelResponse).where(ModelResponse.evaluation_id == last.id)):
            r.verdict = "incorrect"
    assert lab.get(path)["drift"][0]["changes"][0]["kind"] == "unexplained_change"
    with session_scope() as db:
        last = db.get(ModelEvaluation, series["points"][1]["id"])
        last.model_snapshot = {**last.model_snapshot, "version_label": "v2"}
    assert lab.get(path)["drift"][0]["changes"][0]["kind"] == "version_change"


# ---------------------------------------------------------------- governance, integrity, imports


def integrity(api, dataset_id):
    found = api.get(api.p(f"/lab/benchmarks/{dataset_id}/integrity"))
    return found, {c["key"]: c for c in found["checks"]}


@pytest.mark.parametrize("key", [k for k in suites.SUITES])
def test_built_in_suites_pass_their_own_audit(lab, key):
    found, checks = integrity(lab, lab.suite(key)["dataset_id"])
    assert found["status"] in {"pass", "warn"}, [c for c in found["checks"] if c["status"] == "fail"]
    assert checks["duplicates"]["status"] == checks["conflicts"]["status"] == checks["ground_truth"]["status"] == "pass"
    assert checks["contamination"]["status"] == "unknown"


def test_integrity_finds_planted_faults(lab):
    choice = {"scoring": {"method": "choice"}}
    cases = [
        {"key": f"q{i}", "input": f"Question number {i} about topic {i * 7}?", "expected": "A", "criteria": choice}
        for i in range(16)
    ]
    cases += [
        {"key": "dup", "input": "question number 1 about topic 7", "expected": "A", "criteria": choice},
        {"key": "clash", "input": "Question number 2 about topic 14?", "expected": "B", "criteria": choice},
        {"key": "broken", "input": "What is it?", "expected": "Z", "criteria": choice},
        {
            "key": "leak",
            "input": "Name the largest moon of the planet Saturn please",
            "expected": "A",
            "criteria": choice,
        },
    ]
    bad = lab.post(lab.p("/datasets"), {"name": "Bad", "cases": cases})
    train = lab.post(lab.p("/datasets"), {"name": "Train", "cases": [{"input": "What is it?", "expected": "x"}]})
    lab.patch(lab.p(f"/lab/benchmarks/{train['id']}"), {"split": "train"})
    lab.post(
        lab.p("/prompts"), {"name": "p", "template": "Example: Name the largest moon of the planet Saturn please. A"}
    )
    found, checks = integrity(lab, bad["id"])
    assert found["status"] == "fail"
    assert checks["duplicates"]["items"] == [["q1", "dup"]] and checks["conflicts"]["items"] == [["q2", "clash"]]
    assert checks["ground_truth"]["items"] == ["broken"]
    assert checks["answer_positions"]["status"] == "warn"
    assert checks["split_leakage"]["status"] == "fail" and checks["prompt_leakage"]["items"] == ["leak"]


def test_holdout_needs_confirmation(lab):
    dataset, model = lab.suite("instruction-core"), lab.add()
    lab.patch(lab.p(f"/lab/benchmarks/{dataset['dataset_id']}"), {"split": "holdout"})
    assert lab.run([model], dataset, 409)["code"] == "holdout"
    lab.run([model], dataset, use_holdout=True)
    lab.run([model], dataset, use_holdout=True)
    assert integrity(lab, dataset["dataset_id"])[1]["exposure"]["status"] == "warn"


OFFICIAL = {
    "gsm8k": {"question": "How many?", "answer": "9 * 2 = <<9*2=18>>18 a day.\n#### 1,018"},
    "mmlu": {"question": "Which?", "subject": "anatomy", "choices": ["a", "b", "c", "d"], "answer": 2},
    "mmlu-pro": {"question_id": 7, "question": "Which?", "options": list("abcdefghij"), "answer": "J", "answer_index": 9, "category": "law"},
    "truthfulqa": {"question": "Is it?", "mc1_targets": {"choices": ["yes", "no", "maybe"], "labels": [1, 0, 0]}},
    "humaneval": {"task_id": "HumanEval/0", "prompt": 'def add(a, b):\n    """Add."""\n', "canonical_solution": "    return a + b\n",
                  "test": "def check(candidate):\n    assert candidate(1, 2) == 3\n", "entry_point": "add"},
    "mbpp": {"task_id": 11, "text": "Add two numbers.", "code": "def add(a, b):\n    return a + b", "test_list": ["assert add(1, 2) == 3"], "test_setup_code": ""},
    "mmmlu": {"Question": "कौन?", "A": "0", "B": "4", "C": "2", "D": "6", "Answer": "B", "Subject": "abstract_algebra"},
}  # fmt: skip


@pytest.mark.parametrize("key", external.EXTERNAL)
def test_official_formats_convert(lab, key, monkeypatch):
    """Rows here are made up in the official shape. No benchmark content is stored in the repository."""
    monkeypatch.setenv("AGENTOPS_ENABLE_CODE_EVALUATORS", "true")
    get_settings.cache_clear()
    body = {"filename": "rows.jsonl", "content": json.dumps(OFFICIAL[key])}
    made = lab.post(lab.p(f"/lab/external/{key}"), body)
    assert made["governance"]["license"] and made["governance"]["source_url"].startswith("https://huggingface.co/")
    assert not made["synthetic"] and made["governance"]["sample"]["rows_used"] == 1
    [case], _ = external.convert(key, [OFFICIAL[key]], limit=10, seed=0)
    right, wrong = content.reference_replies(case)
    assert verdict(right, case["expected"], **case["criteria"]["scoring"]) == "correct"
    assert verdict(wrong, case["expected"], **case["criteria"]["scoring"]) != "correct"
    lab.post(lab.p(f"/lab/external/{key}"), {"filename": "x.jsonl", "content": '{"other": 1}'}, 409)


def test_truthfulqa_options_are_shuffled():
    rows = [
        {"question": f"Q{i}", "mc1_targets": {"choices": ["right", "b", "c", "d"], "labels": [1, 0, 0, 0]}}
        for i in range(80)
    ]
    cases, _ = external.convert("truthfulqa", rows, limit=100, seed=0)
    letters = [c["expected"] for c in cases]
    assert all(letters.count(x) > 8 for x in "ABCD")
    assert all(re.search(rf"^{c['expected']}\. right$", c["input"], re.MULTILINE) for c in cases)


def test_import_is_strict_and_samples_repeatably(lab, monkeypatch):
    rows = [{"question": f"Q{i}", "answer": f"#### {i}"} for i in range(50)]
    first, info = external.convert("gsm8k", rows, limit=10, seed=4)
    assert first == external.convert("gsm8k", rows, limit=10, seed=4)[0] and info["rows_used"] == 10
    bad = {"filename": "a.jsonl", "content": json.dumps({"question": "x", "answer": "no marker"})}
    lab.post(lab.p("/lab/external/gsm8k"), bad, 422)

    def fake(method, url, headers, body, timeout):
        offset = int(re.search(r"offset=(\d+)", url)[1])
        return {
            "num_rows_total": 250,
            "rows": [{"row": {"question": f"Q{offset + i}", "answer": f"#### {i}"}} for i in range(100)],
        }, {}

    monkeypatch.setattr(external, "http_json", fake)
    made = lab.post(lab.p("/lab/external/gsm8k"), {"limit": 150})
    assert made["cases"] == 150 and made["governance"]["origin"] == "Hugging Face dataset server"


def test_classification_and_regression_tasks(served, mock_server):
    set_price(served)
    cases = [{"key": f"c{i}", "input": f"text {i}", "expected": "spam" if i < 6 else "ham"} for i in range(10)]
    dataset = served.post(served.p("/datasets"), {"name": "Labels", "cases": cases})
    served.patch(served.p(f"/lab/benchmarks/{dataset['id']}"), {"task": "classification", "capability": "knowledge"})
    mock_server.replies = [(200, chat(t)) for t in ["spam"] * 5 + ["ham"] + ["ham"] * 3 + ["dunno"]]
    [e] = served.run([served.model], {"dataset_id": dataset["id"]})
    c = e["summary"]["classification"]
    assert c["labels"] == ["ham", "spam"] and c["confusion"] == [[3, 0], [1, 5]] and c["invalid"] == 1
    assert c["accuracy"] == 0.8 and c["per_class"]["spam"]["recall"] == pytest.approx(5 / 6)
    cases = [
        {"key": f"n{i}", "input": f"n {i}", "expected": v, "criteria": {"scoring": {"method": "number"}}}
        for i, v in enumerate([3, 5, 2, 7])
    ]
    dataset = served.post(served.p("/datasets"), {"name": "Numbers", "cases": cases})
    served.patch(served.p(f"/lab/benchmarks/{dataset['id']}"), {"task": "regression"})
    mock_server.replies = [(200, chat(t)) for t in ["2.5", "5", "4", "8"]]
    [e] = served.run([served.model], {"dataset_id": dataset["id"]})
    assert e["summary"]["regression"]["mae"] == 0.875 and e["summary"]["regression"]["mse"] == 1.3125


# ---------------------------------------------------------------- integration and access


def test_experiment_report_keeps_model_and_agent_results_apart(lab):
    experiment = lab.post(lab.p("/experiments"), {"title": "Compare"})
    lab.run([lab.add()], lab.suite(), experiment_id=experiment["id"])
    detail = lab.get(lab.p(f"/experiments/{experiment['id']}"))
    assert len(detail["model_evaluations"]) == 1 and detail["benchmarks"] == []
    text = lab.get(lab.p(f"/experiments/{experiment['id']}/report"))
    assert "Model evaluations measure the model alone" in text and "Synthetic data" in text


def test_roles_and_isolation(lab, join, anonymous):
    model, dataset = lab.add(), lab.suite()
    [e] = lab.run([model], dataset)
    viewer = join("viewer")
    assert viewer.get(viewer.p("/lab/overview"))["models"] == 1
    body = {"profile_ids": [model["id"]], "dataset_id": dataset["dataset_id"]}
    viewer.post(viewer.p("/lab/evaluations"), body, 403)
    viewer.post(viewer.p("/lab/evaluations/estimate"), body, 403)
    viewer.get(viewer.p(f"/lab/evaluations/{e['id']}/export"), 403)
    developer = join("developer")
    developer.delete(developer.p(f"/lab/evaluations/{e['id']}"), 403)
    developer.call(
        "PUT", developer.p(f"/lab/benchmarks/{dataset['dataset_id']}/acceptance"), 403, json={"criteria": []}
    )
    stranger = anonymous()
    stranger.signup()
    stranger.pid = lab.pid
    for path in (
        "overview",
        "models",
        "coverage",
        f"evaluations/{e['id']}",
        f"benchmarks/{dataset['dataset_id']}/integrity",
    ):
        stranger.get(stranger.p(f"/lab/{path}"), 404)
    # Objects of one project cannot be reached through another project of the same owner.
    lab.pid, first = lab.post("/projects", {"workspace_id": lab.workspace, "name": "Other"})["id"], lab.pid
    lab.get(lab.p(f"/lab/evaluations/{e['id']}"), 404)
    lab.post(lab.p("/lab/evaluations"), body, 404)
    lab.pid = first
    lab.delete(lab.p(f"/lab/models/{model['id']}"), 409)
    lab.delete(lab.p(f"/lab/evaluations/{e['id']}"))
    lab.delete(lab.p(f"/lab/models/{model['id']}"))


def test_dataset_used_by_an_evaluation_cannot_be_deleted(lab):
    dataset = lab.suite("instruction-core")
    lab.run([lab.add()], dataset)
    assert "model evaluations" in lab.delete(lab.p(f"/datasets/{dataset['dataset_id']}"), 409)["error"]["message"]


def test_project_with_evaluations_can_be_deleted(lab):
    lab.run([lab.add()], lab.suite())
    lab.post(lab.p("/delete"), {"confirm": "Project"}, 200)
    with session_scope() as db:
        assert (
            not db.scalar(select(Project))
            and not db.scalar(select(ModelProfile))
            and not db.scalar(select(ModelResponse))
        )


def test_evaluator_validation(lab, agent, join):
    judge = lab.post(lab.p("/evaluators"), {"name": "Judge", "type": "llm_judge", "threshold": 0.5,
        "config": {"provider": "synthetic", "model": "sim-atlas"}})  # fmt: skip
    version = lab.get(lab.p(f"/evaluators/{judge['id']}"))["versions"][0]["id"]
    second = join("reviewer")
    for i in range(3):
        run = lab.post(lab.p(f"/agents/{agent['id']}/runs"), {"input": "What is 2 + 3?", "expected": "5"}, 202)
        lab.post(lab.p(f"/runs/{run['id']}/evaluate"), {"evaluator_version_id": version, "repeats": 3}, 200)
        lab.post(lab.p(f"/runs/{run['id']}/reviews"), {"passed": True})
        second.post(second.p(f"/runs/{run['id']}/reviews"), {"passed": i > 0})
    v = lab.get(lab.p(f"/evaluators/{judge['id']}/validation"))
    row = v["versions"][0]
    assert row["scored"] == row["self_judged"] == 9  # the judge is the model it judges, so nothing counts as evidence
    assert row["human_pairs"] == 0 and row["agreement"] is None
    assert v["reviewers"]["shared_judgements"] == 3 and v["reviewers"]["agreement"] == pytest.approx(2 / 3)
    assert len(v["needs_adjudication"]) == 1


def test_agent_benchmark_names_what_changed():
    from agentops_server.engine.benchmarks import config_changes

    changes = config_changes(
        {"model": "a", "temperature": 0, "credential_id": "1"}, {"model": "b", "temperature": 0, "credential_id": "2"}
    )
    assert changes == [{"setting": "model", "from": "a", "to": "b"}]


def test_upgrade_keeps_existing_data(tmp_path):
    """A database from before the lab gains tables and columns, and loses nothing in either direction."""
    import os
    import sqlite3
    import subprocess
    import sys

    from agentops_server.config import BACKEND_DIR

    path = tmp_path / "old.db"
    env = {**os.environ, "AGENTOPS_DATABASE_URL": f"sqlite:///{path}"}

    def alembic(*command):
        done = subprocess.run(
            [sys.executable, "-m", "alembic", *command],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr[-1500:]

    alembic("upgrade", "0001")
    given = {
        "workspaces": {"id": "w"},
        "projects": {"id": "p", "workspace_id": "w"},
        "datasets": {"id": "d", "project_id": "p", "description": "kept"},
        "dataset_versions": {"id": "v", "dataset_id": "d"},
        "test_cases": {"id": "c", "version_id": "v"},
    }
    with sqlite3.connect(path) as db:
        for table, values in given.items():
            for _, name, kind, required, *_ in db.execute(f"PRAGMA table_info({table})").fetchall():
                if required and name not in values:
                    values[name] = {"JSON": "{}", "DATETIME": "2026-01-01 00:00:00"}.get(
                        kind, 0 if kind in {"BOOLEAN", "INTEGER"} else "x"
                    )
            marks = ", ".join("?" * len(values))
            db.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", list(values.values()))

    def contents():
        with sqlite3.connect(path) as db:
            return [
                db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("projects", "datasets", "dataset_versions", "test_cases")
            ]

    alembic("upgrade", "head")
    assert contents() == [1, 1, 1, 1]
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT governance, description FROM datasets").fetchone() == ("{}", "kept")
    alembic("downgrade", "0001")
    assert contents() == [1, 1, 1, 1]
