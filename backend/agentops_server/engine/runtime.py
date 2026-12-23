"""The agent runtime: a tool-calling loop with limits, retries, permissions, approvals and full tracing."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..adapters import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall, get_adapter
from ..adapters.base import http_json
from ..adapters.synthetic import draw_fault, rng_for
from ..db import utcnow
from ..models import (
    Agent,
    AgentVersion,
    Approval,
    PriceVersion,
    Project,
    Prompt,
    PromptVersion,
    ProviderCredential,
    Run,
    Span,
)
from ..pricing import current_prices, estimate_cost, find_price
from ..redaction import redact_text, sanitize_payload
from ..security import decrypt_secret, encrypt_secret
from .agent_config import AgentConfig, digest
from .sandbox import TOOLS, ToolError, ToolSpec, World, call_tool
from .tracing import Clock, TraceRecorder

log = logging.getLogger("agentops.runtime")
APPROVAL_LIFETIME = timedelta(hours=24)


@dataclass
class RunOptions:
    approval_mode: str = "interactive"  # interactive | simulate | reject
    world: dict[str, Any] | None = None  # sandbox overrides for a scenario
    context: dict[str, Any] | None = None  # extra hints for the synthetic provider
    started_at: datetime | None = None  # virtual start time, only honoured for synthetic runs


class StopRunError(Exception):
    def __init__(self, error_type: str, message: str) -> None:
        super().__init__(message)
        self.error_type, self.message = error_type, message


class PausedError(Exception):
    pass


def resolve_adapter(db: Session, project_id: str, provider: str, credential_id: str | None) -> ProviderAdapter:
    if provider == "synthetic":
        return get_adapter("synthetic")
    query = select(ProviderCredential).where(ProviderCredential.project_id == project_id)
    if credential_id:
        credential = db.scalar(query.where(ProviderCredential.id == credential_id))
        if credential and credential.provider != provider:
            raise ProviderError("auth", f"The selected credential belongs to {credential.provider}, not {provider}")
    else:
        credential = db.scalar(
            query.where(ProviderCredential.provider == provider).order_by(ProviderCredential.created_at.desc()).limit(1)
        )
    if credential is None:
        raise ProviderError("auth", f"No credential is configured for {provider}. Add one under Integrations.")
    secret = decrypt_secret(credential.secret_encrypted) if credential.secret_encrypted else None
    return get_adapter(provider, credential.base_url, secret)


class Runtime:
    def __init__(self, db: Session, run: Run, options: RunOptions) -> None:
        self.db, self.run, self.options = db, run, options
        project = db.get(Project, run.project_id)
        agent = db.get(Agent, run.agent_id)
        assert project is not None and agent is not None
        self.project, self.agent = project, agent
        # Benchmarks and tests may run a variation of the saved configuration; it is stored on the run.
        raw = run.meta.get("config")
        if raw is None:
            version = db.get(AgentVersion, run.agent_version_id) if run.agent_version_id else None
            raw = version.config if version else {}
        self.config = AgentConfig.model_validate(raw)
        self.synthetic = self.config.provider == "synthetic" and agent.kind == "model"
        self.prices: PriceVersion | None = (
            db.get(PriceVersion, run.price_version_id) if run.price_version_id else current_prices(db, project.id)
        )
        self.specs, self.grants = self._tools()
        self.world = World()
        if options.world:
            self.world.apply(options.world)
        self.messages: list[dict[str, Any]] = []
        self.cost, self.priced_calls = 0.0, 0
        self.usage_known = True

    # ------------------------------------------------------------ setup

    def _tools(self) -> tuple[dict[str, ToolSpec], dict[str, str]]:
        specs: dict[str, ToolSpec] = {}
        grants: dict[str, str] = {}
        for grant in self.config.tools:
            specs[grant.name], grants[grant.name] = TOOLS[grant.name], grant.permission
        for tool in self.config.custom_tools:
            specs[tool.name] = ToolSpec(tool.name, tool.description, tool.parameters, tool.category, tool.risk)
            grants[tool.name] = tool.permission
        return specs, grants

    def _system_prompt(self) -> str:
        if not self.config.prompt_version_id:
            return self.config.system_prompt
        version = project_prompt(self.db, self.run.project_id, self.config.prompt_version_id)
        if version is None:
            raise StopRunError("invalid_configuration", "The linked prompt version no longer exists")
        self.run.prompt_version_id = version.id
        return render_prompt(version.template, {**version.variables, **self.run.meta.get("variables", {})})

    def _synthetic_context(self) -> dict[str, Any]:
        profile = self.config.synthetic_profile
        return {
            "seed": self.run.seed or 0,
            "case_key": self.run.case_key or digest(self.run.input)[:16],
            "trial": self.run.trial,
            "category": self.run.category,
            "timeout_s": self.config.limits.timeout_s,
            "profile": profile.model_dump(exclude_none=True) if profile else {},
            **(self.options.context or {}),
        }

    # ------------------------------------------------------------ entry points

    def execute(self) -> None:
        run = self.run
        start = self.options.started_at if self.synthetic and self.options.started_at else utcnow()
        self.clock = Clock(virtual=self.synthetic, start=start)
        run.status, run.started_at, run.synthetic = "running", start, self.synthetic
        run.provider = self.config.provider if self.agent.kind == "model" else self.agent.kind
        run.model = self.config.model if self.agent.kind == "model" else ""
        run.price_version_id = self.prices.id if self.prices else None
        self.recorder = TraceRecorder(self.db, run, self.clock, self.project.settings)
        self.recorder.open_trace(self.agent.name)
        self.root = self.recorder.start(
            "agent",
            self.agent.name,
            input=run.input,
            attributes={
                "framework": self.agent.framework,
                "architecture": self.config.architecture,
                "clock": "simulated" if self.synthetic else "wall",
            },
        )
        self.step = 0
        self._guard(self._start)

    def resume(self) -> None:
        """Continue a run that was paused for an approval that has now been decided."""
        run = self.run
        state = json.loads(decrypt_secret((run.state or {})["sealed"]))
        self.clock = Clock(virtual=self.synthetic, elapsed_ms=state["elapsed_ms"])
        self.recorder = TraceRecorder(self.db, run, self.clock, self.project.settings, state["sequence"])
        self.recorder.trace_id = state["trace_id"]
        root = self.db.scalar(select(Span).where(Span.run_id == run.id, Span.span_id == state["root_span_id"]))
        assert root is not None
        self.root = root
        self.messages, self.step = state["messages"], state["step"]
        self.world.data = state["world"]
        self.world.failures_left = state["failures_left"]
        self.cost, self.priced_calls, self.usage_known = state["cost"], state["priced_calls"], state["usage_known"]
        run.status, run.state = "running", None
        pending = [ToolCall(**c) for c in state["pending"]]
        self._guard(lambda: self._continue(pending, state["approval_id"]))

    def _guard(self, body: Any) -> None:
        """Run the body and make sure the run always ends in a definite, explained state."""
        run = self.run
        error: tuple[str, str] | None = None
        try:
            body()
            run.status = "completed"
        except PausedError:
            run.status = "awaiting_approval"
            return
        except StopRunError as exc:
            error = (exc.error_type, exc.message)
        except ProviderError as exc:
            error = (exc.kind if exc.kind == "timeout" else f"provider_{exc.kind}", exc.message)
        except Exception as exc:  # a bug here must still leave an inspectable run
            log.exception("run failed unexpectedly", extra={"run_id": run.id})
            error = ("internal_error", f"Unexpected {type(exc).__name__} in the runtime")
        if error:
            run.status, run.error_type, run.error_message = "failed", error[0], redact_text(error[1])[:2000]
        self.recorder.end(self.root, output=run.output, error=error)
        run.ended_at = self.clock.now()
        run.duration_ms = round(self.clock.elapsed_ms, 2)
        run.cost_usd = self.cost if self.priced_calls else None
        run.usage_complete = self.usage_known and run.model_calls > 0
        run.meta = {**run.meta, "cost_complete": self.priced_calls == run.model_calls and run.model_calls > 0}

    # ------------------------------------------------------------ the loop

    def _start(self) -> None:
        if self.config.input_schema:
            problem = schema_problem(self.run.input, self.config.input_schema)
            if problem:
                raise StopRunError("invalid_input", f"The input does not match the input schema: {problem}")
        if self.agent.kind == "http":
            self._call_http_agent()
            return
        if self.agent.kind == "sdk":
            raise StopRunError("not_executable", "SDK agents run in your own process and report here")
        self.system = self._system_prompt()
        self.adapter = resolve_adapter(self.db, self.project.id, self.config.provider, self.config.credential_id)
        if self.synthetic:
            context = self._synthetic_context()
            fault = draw_fault(self.config.model, context)
            self.run.meta = {**self.run.meta, "injected_fault": fault or "none"}
            if fault == "tool_outage":
                self.world.failures_left = 1 + rng_for(
                    "outage", context["seed"], context["case_key"], context["trial"]
                ).randrange(5)
        task = self.run.input if isinstance(self.run.input, str) else json.dumps(self.run.input)
        self.messages = [{"role": "user", "content": task}]
        if self.config.architecture == "plan_then_act":
            plan = self._model_call("plan", tools=False)
            self.messages += [
                {"role": "assistant", "content": plan.text, "native": plan.native},
                {"role": "user", "content": "Carry out the plan. Use the tools where they are needed."},
            ]
        self._loop()

    def _continue(self, pending: list[ToolCall], approval_id: str) -> None:
        self.system = self._system_prompt()
        self.adapter = resolve_adapter(self.db, self.project.id, self.config.provider, self.config.credential_id)
        approval = self.db.get(Approval, approval_id)
        assert approval is not None
        self._run_tools(pending, approval)
        self._loop()

    def _loop(self) -> None:
        while True:
            if self.step >= self.config.limits.max_steps:
                raise StopRunError("max_steps", f"Stopped after {self.step} steps without a final answer")
            self.step += 1
            response = self._model_call("act")
            if not response.tool_calls:
                self._finish(response.text)
                return
            self.messages.append(
                {
                    "role": "assistant",
                    "content": response.text,
                    "native": response.native,
                    "tool_calls": [vars(c) for c in response.tool_calls],
                }
            )
            self._run_tools(response.tool_calls)

    def _finish(self, text: str) -> None:
        if self.config.architecture == "self_check":
            self.messages += [
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": "Check the answer above against the tool results. "
                    "Reply with the corrected final answer only.",
                },
            ]
            text = self._model_call("check", tools=False).text or text
        self.run.output = sanitize_payload(text, self.project.settings)
        if not text.strip():
            raise StopRunError("empty_output", "The model finished without giving an answer")
        if self.config.output_schema:
            problem = schema_problem(text, self.config.output_schema, parse=True)
            if problem:
                self.recorder.event(self.root, "output_schema_violation", "error", problem=problem)
                raise StopRunError("invalid_output", f"The output does not match the output schema: {problem}")

    def _check_time(self) -> float:
        remaining = self.config.limits.timeout_s - self.clock.elapsed_ms / 1000
        if remaining <= 0:
            raise StopRunError("timeout", f"The run exceeded its {self.config.limits.timeout_s:g} second limit")
        return remaining

    def _model_call(self, phase: str, *, tools: bool = True) -> ModelResponse:
        limits = self.config.limits
        declared = (
            [
                {"name": s.name, "description": s.description, "parameters": s.parameters}
                for s in self.specs.values()
                if self.grants[s.name] != "deny"
            ]
            if tools
            else []
        )
        for attempt in range(1, limits.max_retries + 2):
            remaining = self._check_time()
            span = self.recorder.start(
                "model",
                f"{self.config.model} · {phase}",
                self.root,
                input={"system": self.system, "messages": [_visible(m) for m in self.messages]},
                provider=self.config.provider,
                model=self.config.model,
                attempt=attempt,
                attributes={"phase": phase, "tools": [t["name"] for t in declared]},
            )
            self.run.model_calls += 1
            request = ModelRequest(
                model=self.config.model,
                messages=self.messages,
                system=self.system,
                tools=declared,
                temperature=self.config.temperature,
                max_tokens=limits.max_output_tokens,
                seed=self.run.seed,
                timeout=max(1.0, min(remaining, 300.0)),
                context={**self._synthetic_context(), "phase": phase, "attempt": attempt} if self.synthetic else {},
            )
            try:
                response = self.adapter.complete(request)
            except ProviderError as exc:
                self.clock.advance(exc.simulated_latency_ms or 0)
                self.usage_known = False  # the provider may have charged for a failed call without telling us
                self.recorder.end(span, error=(f"provider_{exc.kind}", exc.message))
                if not exc.retryable or attempt > limits.max_retries:
                    raise
                delay = limits.backoff_ms * 2 ** (attempt - 1)
                self.run.retries += 1
                self.recorder.event(span, "retry_scheduled", "warning", next_attempt=attempt + 1, wait_ms=delay)
                self.clock.sleep(min(delay, max(0.0, remaining * 1000)))
                continue
            self.clock.advance(response.simulated_latency_ms or 0)
            self._record_usage(span, response)
            self.recorder.end(
                span,
                output={
                    "text": response.text,
                    "tool_calls": [
                        {"name": c.name, "arguments": c.arguments or c.raw_arguments} for c in response.tool_calls
                    ],
                },
            )
            self._check_time()
            return response
        raise AssertionError("unreachable")

    def _record_usage(self, span: Span, response: ModelResponse) -> None:
        run = self.run
        span.input_tokens, span.output_tokens = response.input_tokens, response.output_tokens
        price = find_price(self.prices, self.config.provider, self.config.model, response.model)
        cost = estimate_cost(price, response.input_tokens, response.output_tokens)
        span.attributes = {
            **span.attributes,
            "usage_source": response.usage_source,
            "finish_reason": response.finish_reason,
            "response_model": response.model,
            "request_id": response.request_id,
            "cost_usd": cost,
        }
        if response.ignored_parameters:
            span.attributes["ignored_parameters"] = response.ignored_parameters
        if response.input_tokens is None or response.output_tokens is None:
            self.usage_known = False
        run.input_tokens = _add(run.input_tokens, response.input_tokens)
        run.output_tokens = _add(run.output_tokens, response.output_tokens)
        if cost is not None:
            self.cost += cost
            self.priced_calls += 1

    # ------------------------------------------------------------ tools

    def _run_tools(self, calls: list[ToolCall], approval: Approval | None = None) -> None:
        for index, call in enumerate(calls):
            result, error = self._run_tool(call, calls[index:], approval if index == 0 else None)
            content = result if isinstance(result, str) else json.dumps(result, default=str)
            message: dict[str, Any] = {
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.name,
                "arguments": call.arguments or {},
                "content": content[:50_000],
            }
            if error:
                message["error"] = error
                message["final"] = error in {"permission_denied", "approval_rejected"}
            self.messages.append(message)

    def _run_tool(self, call: ToolCall, pending: list[ToolCall], approval: Approval | None) -> tuple[Any, str]:
        """Execute one call. Returns (result, "") or (message for the model, error type)."""
        run, spec = self.run, self.specs.get(call.name)
        self._check_time()

        if approval is None and spec and call.arguments is not None and self.grants[call.name] == "ask":
            problem = schema_problem(call.arguments, spec.parameters)
            if not problem and self.options.approval_mode == "interactive":
                self._pause(call, spec, pending)

        run.tool_calls += 1
        span = self.recorder.start(
            "tool",
            call.name,
            self.root,
            input=call.arguments if call.arguments is not None else call.raw_arguments,
            attributes={"category": spec.category if spec else "unknown", "risk": spec.risk if spec else "unknown"},
        )

        def fail(kind: str, message: str) -> tuple[str, str]:
            run.tool_errors += 1
            self.recorder.end(span, error=(kind, message))
            return f"Error: {message}", kind

        if spec is None:
            return fail("unknown_tool", f"There is no tool named '{call.name}'")
        if self.grants[call.name] == "deny":
            return fail("permission_denied", f"This agent is not permitted to use '{call.name}'")
        if call.arguments is None:
            return fail("invalid_arguments", "The arguments were not a valid JSON object")
        problem = schema_problem(call.arguments, spec.parameters)
        if problem:
            return fail("invalid_arguments", problem)
        if self.grants[call.name] == "ask":
            allowed, note = self._approval_result(call, spec, approval)
            span.attributes = {**span.attributes, "approval": note}
            if not allowed:
                return fail("approval_rejected", f"The action was not approved: {note}")

        limits = self.config.limits
        for attempt in range(1, limits.max_retries + 2):
            span.attempt = attempt
            try:
                if spec.handler is not None:
                    self.clock.advance(
                        rng_for("tool", run.seed, run.case_key, run.trial, span.sequence, attempt).uniform(8, 140)
                    )
                    result = call_tool(self.world, spec, call.arguments)
                else:
                    result = self._call_custom_tool(call)
            except ToolError as exc:
                if not exc.transient or attempt > limits.max_retries:
                    return fail("tool_error", str(exc))
                delay = limits.backoff_ms * 2 ** (attempt - 1)
                run.retries += 1
                self.recorder.event(
                    span, "retry_scheduled", "warning", reason=str(exc), next_attempt=attempt + 1, wait_ms=delay
                )
                self.clock.sleep(delay)
                self._check_time_in(span)
                continue
            self.recorder.end(span, output=result)
            return result, ""
        raise AssertionError("unreachable")

    def _check_time_in(self, span: Span) -> None:
        try:
            self._check_time()
        except StopRunError as exc:
            self.recorder.end(span, error=("timeout", exc.message))
            raise

    def _call_custom_tool(self, call: ToolCall) -> Any:
        tool = next(t for t in self.config.custom_tools if t.name == call.name)
        try:
            data, _ = http_json("POST", tool.endpoint, {}, call.arguments, min(self._check_time(), 60))
            return data
        except ProviderError as exc:
            raise ToolError(exc.message, transient=exc.retryable) from exc

    # ------------------------------------------------------------ approvals

    def _approval_result(self, call: ToolCall, spec: ToolSpec, approval: Approval | None) -> tuple[bool, str]:
        if approval is not None:
            # The approval covers exactly the payload the reviewer saw, and nothing else.
            if approval.payload_hash != digest({"tool": call.name, "arguments": call.arguments}):
                return False, "the action changed after it was reviewed"
            if approval.status == "approved":
                return True, f"approved by {approval.reviewer_name}"
            return False, approval.decision_note or approval.status
        if self.options.approval_mode == "simulate" and spec.handler is not None:
            return True, "simulated approval (sandbox benchmark, no human involved)"
        return False, "no reviewer is available in this mode"

    def _pause(self, call: ToolCall, spec: ToolSpec, pending: list[ToolCall]) -> None:
        now = utcnow()
        approval = Approval(
            project_id=self.project.id,
            run_id=self.run.id,
            agent_name=self.agent.name,
            action=call.name,
            action_category=spec.category,
            risk=spec.risk,
            reason=f"The '{call.name}' tool needs approval for this agent",
            payload=sanitize_payload(call.arguments, self.project.settings),
            payload_hash=digest({"tool": call.name, "arguments": call.arguments}),
            synthetic=self.synthetic,
            requested_at=now,
            expires_at=now + APPROVAL_LIFETIME,
        )
        self.db.add(approval)
        self.db.flush()
        span = self.recorder.start("approval", f"Approval · {call.name}", self.root, input=call.arguments)
        self.recorder.event(span, "approval_requested", approval_id=approval.id, risk=spec.risk)
        self.recorder.end(span)
        state = {
            "messages": self.messages,
            "step": self.step,
            "pending": [vars(c) for c in pending],
            "approval_id": approval.id,
            "world": self.world.data,
            "failures_left": self.world.failures_left,
            "elapsed_ms": self.clock.elapsed_ms,
            "sequence": self.recorder.sequence,
            "trace_id": self.recorder.trace_id,
            "root_span_id": self.root.span_id,
            "cost": self.cost,
            "priced_calls": self.priced_calls,
            "usage_known": self.usage_known,
        }
        # The paused conversation is needed verbatim to resume, so it is encrypted instead of redacted.
        self.run.state = {"sealed": encrypt_secret(json.dumps(state, default=str))}
        raise PausedError

    # ------------------------------------------------------------ external HTTP agents

    def _call_http_agent(self) -> None:
        """Contract: POST {run_id, input, trial, seed} and receive {output, usage?, steps?}."""
        headers = {}
        if self.config.credential_id:
            credential = self.db.get(ProviderCredential, self.config.credential_id)
            if credential and credential.project_id == self.project.id and credential.secret_encrypted:
                headers["Authorization"] = f"Bearer {decrypt_secret(credential.secret_encrypted)}"
        run = self.run
        body = {"run_id": run.id, "input": run.input, "trial": run.trial, "seed": run.seed}
        span = self.recorder.start("step", "HTTP agent call", self.root, input=run.input)
        try:
            data, _ = http_json("POST", self.config.endpoint, headers, body, self._check_time())
        except ProviderError as exc:
            self.recorder.end(span, error=(f"agent_{exc.kind}", exc.message))
            raise
        if not isinstance(data, dict) or "output" not in data:
            self.recorder.end(span, error=("invalid_response", "The reply has no 'output' field"))
            raise StopRunError("invalid_response", "The agent's reply has no 'output' field")
        self.recorder.end(span, output=data["output"])
        for step in (data.get("steps") or [])[:200]:
            if isinstance(step, dict):
                child = self.recorder.start(
                    "tool" if step.get("kind") == "tool" else "step",
                    str(step.get("name", "step"))[:200],
                    span,
                    input=step.get("input"),
                    attributes={"reported_by_agent": True},
                )
                failure = step.get("error")
                self.recorder.end(
                    child, output=step.get("output"), error=("tool_error", str(failure)) if failure else None
                )
                if child.kind == "tool":
                    run.tool_calls += 1
                    run.tool_errors += bool(failure)
        usage = data.get("usage") or {}
        run.input_tokens, run.output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        run.output = sanitize_payload(data["output"], self.project.settings)
        if self.config.output_schema:
            problem = schema_problem(data["output"], self.config.output_schema, parse=isinstance(data["output"], str))
            if problem:
                raise StopRunError("invalid_output", f"The output does not match the output schema: {problem}")


def _add(total: int | None, value: int | None) -> int | None:
    return total if value is None else (total or 0) + value


def _visible(message: dict[str, Any]) -> dict[str, Any]:
    """What a trace shows. Provider-native blocks can hold private reasoning, so they are never recorded."""
    return {k: v for k, v in message.items() if k not in {"native", "final"}}


def schema_problem(value: Any, schema: dict[str, Any], *, parse: bool = False) -> str:
    """Return a short description of the first violation, or an empty string."""
    if parse:
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return "it is not valid JSON"
    try:
        error = jsonschema.exceptions.best_match(schemas.validator(schema).iter_errors(value))
    except Exception as exc:  # a reference that does not resolve inside the schema
        return f"the schema cannot be used: {exc}"[:300]
    if error is None:
        return ""
    path = ".".join(str(p) for p in error.absolute_path)
    return f"{path}: {error.message}"[:300] if path else error.message[:300]


def project_prompt(db: Session, project_id: str, version_id: str) -> PromptVersion | None:
    """A prompt version, only if it belongs to this project."""
    version = db.get(PromptVersion, version_id)
    prompt = db.get(Prompt, version.prompt_id) if version else None
    return version if prompt and prompt.project_id == project_id else None


def render_prompt(template: str, variables: dict[str, Any]) -> str:
    """Replace {{name}} placeholders. Deliberately not a template language: no code can run here."""
    for name, value in variables.items():
        template = template.replace("{{" + name + "}}", str(value))
    return template
