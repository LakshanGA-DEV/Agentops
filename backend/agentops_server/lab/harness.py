"""Plans, authorises and runs a model evaluation. Work stops at a limit; it never continues past one."""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import __version__, jobs
from ..adapters import ModelRequest, ProviderAdapter, ProviderError
from ..adapters import ModelResponse as AdapterResponse
from ..datasets import require_usable
from ..db import session_scope, utcnow
from ..engine.agent_config import digest
from ..engine.runtime import resolve_adapter
from ..errors import AppError, bad_request, conflict
from ..models import (
    Dataset,
    DatasetVersion,
    ModelEvaluation,
    ModelProfile,
    ModelResponse,
    PriceVersion,
    Project,
    TestCase,
    new_id,
)
from ..pricing import current_prices, estimate_cost, find_price
from ..redaction import redact_text, sanitize_payload
from . import content
from .analysis import summarise
from .metrics import METRICS_VERSION
from .scoring import REFUSAL_POLICY_VERSION, SCORING_VERSION, score, split_confidence

log = logging.getLogger("agentops.lab")
LARGE_RUN = 500  # requests to a real provider that always need explicit authorisation
LIKELY_OUTPUT = 200  # tokens assumed for the "likely" estimate; the upper bound uses the full output limit
GIVE_UP_AFTER = 5  # consecutive failed requests at the start of an evaluation


def case_dict(case: TestCase) -> dict[str, Any]:
    return {
        "id": case.id,
        "key": case.key,
        "input": case.input,
        "expected": case.expected,
        "variables": case.variables,
        "criteria": case.criteria,
        "category": case.category,
    }


def load_cases(db: Session, version_id: str) -> list[dict[str, Any]]:
    query = select(TestCase).where(TestCase.version_id == version_id).order_by(TestCase.position)
    return [case_dict(c) for c in db.scalars(query)]


def supports_images(profile: ModelProfile, adapter: ProviderAdapter | None) -> str:
    """An empty string when images can be sent, otherwise the reason they cannot."""
    if adapter is not None and not adapter.supports_images:
        return f"The {profile.provider} adapter does not send images"
    if "image" not in profile.modalities:
        return "Image input is not listed among this model's modalities"
    return ""


class Plan:
    """Everything decided before the first request: cases, protocol, limits, estimate and authorisation."""

    def __init__(
        self,
        db: Session,
        project: Project,
        profile: ModelProfile,
        version: DatasetVersion,
        options: dict[str, Any],
        limits: dict[str, Any],
    ) -> None:
        self.db, self.project, self.profile, self.version = db, project, profile, version
        dataset = db.get(Dataset, version.dataset_id)
        assert dataset is not None
        self.dataset, self.options, self.limits = dataset, options, limits
        cases = load_cases(db, version.id)
        if not cases:
            raise bad_request("This dataset version has no cases")
        sample = options.get("sample") or 0
        if sample and sample < len(cases):
            rng = random.Random(options["sample_seed"])
            chosen = set(rng.sample(sorted(c["key"] for c in cases), sample))
            cases = [c for c in cases if c["key"] in chosen]
        self.adapter_class = self._adapter_class()
        if any((c["variables"] or {}).get("image") for c in cases):
            reason = supports_images(profile, self.adapter_class)
            if reason:
                raise AppError(422, "not_supported", f"Not supported: {reason}. No result was recorded.")
        if options["confidence"] == "logprobs" and not self.adapter_class.supports_logprobs:
            raise AppError(
                422,
                "not_supported",
                f"Token probabilities are not available from {profile.provider}. Use "
                "stated confidence, or no confidence.",
            )
        self.sizes: dict[str, int] = {}
        excluded = []
        for case in cases:
            system, messages = content.build(case, system=options["system"], ask_confidence=self.asks)
            size = content.input_estimate(system, messages)
            if profile.context_window and size + options["max_tokens"] > profile.context_window:
                excluded.append(case["key"])
            else:
                self.sizes[case["key"]] = size
        self.excluded = excluded
        self.cases = [c for c in cases if c["key"] in self.sizes]
        if not self.cases:
            raise bad_request("Every case is longer than this model's context window")

    def _adapter_class(self) -> Any:
        from ..adapters import ADAPTERS

        return ADAPTERS[self.profile.provider]

    @property
    def asks(self) -> bool:
        return self.options["confidence"] == "verbalized"

    @property
    def synthetic(self) -> bool:
        return bool(self.adapter_class.synthetic)

    def protocol(self) -> dict[str, Any]:
        """Everything that must match for two results to be comparable."""
        o = self.options
        return {
            "dataset": self.dataset.name,
            "dataset_version_id": self.version.id,
            "dataset_version": self.version.number,
            "dataset_hash": self.version.content_hash,
            "cases": len(self.cases),
            "sample_seed": o["sample_seed"] if o.get("sample") else None,
            "excluded": self.excluded,
            "system": o["system"],
            "temperature": o["temperature"],
            "max_tokens": o["max_tokens"],
            "confidence": o["confidence"],
            "task": (self.dataset.governance or {}).get("task", ""),
            "content_version": content.CONTENT_VERSION,
            "scoring_version": SCORING_VERSION,
            "metrics_version": METRICS_VERSION,
            "refusal_policy_version": REFUSAL_POLICY_VERSION,
        }

    def estimate(self, prices: PriceVersion | None) -> dict[str, Any]:
        o, trials = self.options, self.options["trials"]
        price = find_price(prices, self.profile.provider, self.profile.model)
        requests = len(self.cases) * trials
        input_tokens = sum(self.sizes[c["key"]] for c in self.cases) * trials
        upper = requests * o["max_tokens"]
        likely = requests * min(o["max_tokens"], LIKELY_OUTPUT)
        high = estimate_cost(price, input_tokens, upper)
        reasons = []
        if not self.synthetic:
            if price is None:
                reasons.append("No price is stored for this model, so its cost cannot be estimated")
            elif high is not None and high > self.limits["authorize_above_usd"]:
                reasons.append(f"The cost could reach ${high:,.2f}, above ${self.limits['authorize_above_usd']:,.2f}")
            if requests >= LARGE_RUN:
                reasons.append(f"It sends {requests:,} requests")
        warnings = []
        if high is not None and high > o["max_cost_usd"]:
            warnings.append(
                f"The upper estimate is above the ${o['max_cost_usd']:,.2f} limit, so the evaluation may stop early"
            )
        if input_tokens + upper > o["max_total_tokens"]:
            warnings.append(
                f"The upper estimate is above the limit of {o['max_total_tokens']:,} tokens, so the "
                "evaluation may stop early"
            )
        if self.excluded:
            warnings.append(f"{len(self.excluded)} cases are longer than the model's context window and are left out")
        out: dict[str, Any] = {
            "cases": len(self.cases),
            "requests": requests,
            "requests_with_retries": requests * (1 + self.limits["eval_max_retries"]),
            "input_tokens": input_tokens,
            "output_tokens_likely": likely,
            "output_tokens_max": upper,
            "cost_usd_likely": estimate_cost(price, input_tokens, likely),
            "cost_usd_max": high,
            "price": price,
            "price_version": prices.number if prices else None,
            "authorization_required": bool(reasons),
            "reasons": reasons,
            "warnings": warnings,
            "method": "Input tokens are estimated from text length. The upper figure assumes that every reply uses the "
            "whole output limit. Retries are not included in the cost.",
        }
        out["authorization_token"] = digest(
            {
                "profile": self.profile.id,
                "protocol": self.protocol(),
                "trials": trials,
                "cost": high,
                "requests": requests,
                "limits": [o["max_cost_usd"], o["max_total_tokens"]],
            }
        )[:32]
        return out


def create(
    db: Session,
    project: Project,
    plans: list[Plan],
    *,
    name: str,
    authorizations: set[str],
    created_by: str,
    experiment_id: str | None,
) -> list[ModelEvaluation]:
    for plan in plans:
        require_usable(project.settings or {}, plan.version)
    prices = current_prices(db, project.id)
    estimates = [p.estimate(prices) for p in plans]
    missing = [e for e in estimates if e["authorization_required"] and e["authorization_token"] not in authorizations]
    if missing:
        raise AppError(
            409,
            "authorization_required",
            "Review the estimate and authorise this evaluation before it starts",
            {"estimates": estimates},
        )
    total = sum(e["requests"] for e in estimates)
    cap = plans[0].limits["max_eval_requests"]
    if total > cap:
        raise bad_request(f"This needs {total:,} requests. The project limit is {cap:,}.")
    group, out = new_id(), []
    for plan, estimate in zip(plans, estimates, strict=True):
        o, profile = plan.options, plan.profile
        protocol = plan.protocol()
        governance = plan.dataset.governance or {}
        evaluation = ModelEvaluation(
            project_id=project.id,
            profile_id=profile.id,
            dataset_version_id=plan.version.id,
            experiment_id=experiment_id,
            group_id=group,
            name=name or f"{plan.dataset.name} · {profile.name}",
            capability=governance.get("capability", "custom"),
            trials=o["trials"],
            seed=o["seed"],
            protocol=protocol,
            protocol_hash=digest(protocol),
            acceptance=governance.get("acceptance") or {},
            model_snapshot={
                "provider": profile.provider,
                "model": profile.model,
                "version_label": profile.version_label,
                "deployment": profile.deployment,
                "parameters": profile.parameters,
                "runtime": profile.runtime,
                "software_version": __version__,
            },
            limits={
                "max_cost_usd": o["max_cost_usd"],
                "max_total_tokens": o["max_total_tokens"],
                "concurrency": o["concurrency"],
                "timeout_s": o["timeout_s"],
                "max_retries": plan.limits["eval_max_retries"],
                "stream": o["stream"] and plan.adapter_class.supports_streaming,
            },
            estimate={**estimate, "authorized_by": created_by if estimate["authorization_required"] else ""},
            price_version_id=prices.id if prices else None,
            synthetic=plan.synthetic,
            total=estimate["requests"],
            created_by=created_by,
        )
        db.add(evaluation)
        out.append(evaluation)
    db.flush()
    return out


# ---------------------------------------------------------------- running


def _claim(project_id: str) -> str | None:
    """Mark the next queued evaluation as running, unless the project is at its limit. Returns its id."""
    while True:
        with session_scope() as db:
            project = db.get(Project, project_id)
            if project is None:
                return None
            limit = int((project.settings or {}).get("execution", {}).get("max_concurrent_evaluations", 2))
            running = db.scalar(
                select(func.count())
                .select_from(ModelEvaluation)
                .where(ModelEvaluation.project_id == project_id, ModelEvaluation.status == "running")
            )
            following = db.scalar(
                select(ModelEvaluation)
                .where(ModelEvaluation.project_id == project_id, ModelEvaluation.status == "queued")
                .order_by(ModelEvaluation.created_at, ModelEvaluation.id)
                .limit(1)
            )
            if following is None or (running or 0) >= limit:
                return None
            claimed = db.execute(
                update(ModelEvaluation)
                .where(ModelEvaluation.id == following.id, ModelEvaluation.status == "queued")
                .values(status="running", started_at=following.started_at or utcnow(), error="")
            )
            if claimed.rowcount == 1:  # type: ignore[attr-defined]
                return following.id


def pump(project_id: str) -> None:
    """Start queued evaluations in the background while the project is below its limit."""
    while evaluation_id := _claim(project_id):
        jobs.submit(run_evaluation, evaluation_id)


def drain(project_id: str) -> None:
    """Run every queued evaluation in this thread. For commands that end when their work is done."""
    while evaluation_id := _claim(project_id):
        run_evaluation(evaluation_id, chain=False)


def run_evaluation(evaluation_id: str, chain: bool = True) -> None:
    project_id = ""
    try:
        with session_scope() as db:
            evaluation = db.get(ModelEvaluation, evaluation_id)
            if evaluation is None:
                return
            project_id = evaluation.project_id
        _Runner(evaluation_id).run()
    except Exception as exc:
        log.exception("model evaluation failed", extra={"evaluation_id": evaluation_id})
        _finish(evaluation_id, "failed", f"{type(exc).__name__}: {exc}"[:500])
    finally:
        if project_id and chain:
            pump(project_id)


def _finish(evaluation_id: str, status: str, error: str = "", wall: float = 0.0) -> None:
    with session_scope() as db:
        evaluation = db.get(ModelEvaluation, evaluation_id)
        if evaluation is None:
            return
        if evaluation.status == "running":
            evaluation.status, evaluation.error = status, redact_text(error)
        evaluation.finished_at = utcnow()
        refresh_summary(db, evaluation, wall)
        if evaluation.status == "completed":
            project = db.get(Project, evaluation.project_id)
            assert project is not None
            failed = (evaluation.summary.get("counts") or {}).get("failed", 0)
            if failed or evaluation.summary.get("acceptance", {}).get("verdict") == "fail":
                jobs.notify(
                    db,
                    project,
                    "evaluation_failed",
                    f"{evaluation.name}: finished with problems to review",
                    f"/lab/evaluations/{evaluation.id}",
                )


def refresh_summary(db: Session, evaluation: ModelEvaluation, wall: float = 0.0) -> None:
    rows = list(db.scalars(select(ModelResponse).where(ModelResponse.evaluation_id == evaluation.id)))
    cases = {c["key"]: c for c in load_cases(db, evaluation.dataset_version_id)}
    previous = (evaluation.summary or {}).get("wall_seconds", 0.0)
    prices = db.get(PriceVersion, evaluation.price_version_id) if evaluation.price_version_id else None
    evaluation.summary = summarise(evaluation, rows, cases, wall_seconds=previous + wall, prices=prices)


class _Runner:
    def __init__(self, evaluation_id: str) -> None:
        self.id = evaluation_id
        self.stop = threading.Event()
        with session_scope() as db:
            e = db.get(ModelEvaluation, evaluation_id)
            assert e is not None
            profile = db.get(ModelProfile, e.profile_id)
            project = db.get(Project, e.project_id)
            assert profile is not None and project is not None
            self.settings = dict(project.settings or {})
            self.protocol, self.limits, self.trials, self.seed = e.protocol, e.limits, e.trials, e.seed
            self.provider, self.model = e.model_snapshot["provider"], e.model_snapshot["model"]
            self.synthetic = e.synthetic
            self.adapter_error: ProviderError | None = None
            try:
                self.adapter = resolve_adapter(db, e.project_id, self.provider, profile.credential_id)
            except ProviderError as exc:
                self.adapter_error = exc
            prices = db.get(PriceVersion, e.price_version_id) if e.price_version_id else None
            self.price = find_price(prices, self.provider, self.model)
            allowed = self._allowed(load_cases(db, e.dataset_version_id))
            done = {
                (k, t)
                for k, t in db.execute(
                    select(ModelResponse.case_key, ModelResponse.trial).where(ModelResponse.evaluation_id == e.id)
                )
            }
            self.used_tokens, self.used_cost = e.input_tokens + e.output_tokens, e.cost_usd or 0.0
        self.work = [(c, t) for t in range(self.trials) for c in allowed if (c["key"], t) not in done]
        self.fresh = not done

    def _allowed(self, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
        p = self.protocol
        if p["sample_seed"] is not None:
            size = p["cases"] + len(p["excluded"])
            chosen = set(random.Random(p["sample_seed"]).sample(sorted(c["key"] for c in cases), size))
            cases = [c for c in cases if c["key"] in chosen]
        return [c for c in cases if c["key"] not in set(p["excluded"])]

    def cancelled(self) -> bool:
        with session_scope() as db:
            return db.scalar(select(ModelEvaluation.status).where(ModelEvaluation.id == self.id)) != "running"

    def reserve(self, case: dict[str, Any]) -> tuple[int, float]:
        """The most this request can use, so that requests in flight cannot take the total past a limit."""
        system, messages = content.build(case, system=self.protocol["system"], ask_confidence=self.asks)
        size, limit = content.input_estimate(system, messages), self.protocol["max_tokens"]
        return size + limit, estimate_cost(self.price, size, limit) or 0.0

    @property
    def asks(self) -> bool:
        return self.protocol["confidence"] == "verbalized"

    def run(self) -> None:
        if self.adapter_error:
            _finish(self.id, "failed", self.adapter_error.message)
            return
        began, outcome, reason = time.monotonic(), "completed", ""
        # The simulator only uses the processor, so more threads would wait for each other.
        workers = 1 if self.synthetic or jobs.inline else int(self.limits["concurrency"])
        flying: dict[Future[dict[str, Any]], tuple[int, float]] = {}
        failures = checked = 0
        queue = iter(self.work)
        following = next(queue, None)
        with ThreadPoolExecutor(workers) as pool:
            while following is not None or flying:
                while following is not None and len(flying) < workers and outcome == "completed":
                    tokens, cost = self.reserve(following[0])
                    held_tokens = sum(r[0] for r in flying.values())
                    held_cost = sum(r[1] for r in flying.values())
                    if self.used_tokens + held_tokens + tokens > self.limits["max_total_tokens"]:
                        if not flying:
                            outcome, reason = (
                                "stopped",
                                f"Stopped at the limit of {self.limits['max_total_tokens']:,} tokens",
                            )
                        break
                    if self.used_cost + held_cost + cost > self.limits["max_cost_usd"]:
                        if not flying:
                            outcome, reason = (
                                "stopped",
                                f"Stopped at the cost limit of ${self.limits['max_cost_usd']:,.2f}",
                            )
                        break
                    flying[pool.submit(self.one, *following)] = (tokens, cost)
                    following = next(queue, None)
                if not flying:
                    break
                ready, _ = wait(flying, return_when=FIRST_COMPLETED)
                for future in ready:
                    flying.pop(future)
                    result = future.result()
                    failures = failures + 1 if result["status"] != "ok" else 0
                    checked += 1
                    if result["fatal"]:
                        outcome, reason = "failed", f"Stopped: {result['row']['error']}"
                    elif self.fresh and failures == checked == GIVE_UP_AFTER:
                        outcome, reason = (
                            "failed",
                            f"The first {GIVE_UP_AFTER} requests all failed: {result['row']['error']}",
                        )
                    self.store(result)
                if outcome == "completed" and checked % (25 if self.synthetic else 1) == 0 and self.cancelled():
                    outcome = "cancelled"
                if outcome != "completed":
                    self.stop.set()
                    following = None
        _finish(self.id, outcome, reason, time.monotonic() - began)

    def store(self, result: dict[str, Any]) -> None:
        row = result["row"]
        self.used_tokens += (row["input_tokens"] or 0) + (row["output_tokens"] or 0)
        self.used_cost += row["cost_usd"] or 0.0
        with session_scope() as db:
            db.add(ModelResponse(evaluation_id=self.id, **row))
            db.execute(
                update(ModelEvaluation)
                .where(ModelEvaluation.id == self.id)
                .values(
                    done=ModelEvaluation.done + 1,
                    input_tokens=ModelEvaluation.input_tokens + (row["input_tokens"] or 0),
                    output_tokens=ModelEvaluation.output_tokens + (row["output_tokens"] or 0),
                    cost_usd=self.used_cost if self.price else None,
                )
            )

    def one(self, case: dict[str, Any], trial: int) -> dict[str, Any]:
        system, messages = content.build(case, system=self.protocol["system"], ask_confidence=self.asks)
        request = ModelRequest(
            model=self.model,
            messages=messages,
            system=system,
            max_tokens=self.protocol["max_tokens"],
            temperature=self.protocol["temperature"],
            seed=(self.seed + trial) % 2**31,
            timeout=float(self.limits["timeout_s"]),
            logprobs=self.protocol["confidence"] == "logprobs",
            stream=bool(self.limits.get("stream")),
            context=self.simulation(case, trial) if self.synthetic else {},
        )
        attempts, error, response, elapsed = 0, None, None, 0.0
        while response is None:
            attempts += 1
            began = time.perf_counter()
            try:
                response = self.adapter.complete(request)
                error = None
            except ProviderError as exc:
                error = exc
            elapsed = (time.perf_counter() - began) * 1000
            if error is not None:
                if not error.retryable or attempts > int(self.limits["max_retries"]) or self.stop.is_set():
                    break
                if not self.synthetic:
                    self.stop.wait(min(20.0, 2.0 ** (attempts - 1)) * random.uniform(0.7, 1.3))  # noqa: S311
        row: dict[str, Any] = {"case_id": case["id"], "case_key": case["key"], "trial": trial, "attempts": attempts}
        if response is None:
            assert error is not None
            timed_out = error.kind == "timeout"
            row |= {
                "status": "timeout" if timed_out else "error",
                "verdict": "failed",
                "score": 0.0,
                "error": redact_text(f"{error.kind}: {error.message}")[:1000],
                "input_tokens": None,
                "output_tokens": None,
                "cost_usd": None,
            }
            return {"status": row["status"], "fatal": error.kind == "auth", "row": row}
        row |= self.scored(case, response, elapsed)
        return {"status": "ok", "fatal": False, "row": row}

    def simulation(self, case: dict[str, Any], trial: int) -> dict[str, Any]:
        pair = content.reference_replies(case) or ("No reference is available.", "No reference is available.")
        variables = case["variables"] or {}
        harder = {"baseline": 0.7, "paraphrase": 1.0, "noise": 1.4, "distraction": 1.6, "contradiction": 1.9}
        difficulty = harder.get(variables.get("condition", ""), 1.0) * (
            1.3 if variables.get("language") == "hi" else 1.0
        )
        difficulty *= {"easy": 0.4, "hard": 2.0, "very hard": 3.0}.get(case["category"], 1.0)
        return {
            "phase": "eval",
            "seed": self.seed,
            "case_key": case["key"],
            "trial": trial,
            "eval": {
                "right": pair[0],
                "wrong": pair[1],
                "difficulty": difficulty,
                "ask_confidence": self.asks,
                "base_key": case["key"],
            },
        }

    def scored(self, case: dict[str, Any], response: AdapterResponse, elapsed: float) -> dict[str, Any]:
        text, confidence = split_confidence(response.text) if self.asks else (response.text, None)
        spec = dict((case["criteria"] or {}).get("scoring") or {})
        result = score(text, case["expected"], spec)
        detail = dict(result.detail)
        if response.finish_reason in {"length", "max_tokens", "MAX_TOKENS"}:
            detail["truncated"] = True
        if response.ignored_parameters:
            detail["ignored_parameters"] = response.ignored_parameters
        if self.protocol["confidence"] == "logprobs":
            confidence = _option_probability(response.token_logprobs, result.parsed, spec)
        latency = response.simulated_latency_ms if self.synthetic else elapsed
        return {
            "status": "ok",
            "verdict": result.verdict,
            "score": result.score,
            "output": sanitize_payload(response.text, self.settings),
            "parsed": sanitize_payload(result.parsed, self.settings),
            "detail": sanitize_payload(detail, self.settings),
            "confidence": confidence,
            "latency_ms": latency,
            "ttft_ms": response.ttft_ms,
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens,
            "cached_tokens": response.cached_tokens,
            "cost_usd": estimate_cost(
                self.price, response.input_tokens, response.output_tokens, response.cached_tokens
            ),
            "response_model": response.model or "",
        }


def _option_probability(tokens: list[tuple[str, float]] | None, letter: Any, spec: dict[str, Any]) -> float | None:
    """The probability the model gave to the token holding its chosen option. Only defined for option questions."""
    if not tokens or spec.get("method") != "choice" or not isinstance(letter, str):
        return None
    for token, logprob in tokens:
        if token.strip(" .()*:\n").upper() == letter:
            return min(1.0, math.exp(logprob))
    return None


def cancel(db: Session, evaluation: ModelEvaluation) -> None:
    if evaluation.status not in {"queued", "running", "interrupted", "stopped"}:
        raise conflict("This evaluation has already ended")
    waiting = evaluation.status != "running"
    evaluation.status, evaluation.finished_at = "cancelled", utcnow()
    if waiting:
        refresh_summary(db, evaluation)


def resume(db: Session, evaluation: ModelEvaluation, limits: dict[str, Any]) -> None:
    """Continue with the answers that are still missing. Finished answers are kept."""
    if evaluation.status not in {"interrupted", "stopped", "failed", "cancelled"}:
        raise conflict("Only an evaluation that stopped early can be resumed")
    if evaluation.done >= evaluation.total:
        raise conflict("Every request has already been made")
    evaluation.limits = {**evaluation.limits, **{k: v for k, v in limits.items() if v is not None}}
    evaluation.status, evaluation.finished_at, evaluation.error = "queued", None, ""
