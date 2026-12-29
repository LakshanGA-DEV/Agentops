"""A quality gate: may this version ship? Made for automatic checks, such as a pull request.

Each rule ends in pass, fail or insufficient. A success rate passes only when its whole 95% interval is above the limit,
so a lucky run of a few tasks cannot open the gate. "Insufficient" is never turned into a pass.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..lab.metrics import settle, sign_flip_p
from ..models import Benchmark, BenchmarkConfig, Run
from ..stats import paired_difference
from .benchmarks import summarise


class GateRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_success: float | None = Field(None, ge=0, le=1, description="Success rate that must be reached")
    max_latency_p95_ms: float | None = Field(None, gt=0)
    max_cost_per_run_usd: float | None = Field(None, gt=0)
    max_error_rate: float | None = Field(None, ge=0, le=1, description="Share of runs that end in an error")
    baseline_id: str | None = Field(None, description="Benchmark that this one must not be worse than")
    allowed_drop: float = Field(0.0, ge=0, le=1, description="Drop in success against the baseline that is accepted")
    configuration: str = Field("", description="Label of one configuration. Empty checks all of them.")

    @model_validator(mode="after")
    def _has_rule(self) -> GateRules:
        limits = (self.min_success, self.max_latency_p95_ms, self.max_cost_per_run_usd, self.max_error_rate)
        if all(v is None for v in limits) and not self.baseline_id:
            raise ValueError("set at least one rule, for example min_success or baseline_id")
        return self


def _runs(db: Session, benchmark: Benchmark) -> list[tuple[BenchmarkConfig, list[Run]]]:
    configs = db.scalars(
        select(BenchmarkConfig).where(BenchmarkConfig.benchmark_id == benchmark.id).order_by(BenchmarkConfig.position)
    )
    return [
        (c, list(db.scalars(select(Run).where(Run.benchmark_id == benchmark.id, Run.benchmark_config_id == c.id))))
        for c in configs
    ]


def _case_rates(runs: list[Run]) -> dict[str, float]:
    grouped: dict[str, list[bool]] = {}
    for run in runs:
        if run.outcome in {"pass", "fail"}:
            grouped.setdefault(run.case_key, []).append(run.outcome == "pass")
    return {k: sum(v) / len(v) for k, v in grouped.items()}


def _check(rule: str, limit: Any, value: Any, verdict: str, note: str, **extra: Any) -> dict[str, Any]:
    return {"rule": rule, "limit": limit, "value": value, "verdict": verdict, "note": note, **extra}


def _limits(rules: GateRules, metrics: dict[str, Any]) -> list[dict[str, Any]]:
    measured, checks = metrics["measured"], []
    if rules.min_success is not None:
        rate, interval, limit = measured["success_rate"], metrics["derived"]["success_interval"], rules.min_success
        extra = {"low": interval[0] if interval else None, "high": interval[1] if interval else None}
        if rate is None:
            verdict, note = "insufficient", "No run has a pass or fail result"
        elif interval is None:
            verdict, note = "insufficient", "There are too few tasks for an interval"
        elif interval[0] >= limit:
            verdict, note = "pass", "The whole 95% interval reaches the limit"
        elif interval[1] < limit:
            verdict, note = "fail", "The whole 95% interval is below the limit"
        else:
            verdict, note = "insufficient", "The 95% interval contains the limit. More tasks or trials would settle it"
        checks.append(_check("min_success", limit, rate, verdict, note, **extra))
    cost: float | None = metrics["estimated"]["cost_usd"] if metrics["estimated"]["cost_complete"] else None
    simple: list[tuple[str, float | None, float | None, str]] = [
        ("max_latency_p95_ms", rules.max_latency_p95_ms, measured["latency_p95_ms"], "No latency was recorded"),
        ("max_cost_per_run_usd", rules.max_cost_per_run_usd, cost / metrics["ended"] if cost is not None else None,
         "Not every call has a known price"),
        ("max_error_rate", rules.max_error_rate, measured["error_rate"], "No run has ended"),
    ]  # fmt: skip
    for name, most, value, missing in simple:
        if most is None:
            continue
        if value is None:
            checks.append(_check(name, most, None, "insufficient", missing))
        else:
            good = value <= most
            note = "Within the limit" if good else "Above the limit"
            checks.append(_check(name, most, value, "pass" if good else "fail", note))
    return checks


def _against(rules: GateRules, now: dict[str, float], before: dict[str, float], seed: int) -> dict[str, Any]:
    shared = sorted(now.keys() & before.keys())
    result = paired_difference(before, now, seed=seed)
    if result is None:
        return _check("baseline", -rules.allowed_drop, None, "insufficient", "Fewer than two tasks are shared")
    # Is the drop larger than allowed? Shifting by the allowance turns it into an ordinary comparison with zero.
    result["p"] = sign_flip_p([now[k] - before[k] + rules.allowed_drop for k in shared], seed=seed)
    result["distinguishable"] = result["high"] < -rules.allowed_drop
    settle([result])
    extra = {k: result[k] for k in ("low", "high", "tasks", "better", "worse", "equal", "p_adjusted")}
    if result["distinguishable"]:
        verdict, note = "fail", "Worse than the baseline by more than is allowed, and unlikely to be chance"
    elif result["difference"] >= -rules.allowed_drop:
        verdict, note = "pass", "Not lower than the baseline allows"
    else:
        verdict, note = "insufficient", "Lower than the baseline, but this could be chance"
    return _check("baseline", -rules.allowed_drop, result["difference"], verdict, note, **extra)


def check_gate(db: Session, benchmark: Benchmark, rules: GateRules, baseline: Benchmark | None) -> dict[str, Any]:
    chosen = [(c, r) for c, r in _runs(db, benchmark) if not rules.configuration or c.label == rules.configuration]
    blockers = []
    if not chosen:
        blockers.append(f"There is no configuration '{rules.configuration}'")
    if benchmark.status != "completed":
        blockers.append(f"The benchmark is {benchmark.status}, so its results are not final")
    old: dict[str, dict[str, float]] = {}
    old_first: dict[str, float] = {}
    if baseline is not None:
        if (baseline.snapshot.get("dataset") or {}).get("content_hash") != (
            benchmark.snapshot.get("dataset") or {}
        ).get("content_hash"):
            blockers.append("The baseline used a different version of the dataset")
        if baseline.status != "completed":
            blockers.append(f"The baseline is {baseline.status}")
        rates = [(c.label, _case_rates(r)) for c, r in _runs(db, baseline)]
        old, old_first = dict(rates), rates[0][1] if rates else {}
    configurations: list[dict[str, Any]] = []
    for config, runs in chosen:
        checks = _limits(rules, summarise(runs, benchmark.seed))
        if baseline is not None:
            before = old.get(config.label, old_first)
            checks.append(_against(rules, _case_rates(runs), before, benchmark.seed))
        configurations.append(
            {"label": config.label, "verdict": _overall([c["verdict"] for c in checks]), "checks": checks}
        )
    verdict = _overall([c["verdict"] for c in configurations])
    if blockers and verdict != "fail":
        verdict = "insufficient"
    return {
        "benchmark_id": benchmark.id,
        "benchmark": benchmark.name,
        "status": benchmark.status,
        "verdict": verdict,
        "blockers": blockers,
        "configurations": configurations,
        "synthetic": bool(chosen) and all(r.synthetic for _, runs in chosen for r in runs),
        "rules": rules.model_dump(exclude_none=True),
    }


def _overall(verdicts: list[str]) -> str:
    if "fail" in verdicts:
        return "fail"
    return "insufficient" if "insufficient" in verdicts or not verdicts else "pass"
