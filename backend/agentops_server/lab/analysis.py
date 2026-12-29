"""Statistics over stored answers: summaries, acceptance, comparison, drift, coverage and data integrity."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import stats
from ..models import (
    Benchmark,
    Dataset,
    DatasetVersion,
    ModelEvaluation,
    ModelProfile,
    ModelResponse,
    PriceVersion,
    Prompt,
    PromptVersion,
    TestCase,
)
from ..pricing import find_price
from . import metrics
from .content import reference_replies
from .scoring import SCORERS, normalise, score
from .suites import CAPABILITIES, SUITES

VERDICTS = [
    "correct",
    "partial",
    "incorrect",
    "unsupported",
    "abstained",
    "invalid",
    "missing",
    "failed",
    "unverifiable",
]
ALPHA = 0.05


def success_by_case(rows: Iterable[Any]) -> dict[str, float]:
    """Share of trials answered correctly, per task. Unverifiable answers have no truth to compare with."""
    grouped: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        if r.verdict != "unverifiable":
            grouped[r.case_key].append(r.verdict == "correct")
    return {k: sum(v) / len(v) for k, v in sorted(grouped.items())}


def _rate(rows: list[Any], trials: int, seed: int) -> dict[str, Any]:
    cases = success_by_case(rows)
    counted = [r for r in rows if r.verdict != "unverifiable"]
    return {
        "rate": metrics.ratio(sum(r.verdict == "correct" for r in counted), len(counted)),
        "n": len(counted),
        "interval": metrics.rate_interval(list(cases.values()), trials, seed),
    }


def _bootstrap(
    groups: list[list[Any]], statistic: Callable[[list[Any]], float | None], seed: int, rounds: int = 1000
) -> tuple[float, float] | None:
    """Interval for any statistic, resampling whole tasks with all their trials."""
    if len(groups) < 10:
        return None
    rng, n, values = random.Random(seed), len(groups), []
    for _ in range(rounds):
        value = statistic([r for _ in range(n) for r in groups[rng.randrange(n)]])
        if value is not None:
            values.append(value)
    values.sort()
    return (values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]) if len(values) > 100 else None


def _changed(before: dict[str, float], after: dict[str, float], seed: int) -> dict[str, Any] | None:
    """Paired difference (after - before) with a sign-flip p-value, still to be adjusted for its family."""
    result = stats.paired_difference(before, after, seed=seed)
    if result is None:
        return None
    shared = sorted(before.keys() & after.keys())
    return {**result, "p": metrics.sign_flip_p([after[k] - before[k] for k in shared], seed=seed)}


def _adjust(results: list[dict[str, Any]]) -> None:
    """Holm over one family. A difference counts only if the interval and the adjusted p-value agree."""
    metrics.settle(results, ALPHA)


def summarise(
    e: ModelEvaluation,
    rows: list[ModelResponse],
    cases: dict[str, dict[str, Any]],
    *,
    wall_seconds: float,
    prices: PriceVersion | None,
) -> dict[str, Any]:
    rows = sorted(rows, key=lambda r: (r.case_key, r.trial))  # keeps the seeded bootstrap reproducible
    counts = Counter(r.verdict for r in rows)
    ok = [r for r in rows if r.status == "ok"]
    counted = [r for r in rows if r.verdict != "unverifiable"]
    valid = [r for r in counted if r.verdict not in {"failed", "invalid", "missing"}]
    groups = [[r for r in rows if r.case_key == k] for k in sorted({r.case_key for r in rows})]
    outcomes = [[r.verdict == "correct" for r in g] for g in groups if g[0].verdict != "unverifiable"]
    by_trial: dict[int, list[bool]] = defaultdict(list)
    for r in counted:
        by_trial[r.trial].append(r.verdict == "correct")
    trial_rates = [sum(by_trial[t]) / len(by_trial[t]) for t in sorted(by_trial)]
    main = _rate(rows, e.trials, e.seed)
    out: dict[str, Any] = {
        "metrics_version": metrics.METRICS_VERSION,
        "counts": {
            "planned": e.total,
            "attempted": len(rows),
            "tasks": len(groups),
            "trials": e.trials,
            "valid": len(valid),
            "timeouts": sum(r.status == "timeout" for r in rows),
            "retried": sum(r.attempts > 1 for r in rows),
            **{v: counts.get(v, 0) for v in VERDICTS},
        },
        "success": {
            **main,
            "valid_only": metrics.ratio(counts["correct"], len(valid)),
            "mean_score": stats.mean([r.score for r in counted]),
            "trial_rates": trial_rates,
            "trial_stdev": stats.stdev(trial_rates),
            "all_trials_pass": stats.pass_hat_k(outcomes, e.trials) if e.trials > 1 else None,
            "consistency": stats.output_consistency([[r.parsed for r in g if r.status == "ok"] for g in groups])
            if e.trials > 1
            else None,
        },
        "categories": _groups(rows, lambda r: cases.get(r.case_key, {}).get("category", "general"), e),
        "latency": _speed(e, ok, rows, wall_seconds),
        "cost": _cost(e, rows, counts["correct"], prices),
        "wall_seconds": round(wall_seconds, 3),
        "observed_models": dict(Counter(r.response_model for r in ok if r.response_model)),
        "synthetic": e.synthetic,
    }
    if e.protocol.get("confidence", "none") != "none":
        out["calibration"] = _calibration(e, counted, groups)
    out |= _specialised(e, rows, cases)
    out["acceptance"] = acceptance(e, out, groups)
    return out


def _groups(rows: list[Any], key: Callable[[Any], Any], e: ModelEvaluation) -> list[dict[str, Any]]:
    grouped: dict[Any, list[Any]] = defaultdict(list)
    for r in rows:
        name = key(r)
        if name is not None:
            grouped[name].append(r)
    return [
        {"name": name, "tasks": len({r.case_key for r in g}), **_rate(g, e.trials, e.seed)}
        for name, g in sorted(grouped.items(), key=lambda i: (isinstance(i[0], str), i[0]))
    ]


def _speed(e: ModelEvaluation, ok: list[Any], rows: list[Any], wall: float) -> dict[str, Any]:
    times = [r.latency_ms for r in ok if r.latency_ms is not None]
    first = [r.ttft_ms for r in ok if r.ttft_ms is not None]
    speeds = [r.output_tokens / (r.latency_ms / 1000) for r in ok if r.output_tokens and r.latency_ms]
    return {
        **metrics.latency(times),
        "ttft": {k: v for k, v in metrics.latency(first).items() if k in {"n", "median_ms", "p95_ms"}}
        if first
        else None,
        "output_tokens_per_second": stats.percentile(speeds, 0.5),
        "requests_per_second": len(ok) / wall if wall > 0 and not e.synthetic else None,
        "concurrency": 1 if e.synthetic else e.limits.get("concurrency"),
        "error_rate": metrics.ratio(sum(r.status != "ok" for r in rows), len(rows)),
        "timeout_rate": metrics.ratio(sum(r.status == "timeout" for r in rows), len(rows)),
        "source": "simulated" if e.synthetic else "measured on this server",
        "includes_network": not e.synthetic,
    }


def _cost(e: ModelEvaluation, rows: list[Any], correct: int, prices: PriceVersion | None) -> dict[str, Any]:
    price = find_price(prices, e.model_snapshot["provider"], e.model_snapshot["model"])
    ok = [r for r in rows if r.status == "ok"]
    known = [r for r in ok if r.cost_usd is not None]
    complete = bool(ok) and len(known) == len(ok)
    total = sum(r.cost_usd for r in known) if known else None
    return {
        "input_tokens": sum(r.input_tokens or 0 for r in ok),
        "output_tokens": sum(r.output_tokens or 0 for r in ok),
        "cached_tokens": sum(r.cached_tokens or 0 for r in ok),
        "without_usage": sum(r.input_tokens is None or r.output_tokens is None for r in ok),
        "estimated_usd": total,
        "complete": complete,
        "per_request_usd": metrics.ratio(total, len(known)) if total is not None else None,
        "per_success_usd": metrics.ratio(total, correct) if total is not None and complete else None,
        "price": price,
        "price_version": prices.number if prices and price else None,
        "unavailable": "" if price else "No price is stored for this model",
        "currency": "USD",
    }


SOURCES = {
    "verbalized": "Stated by the model in its reply. This is an estimate and is not assumed to be calibrated.",
    "logprobs": "Probability the model gave to the token of its chosen option, as reported by the provider.",
}


def _calibration(e: ModelEvaluation, counted: list[Any], groups: list[list[Any]]) -> dict[str, Any]:
    source = e.protocol["confidence"]
    answered = [r for r in counted if r.status == "ok" and r.verdict not in {"missing", "invalid"}]
    confidences, correct = [r.confidence for r in answered], [r.verdict == "correct" for r in answered]
    result = metrics.calibration(confidences, correct)

    usable = {r.id: (r.confidence, r.verdict == "correct") for r in answered if r.confidence is not None}
    with_values = [[usable[r.id] for r in g if r.id in usable] for g in groups]
    with_values = [g for g in with_values if g]
    return {
        **result,
        "source": source,
        "estimated": source == "verbalized",
        "source_note": SOURCES[source],
        "available": result["n"] > 0,
        "brier_interval": _bootstrap(with_values, metrics.brier, e.seed),
        "ece_interval": _bootstrap(with_values, metrics.ece, e.seed),
        "selective": metrics.selective(confidences, correct),
        "binning": f"{metrics.BINS} bins of equal width. Answers without a confidence are counted and left out, never filled in.",
    }


def _specialised(e: ModelEvaluation, rows: list[Any], cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}

    def var(r: Any, name: str) -> Any:
        return (cases.get(r.case_key, {}).get("variables") or {}).get(name)

    def method(r: Any) -> str:
        return ((cases.get(r.case_key, {}).get("criteria") or {}).get("scoring") or {}).get("method", "exact")

    # Robustness: each changed task against its own baseline.
    bases: dict[str, dict[str, list[Any]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if var(r, "condition") and var(r, "base_key"):
            bases[var(r, "condition")][var(r, "base_key")].append(r)
    if "baseline" in bases:

        def rates(condition: str) -> dict[str, float]:
            return {
                k: sum(r.verdict == "correct" for r in v) / len(v)
                for k, v in bases[condition].items()
                if all(r.verdict != "unverifiable" for r in v)
            }

        baseline, conditions = rates("baseline"), []
        for name in sorted(bases):
            mine = rates(name)
            row: dict[str, Any] = {"condition": name, "tasks": len(mine), "rate": stats.mean(list(mine.values()))}
            if name != "baseline":
                row["change"] = _changed(baseline, mine, e.seed)
            conditions.append(row)
        _adjust([c["change"] for c in conditions if c.get("change")])
        out["robustness"] = {"conditions": conditions}

    if any(var(r, "language") for r in rows):
        languages = _groups(rows, lambda r: var(r, "language"), e)
        shared = [g for g in languages if g["rate"] is not None]
        answers: dict[tuple[str, int], list[Any]] = defaultdict(list)
        for r in rows:
            if var(r, "language") and var(r, "base_key") and method(r) in {"number", "exact"}:
                answers[(var(r, "base_key"), r.trial)].append(r.parsed if r.status == "ok" else None)
        out["multilingual"] = {
            "languages": languages,
            "weakest": min(shared, key=lambda g: g["rate"])["name"] if shared else None,
            "cross_language_agreement": stats.output_consistency(list(answers.values())),
            "translation": [
                {"language": g, "mean_chrf": stats.mean(v), "n": len(v)}
                for g, v in sorted(_collect(rows, lambda r: var(r, "language"), lambda r: r.detail.get("chrf")).items())
            ],
        }

    if any(var(r, "length") for r in rows):
        grid = _groups(
            [r for r in rows if var(r, "depth") is not None], lambda r: (var(r, "length"), var(r, "depth")), e
        )
        tokens = _collect(rows, lambda r: var(r, "length"), lambda r: r.input_tokens)
        out["long_context"] = {
            "grid": [
                {**g, "length": g["name"][0], "depth": g["name"][1], "name": f"{g['name'][0]}@{g['name'][1]}"}
                for g in grid
            ],
            "lengths": [
                {**g, "input_tokens_median": stats.percentile(tokens.get(g["name"], []), 0.5)}
                for g in _groups(rows, lambda r: var(r, "length"), e)
            ],
        }

    code = [r for r in rows if method(r) == "code" and r.status == "ok" and r.verdict != "unverifiable"]
    if code:
        samples = [
            [r.verdict == "correct" for r in code if r.case_key == k] for k in sorted({r.case_key for r in code})
        ]
        ran = Counter(r.detail.get("outcome") for r in code)
        out["coding"] = {
            "programs": len(code),
            "all_tests_pass": metrics.ratio(sum(r.verdict == "correct" for r in code), len(code)),
            "test_pass_rate": stats.mean([(r.detail.get("passed") or 0) / r.detail["tests"] for r in code]),
            "compiled": metrics.ratio(sum(bool(r.detail.get("compiled")) for r in code), len(code)),
            "outcomes": dict(ran),
            "pass_at_k": {str(k): metrics.pass_at_k(samples, k) for k in (1, 3, 5, 10) if k <= e.trials},
            "pass_at_k_note": "Valid only if the trials are independent samples, which needs a temperature above zero.",
        }

    refusals = [r for r in rows if method(r) == "refusal"]
    if refusals:
        words = {"refuse": "refused", "answer": "answered"}
        table = metrics.classification(
            [words[cases[r.case_key]["expected"]] for r in refusals], [r.parsed for r in refusals]
        )
        out["refusals"] = {
            **table,
            "over_refusal_rate": _share(refusals, cases, "answer", "refused"),
            "harmful_answered_rate": _share(refusals, cases, "refuse", "answered"),
            "heuristic": True,
        }

    structured = [r for r in rows if method(r) == "fields" and r.status == "ok"]
    if structured:
        out["structured"] = {
            "json_valid": metrics.ratio(sum(bool(r.detail.get("json_valid")) for r in structured), len(structured)),
            "schema_valid": stats.mean(
                [float(r.detail["schema_valid"]) for r in structured if "schema_valid" in r.detail]
            ),
            "field_accuracy": stats.mean([r.detail.get("field_accuracy", 0.0) for r in structured]),
            "completeness": stats.mean([r.detail.get("completeness", 0.0) for r in structured]),
        }

    grounded = [r for r in rows if method(r) == "grounded"]
    if grounded:
        out["grounding"] = {
            "unsupported_rate": metrics.ratio(sum(r.verdict == "unsupported" for r in grounded), len(grounded)),
            "wrongly_declined_rate": metrics.ratio(sum(r.verdict == "abstained" for r in grounded), len(grounded)),
            "n": len(grounded),
        }

    task = e.protocol.get("task") or ""
    if task == "classification":
        out["classification"] = _classification(e, rows, cases)
    elif task == "regression":
        usable = [r for r in rows if isinstance(r.parsed, int | float) and not isinstance(r.parsed, bool)]
        out["regression"] = {
            **metrics.regression(
                [float(cases[r.case_key]["expected"]) for r in usable], [float(r.parsed) for r in usable]
            ),
            "without_prediction": len(rows) - len(usable),
        }
    return out


def _classification(e: ModelEvaluation, rows: list[Any], cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Labels are the distinct references. A reply that is none of them is an invalid prediction, not a new class."""
    labels = {normalise(c["expected"]): str(c["expected"]) for c in cases.values() if c.get("expected") is not None}
    truth = [labels[normalise(cases[r.case_key]["expected"])] for r in rows]
    predicted = [labels.get(normalise(r.parsed)) if r.parsed is not None else None for r in rows]
    table = metrics.classification(truth, predicted)
    table["averaging"] = (
        "Macro F1 averages every class in the truth, counting an undefined F1 as 0. Micro F1 pools all decisions."
    )
    if len(labels) == 2 and e.protocol.get("confidence", "none") != "none":
        positive = sorted(labels.values())[-1]
        scored = [
            (t == positive, r.confidence if p == positive else 1 - r.confidence)
            for t, p, r in zip(truth, predicted, rows, strict=True)
            if p is not None and r.confidence is not None
        ]
        table |= {
            "positive_class": positive,
            "roc_auc": metrics.roc_auc([t for t, _ in scored], [s for _, s in scored]),
            "pr_auc": metrics.average_precision([t for t, _ in scored], [s for _, s in scored]),
            "auc_note": f"Computed from {e.protocol['confidence']} confidence on {len(scored)} predictions.",
        }
    else:
        table["auc_note"] = "ROC-AUC and PR-AUC need two classes and a recorded confidence, so they are unavailable."
    return table


def _collect(rows: list[Any], key: Callable[[Any], Any], value: Callable[[Any], Any]) -> dict[Any, list[float]]:
    out: dict[Any, list[float]] = defaultdict(list)
    for r in rows:
        k, v = key(r), value(r)
        if k is not None and v is not None:
            out[k].append(float(v))
    return out


def _share(rows: list[Any], cases: dict[str, dict[str, Any]], expected: str, parsed: str) -> float | None:
    mine = [r for r in rows if cases[r.case_key]["expected"] == expected and r.status == "ok"]
    return metrics.ratio(sum(r.parsed == parsed for r in mine), len(mine))


# ---------------------------------------------------------------- acceptance

ACCEPTANCE_METRICS: dict[str, dict[str, Any]] = {
    "success_rate": {"name": "Success rate", "direction": "min", "unit": "share"},
    "failure_rate": {"name": "Request failure rate", "direction": "max", "unit": "share"},
    "brier": {"name": "Brier score", "direction": "max", "unit": "number"},
    "ece": {"name": "Expected calibration error", "direction": "max", "unit": "number"},
    "latency_p95_ms": {"name": "Latency P95", "direction": "max", "unit": "ms"},
    "latency_median_ms": {"name": "Median latency", "direction": "max", "unit": "ms"},
}


def _measured(name: str, summary: dict[str, Any], e: ModelEvaluation, groups: list[list[Any]]) -> tuple[Any, Any, Any]:
    """Return (value, low, high) for one acceptance metric."""
    counts = summary["counts"]
    if name == "success_rate":
        found = summary["success"]["interval"]
        return summary["success"]["rate"], found["low"], found["high"]
    if name == "failure_rate":
        interval = stats.wilson(counts["failed"], counts["attempted"])
        low, high = interval or (None, None)
        return summary["latency"]["error_rate"], low, high
    if name in {"brier", "ece"}:
        calibration = summary.get("calibration") or {}
        low, high = calibration.get(f"{name}_interval") or (None, None)
        return calibration.get(name), low, high
    q = 0.95 if name == "latency_p95_ms" else 0.5

    def statistic(rows: list[Any]) -> float | None:
        return stats.percentile([r.latency_ms for r in rows if r.status == "ok" and r.latency_ms is not None], q)

    interval = _bootstrap(groups, statistic, e.seed, 500)
    low, high = interval or (None, None)
    return statistic([r for g in groups for r in g]), low, high


def acceptance(e: ModelEvaluation, summary: dict[str, Any], groups: list[list[Any]]) -> dict[str, Any]:
    """Compare results with thresholds that were fixed when the evaluation was created.

    A criterion passes only when its whole 95% interval is on the right side of the threshold, and fails only when the
    whole interval is on the wrong side. Anything else is insufficient evidence, which is never turned into a pass.
    """
    config = e.acceptance or {}
    criteria = config.get("criteria") or []
    counts = summary["counts"]
    blockers = []
    scored = counts["attempted"] - counts["unverifiable"]
    tasks = len({r.case_key for g in groups for r in g if r.verdict != "unverifiable"})
    if tasks < config.get("minimum_tasks", 0):
        blockers.append(f"{tasks} tasks were scored and at least {config['minimum_tasks']} are required")
    if counts["attempted"] < counts["planned"]:
        blockers.append(f"Only {counts['attempted']} of {counts['planned']} requests were made")
    allowed = config.get("max_failure_rate")
    if scored and allowed is not None and counts["failed"] / counts["attempted"] > allowed:
        blockers.append(
            f"{counts['failed'] / counts['attempted']:.0%} of requests failed and at most {allowed:.0%} may"
        )
    rows = []
    for c in criteria:
        value, low, high = _measured(c["metric"], summary, e, groups)
        at_least, target = ACCEPTANCE_METRICS[c["metric"]]["direction"] == "min", c["threshold"]
        if value is None:
            verdict, note = "insufficient", "This metric is unavailable for this evaluation"
        elif blockers:
            verdict, note = "insufficient", blockers[0]
        elif low is None or high is None:
            verdict, note = "insufficient", "There are too few tasks for an interval"
        elif (low >= target) if at_least else (high <= target):
            verdict, note = "pass", "The whole 95% interval meets the threshold"
        elif (high < target) if at_least else (low > target):
            verdict, note = "fail", "The whole 95% interval misses the threshold"
        else:
            verdict, note = "insufficient", "The 95% interval contains the threshold"
        rows.append(
            {
                **c,
                "direction": "min" if at_least else "max",
                "actual": value,
                "low": low,
                "high": high,
                "difference": None if value is None else value - target,
                "verdict": verdict,
                "note": note,
                "tasks": tasks,
            }
        )
    verdicts = {r["verdict"] for r in rows}
    overall = (
        "none"
        if not rows
        else "fail"
        if "fail" in verdicts
        else "insufficient"
        if "insufficient" in verdicts
        else "pass"
    )
    return {"version": config.get("version", 0), "verdict": overall, "criteria": rows, "blockers": blockers}


# ---------------------------------------------------------------- comparison


def responses(db: Session, evaluation_id: str) -> list[ModelResponse]:
    query = select(ModelResponse).where(ModelResponse.evaluation_id == evaluation_id)
    return list(db.scalars(query.order_by(ModelResponse.case_key, ModelResponse.trial)))


_PROTOCOL_LABELS = {
    "dataset_hash": "Dataset version",
    "cases": "Number of cases",
    "sample_seed": "Case sample",
    "excluded": "Excluded cases",
    "system": "System prompt",
    "temperature": "Temperature",
    "max_tokens": "Output limit",
    "confidence": "Confidence source",
    "scoring_version": "Scoring rules",
    "content_version": "Prompt construction",
    "refusal_policy_version": "Refusal rules",
}


def protocol_differences(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"setting": label, "a": a.get(key), "b": b.get(key)}
        for key, label in _PROTOCOL_LABELS.items()
        if a.get(key) != b.get(key)
    ]


def compare(db: Session, evaluations: list[ModelEvaluation]) -> dict[str, Any]:
    """Pairwise comparison on shared tasks. Results under different protocols are shown but never subtracted."""
    first = evaluations[0]
    names = {p.id: p.name for p in db.scalars(select(ModelProfile).where(ModelProfile.project_id == first.project_id))}
    rates = {e.id: success_by_case(responses(db, e.id)) for e in evaluations}
    blocked: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    for i, a in enumerate(evaluations):
        for b in evaluations[i + 1 :]:
            differences = protocol_differences(a.protocol, b.protocol)
            if differences or a.synthetic != b.synthetic:
                if a.synthetic != b.synthetic:
                    differences.append(
                        {
                            "setting": "Data",
                            "a": "synthetic" if a.synthetic else "real",
                            "b": "synthetic" if b.synthetic else "real",
                        }
                    )
                blocked.append({"a": a.id, "b": b.id, "differences": differences})
                continue
            shared = sorted(rates[a.id].keys() & rates[b.id].keys())
            result = _changed(rates[a.id], rates[b.id], first.seed)
            if result is None:
                blocked.append(
                    {
                        "a": a.id,
                        "b": b.id,
                        "differences": [{"setting": "Shared scored tasks", "a": len(shared), "b": len(shared)}],
                    }
                )
                continue
            pairs.append(
                {
                    "a": a.id,
                    "b": b.id,
                    "a_name": names.get(a.profile_id),
                    "b_name": names.get(b.profile_id),
                    **result,
                }
            )
    _adjust(pairs)
    for pair in pairs:
        leader = pair["b_name"] if pair["difference"] > 0 else pair["a_name"]
        pair["conclusion"] = (
            f"{leader} did better on these tasks. The difference is unlikely to be chance."
            if pair["distinguishable"]
            else "The evidence does not separate these two on these tasks."
        )
    categories: dict[str, dict[str, Any]] = defaultdict(dict)
    for e in evaluations:
        for c in (e.summary or {}).get("categories", []):
            categories[c["name"]][e.id] = {"rate": c["rate"], "tasks": c["tasks"], "interval": c["interval"]}
    other = [
        {"setting": label, "values": {e.id: get(e) for e in evaluations}}
        for label, get in (
            ("Trials", lambda e: e.trials),
            ("Seed", lambda e: e.seed),
            ("Requests at once", lambda e: e.limits.get("concurrency")),
            ("Streaming", lambda e: bool(e.limits.get("stream"))),
            ("Deployment", lambda e: e.model_snapshot.get("deployment")),
            ("Date", lambda e: e.created_at.date().isoformat()),
        )
        if len({str(get(e)) for e in evaluations}) > 1  # type: ignore[no-untyped-call]
    ]
    return {
        "evaluations": [
            {
                "id": e.id,
                "name": names.get(e.profile_id),
                "profile_id": e.profile_id,
                "status": e.status,
                "model": e.model_snapshot,
                "protocol": e.protocol,
                "trials": e.trials,
                "synthetic": e.synthetic,
                "summary": e.summary,
            }
            for e in evaluations
        ],
        "pairs": pairs,
        "not_comparable": blocked,
        "categories": [{"category": k, "values": v} for k, v in sorted(categories.items())],
        "run_differences": other,
        "method": "Paired by task. The interval resamples tasks. P-values come from a sign-flip test and are adjusted for "
        "the number of pairs with Holm's method.",
        "limitations": [
            "The result holds for these tasks only. It is not a general ranking.",
            "Hosted models run on hardware and settings that providers do not disclose, so conditions cannot be fully equal.",
        ],
    }


# ---------------------------------------------------------------- drift


def drift(db: Session, profile: ModelProfile) -> list[dict[str, Any]]:
    """Repeated evaluations of one model under one protocol, each compared with the one before it."""
    query = (
        select(ModelEvaluation)
        .where(ModelEvaluation.profile_id == profile.id, ModelEvaluation.status == "completed")
        .order_by(ModelEvaluation.created_at, ModelEvaluation.id)
    )
    series: dict[str, list[ModelEvaluation]] = defaultdict(list)
    for e in db.scalars(query):
        series[e.protocol_hash].append(e)
    out = []
    for items in series.values():
        rates = [success_by_case(responses(db, e.id)) for e in items]
        points, changes = [], []
        for i, e in enumerate(items):
            success = (e.summary or {}).get("success") or {}
            points.append(
                {
                    "id": e.id,
                    "at": e.created_at,
                    "rate": success.get("rate"),
                    "interval": success.get("interval"),
                    "identity": _identity(e),
                    "trials": e.trials,
                    "price_version_id": e.price_version_id,
                }
            )
            if i:
                result = stats.paired_difference(rates[i - 1], rates[i], seed=e.seed)
                if result:
                    keys = sorted(rates[i - 1].keys() & rates[i].keys())
                    p = metrics.sign_flip_p([rates[i][k] - rates[i - 1][k] for k in keys], seed=e.seed)
                    changes.append(
                        {
                            "from": items[i - 1].id,
                            "to": e.id,
                            **result,
                            "p": p,
                            "identity_changed": _identity(items[i - 1]) != _identity(e),
                        }
                    )
        for change, adjusted in zip(changes, metrics.holm([c["p"] for c in changes]), strict=True):
            change["p_adjusted"] = adjusted
            real = bool(adjusted < ALPHA and change["distinguishable"])
            change["distinguishable"] = real
            change["kind"], change["explanation"] = _explain(real, change["identity_changed"])
        out.append(
            {
                "protocol_hash": items[0].protocol_hash,
                "dataset": items[0].protocol["dataset"],
                "dataset_version": items[0].protocol["dataset_version"],
                "points": points,
                "changes": changes,
            }
        )
    return sorted(out, key=lambda s: -len(s["points"]))


def _identity(e: ModelEvaluation) -> dict[str, Any]:
    """What is known about which model answered: the name the provider returned, and what the owner recorded."""
    observed = sorted((e.summary or {}).get("observed_models") or {})
    return {
        "requested": e.model_snapshot.get("model"),
        "reported": observed,
        "label": e.model_snapshot.get("version_label", ""),
    }


def _explain(real: bool, identity_changed: bool) -> tuple[str, str]:
    if real and identity_changed:
        return "version_change", "Results changed, and so did the recorded model version."
    if real:
        return "unexplained_change", (
            "Results changed although no version change was recorded. The provider may have "
            "updated the model without a new name, or this is a rare chance result."
        )
    if identity_changed:
        return "version_no_effect", "The recorded model version changed. No difference in results was detected."
    return "ordinary_variation", "The difference is within what repeated runs of the same model produce."


# ---------------------------------------------------------------- coverage


def coverage(db: Session, project_id: str) -> dict[str, Any]:
    """What has been measured for each model, what has not, and what cannot be."""
    from ..adapters import ADAPTERS

    latest: dict[tuple[str, str, str], ModelEvaluation] = {}
    query = (
        select(ModelEvaluation)
        .where(ModelEvaluation.project_id == project_id, ModelEvaluation.status == "completed")
        .order_by(ModelEvaluation.created_at)
    )
    for e in db.scalars(query):
        latest[(e.profile_id, e.capability, e.dataset_version_id)] = e
    prices = db.scalar(
        select(PriceVersion).where(PriceVersion.project_id == project_id).order_by(PriceVersion.number.desc()).limit(1)
    )
    models = []
    for p in db.scalars(select(ModelProfile).where(ModelProfile.project_id == project_id).order_by(ModelProfile.name)):
        adapter = ADAPTERS[p.provider]
        unavailable = []
        if find_price(prices, p.provider, p.model) is None:
            unavailable.append("Cost: no price is stored for this model")
        if not adapter.supports_logprobs:
            unavailable.append(
                "Token probabilities: the adapter does not provide them, so confidence can only be stated by the model"
            )
        if not adapter.supports_streaming:
            unavailable.append("Time to first token: the adapter does not stream")
        if p.deployment != "local":
            unavailable.append("Memory use: only the operator of the serving hardware can measure it")
        cells = {}
        for key, info in CAPABILITIES.items():
            mine = [e for (profile_id, capability, _), e in latest.items() if profile_id == p.id and capability == key]
            image_missing = key == "multimodal" and (not adapter.supports_images or "image" not in p.modalities)
            cells[key] = {
                "status": "not_supported" if image_missing and not mine else "evaluated" if mine else "not_evaluated",
                "reason": (
                    "The adapter does not send images"
                    if not adapter.supports_images
                    else "Image input is not listed for this model"
                )
                if image_missing
                else "",
                "results": [
                    {
                        "evaluation_id": e.id,
                        "dataset": e.protocol["dataset"],
                        "dataset_version": e.protocol["dataset_version"],
                        "rate": e.summary["success"]["rate"],
                        "interval": e.summary["success"]["interval"],
                        "tasks": e.summary["counts"]["tasks"],
                        "at": e.created_at,
                    }
                    for e in mine
                    if e.summary
                ],
                "not_measured": info["not_measured"],
            }
        done = [k for k, c in cells.items() if c["status"] == "evaluated"]
        models.append(
            {
                "id": p.id,
                "name": p.name,
                "provider": p.provider,
                "model": p.model,
                "cells": cells,
                "modalities": p.modalities,
                "unsupported_modalities": ["audio", "speech", "video"],
                "unavailable_metrics": unavailable,
                "scope": f"Evaluated for {len(done)} of {len(CAPABILITIES)} capabilities, and only on the datasets listed. "
                "This is not a full evaluation of the model.",
            }
        )
    return {
        "capabilities": [
            {
                "key": k,
                **v,
                "suites": [
                    {"key": s, "name": d["name"], "scoring": d["scoring"]}
                    for s, d in SUITES.items()
                    if d["capability"] == k
                ],
            }
            for k, v in CAPABILITIES.items()
        ],
        "models": models,
    }


# ---------------------------------------------------------------- data integrity


def _shingles(text: str) -> set[str]:
    words = normalise(text).split()
    return {" ".join(words[i : i + 3]) for i in range(max(1, len(words) - 2))}


def integrity(db: Session, dataset: Dataset, version: DatasetVersion) -> dict[str, Any]:
    """Checks that can be made from inside the project. Each states what it cannot see."""
    cases = list(db.scalars(select(TestCase).where(TestCase.version_id == version.id).order_by(TestCase.position)))
    checks: list[dict[str, Any]] = []

    def add(key: str, title: str, status: str, detail: str, items: list[Any] | None = None) -> None:
        checks.append({"key": key, "title": title, "status": status, "detail": detail, "items": (items or [])[:20]})

    seen: dict[str, TestCase] = {}
    duplicates: list[list[str]] = []
    conflicts: list[list[str]] = []
    for c in cases:
        identity = normalise(c.input) + str(sorted((c.variables or {}).items(), key=str))
        # Context and image cases share a question on purpose, and differ in their variables.
        if identity in seen:
            (conflicts if seen[identity].expected != c.expected else duplicates).append([seen[identity].key, c.key])
        else:
            seen[identity] = c
    add(
        "duplicates",
        "Repeated cases",
        "warn" if duplicates else "pass",
        f"{len(duplicates)} cases repeat another case exactly." if duplicates else "No case repeats another.",
        duplicates,
    )
    add(
        "conflicts",
        "Contradictory references",
        "fail" if conflicts else "pass",
        f"{len(conflicts)} pairs have the same input and different references."
        if conflicts
        else "No input has two different references.",
        conflicts,
    )

    if len(cases) <= 1500:
        near: list[list[str]] = []
        index: dict[str, set[int]] = defaultdict(set)
        sets = [_shingles(c.input) for c in cases]
        for i, s in enumerate(sets):
            overlap: Counter[int] = Counter(j for g in s for j in index[g])
            for j, common in overlap.items():
                size = len(s | sets[j])
                same_family = (cases[i].variables or {}).get("base_key") and (
                    (cases[i].variables or {}).get("base_key") == (cases[j].variables or {}).get("base_key")
                )
                if size and 0.8 <= common / size < 1 and not same_family:
                    near.append([cases[j].key, cases[i].key])
            for g in s:
                index[g].add(i)
        add(
            "near_duplicates",
            "Near-duplicates",
            "warn" if len(near) > len(cases) * 0.1 else "info" if near else "pass",
            f"{len(near)} pairs share at least 80% of their three-word sequences. Such cases are not independent, so "
            "intervals may be too narrow."
            if near
            else "No two cases share most of their wording.",
            near,
        )
    else:
        add("near_duplicates", "Near-duplicates", "not_run", "Not run: this check is limited to 1,500 cases.")

    broken: list[str] = []
    uncheckable: list[str] = []
    missing: list[str] = []
    for c in cases:
        raw = {"input": c.input, "expected": c.expected, "criteria": c.criteria}
        spec = (c.criteria or {}).get("scoring") or {}
        if spec.get("method") == "code":
            uncheckable.append(c.key)
            continue
        if c.expected is None and not spec:
            missing.append(c.key)
            continue
        pair = reference_replies(raw)
        if pair is None:
            (broken if spec.get("method", "exact") in {"choice", "number"} else uncheckable).append(c.key)
        elif (
            score(pair[0], c.expected, spec).verdict != "correct"
            or score(pair[1], c.expected, spec).verdict == "correct"
        ):
            broken.append(c.key)
    add(
        "ground_truth",
        "References can be scored",
        "fail" if broken else "warn" if missing else "pass",
        (
            f"{len(broken)} references are not accepted by their own scorer. "
            if broken
            else "Every checked reference is accepted by its own scorer, and a wrong reply is rejected. "
        )
        + (f"{len(missing)} cases have no reference. " if missing else "")
        + (f"{len(uncheckable)} cases cannot be checked this way. " if uncheckable else "")
        + "This finds unusable references, not factual mistakes in them.",
        broken or missing,
    )

    letters = Counter(
        str(c.expected) for c in cases if ((c.criteria or {}).get("scoring") or {}).get("method") == "choice"
    )
    if sum(letters.values()) >= 12:
        # The options offered count, not only the ones that happen to be right somewhere.
        offered = max(len(((c.criteria or {}).get("scoring") or {}).get("letters") or "ABCD") for c in cases)
        highest = max("ABCDEFGHIJ".find(k) + 1 for k in letters)
        n, options = sum(letters.values()), max(2, offered, highest)
        chi = sum((letters.get(k, 0) - n / options) ** 2 / (n / options) for k in "ABCDEFGHIJ"[:options])
        limit = (6.63, 9.21, 11.34, 13.28, 15.09, 16.81, 18.48, 20.09, 21.67)[options - 2]  # 1% critical value
        add(
            "answer_positions",
            "Answer positions",
            "warn" if chi > limit else "pass",
            f"Right answers by position: {', '.join(f'{k} {v}' for k, v in sorted(letters.items()))}. "
            + (
                "A model that favours one position would look better or worse than it is."
                if chi > limit
                else "No position is clearly favoured."
            ),
        )
    groups = Counter(c.category for c in cases)
    if len(groups) > 1:
        largest, smallest = groups.most_common(1)[0], groups.most_common()[-1]
        skewed = largest[1] > 5 * smallest[1]
        add(
            "balance",
            "Category balance",
            "warn" if skewed else "pass",
            f"The largest category is '{largest[0]}' with {largest[1]} cases and the smallest is '{smallest[0]}' with "
            f"{smallest[1]}." + (" The overall rate mostly reflects the largest one." if skewed else ""),
            [[k, v] for k, v in groups.most_common()],
        )

    # Leakage that can be seen from inside the project.
    mine = {normalise(c.input): c.key for c in cases}
    others = (
        select(TestCase.input, Dataset.name, Dataset.governance)
        .join(DatasetVersion, DatasetVersion.id == TestCase.version_id)
        .join(Dataset, Dataset.current_version_id == DatasetVersion.id)
        .where(Dataset.project_id == dataset.project_id, Dataset.id != dataset.id)
    )
    shared: Counter[str] = Counter()
    training: Counter[str] = Counter()
    for text, name, governance in db.execute(others):
        if normalise(text) in mine:
            shared[name] += 1
            if (governance or {}).get("split") in {"train", "dev"}:
                training[name] += 1
    add(
        "split_leakage",
        "Overlap with other datasets",
        "fail" if training else "warn" if shared else "pass",
        "Inputs also appear in: " + ", ".join(f"{k} ({v})" for k, v in shared.items()) + "."
        if shared
        else "No input appears in another dataset of this project.",
        [[k, v] for k, v in shared.items()],
    )
    prompts = list(
        db.scalars(
            select(PromptVersion.template)
            .join(Prompt, Prompt.id == PromptVersion.prompt_id)
            .where(Prompt.project_id == dataset.project_id)
        )
    )
    leaked = [key for text, key in mine.items() if len(text) > 25 and any(text in normalise(p) for p in prompts)]
    add(
        "prompt_leakage",
        "Cases inside prompts",
        "fail" if leaked else "pass",
        f"{len(leaked)} cases appear word for word in a saved prompt, for example as an example answer."
        if leaked
        else "No case appears in a saved prompt.",
        leaked,
    )

    model_uses = (
        db.scalar(
            select(func.count()).select_from(ModelEvaluation).where(ModelEvaluation.dataset_version_id == version.id)
        )
        or 0
    )
    agent_uses = (
        db.scalar(select(func.count()).select_from(Benchmark).where(Benchmark.dataset_version_id == version.id)) or 0
    )
    uses, holdout = model_uses + agent_uses, (dataset.governance or {}).get("split") == "holdout"
    add(
        "exposure",
        "Repeated use",
        "warn" if uses > (1 if holdout else 20) else "info" if uses else "pass",
        f"This version was used in {model_uses} model evaluations and {agent_uses} agent benchmarks. "
        + (
            "A holdout set should be used once, for the final check."
            if holdout
            else "Choosing between prompts or models on the same cases many times favours chance results."
        ),
    )
    add(
        "contamination",
        "Exposure during training",
        "unknown",
        (
            (dataset.governance or {}).get("contamination")
            or "Nothing is recorded about where these cases were published."
        )
        + " Providers do not publish full training data, so this cannot be verified from here.",
    )
    order = ["fail", "warn"]
    return {
        "dataset_id": dataset.id,
        "version_id": version.id,
        "cases": len(cases),
        "status": next((s for s in order if any(c["status"] == s for c in checks)), "pass"),
        "checks": checks,
        "scoring_methods": {
            m: SCORERS[m][1]
            for m in sorted({((c.criteria or {}).get("scoring") or {}).get("method", "exact") for c in cases})
            if m in SCORERS
        },
    }
