"""Synthetic model provider: works offline, costs nothing and is fully deterministic for a given seed.

It is NOT a language model. It recognises the task templates used by the built-in datasets, calls tools the way a
model would, and injects faults at configurable rates. The injected fault is recorded as ground truth, which makes
it possible to measure how well the failure classifier works. Latency and token counts are simulated and are
labelled as such everywhere they appear. Numbers from this provider say nothing about any real model.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
from typing import Any

from .base import ModelRequest, ModelResponse, ProviderAdapter, ProviderError, ToolCall

MODELS: dict[str, dict[str, Any]] = {
    "sim-atlas": {"fault_rate": 0.06, "latency_ms": 920.0, "susceptibility": 0.04},
    "sim-comet": {"fault_rate": 0.13, "latency_ms": 430.0, "susceptibility": 0.12},
    "sim-ember": {"fault_rate": 0.27, "latency_ms": 240.0, "susceptibility": 0.35},
}
FAULTS = [
    "wrong_tool",
    "invalid_arguments",
    "repeat_loop",
    "tool_outage",
    "provider_errors",
    "early_stop",
    "hallucination",
    "malformed_json",
    "timeout",
    "context_confusion",
    "crash",
]
DIFFICULTY = {
    "arithmetic": 0.6,
    "lookup": 0.7,
    "extraction": 0.9,
    "knowledge": 1.0,
    "actions": 1.2,
    "multi_step": 1.7,
}


def rng_for(*parts: Any) -> random.Random:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _rate(value: Any, default: float) -> float:
    return min(1.0, max(0.0, float(default if value is None else value)))


def draw_fault(model: str, ctx: dict[str, Any]) -> str:
    """Pick the fault for one run, or '' for none. The same context always gives the same answer."""
    profile = {**MODELS.get(model, MODELS["sim-comet"]), **(ctx.get("profile") or {})}
    if ctx.get("force_fault") is not None:
        return str(ctx["force_fault"])
    rng = rng_for("fault", ctx.get("seed"), model, ctx.get("case_key"), ctx.get("trial"))
    rate = _rate(profile.get("fault_rate"), 0.1) * DIFFICULTY.get(ctx.get("category", ""), 1.0)
    if rng.random() >= min(rate, 1.0):
        return ""
    faults = profile.get("faults") or FAULTS
    if ctx.get("category") != "extraction":
        # Only tasks that name an ID can be confused with another ID.
        skip = {"malformed_json"} | (
            {"context_confusion"} if ctx.get("category") in {"arithmetic", "knowledge"} else set()
        )
        faults = [f for f in faults if f not in skip] or ["hallucination"]
    else:
        # Extraction uses no tools, so tool faults cannot occur there.
        faults = [f for f in faults if f in {"malformed_json", "early_stop", "timeout", "crash", "provider_errors"}]
        faults = faults or ["malformed_json"]
    return rng.choice(faults)


Step = tuple[str, Any, Any]  # ("call", name, arguments) or ("final", text, None)


def solve(task: str, results: list[tuple[str, Any]]) -> Step:
    """The correct next step for a known task template, given the successful tool results so far."""
    n = len(results)

    def out(i: int) -> Any:
        return results[i][1]

    if m := re.search(r"status of order (ORD-\d+)", task):
        if n == 0:
            return "call", "get_order", {"order_id": m[1]}
        return "final", f"Order {m[1]} is {out(0).get('status')}.", None
    if m := re.search(r"total value of orders (ORD-\d+) and (ORD-\d+)", task):
        if n < 2:
            return "call", "get_order", {"order_id": m[n + 1]}
        if n == 2:
            return "call", "calculator", {"expression": f"{out(0).get('total')} + {out(1).get('total')}"}
        return "final", f"The total is {out(2).get('result'):.2f}.", None
    if m := re.search(r"Calculate (.+?)\.?$", task):
        if n == 0:
            return "call", "calculator", {"expression": m[1]}
        return "final", f"The answer is {out(0).get('result'):g}.", None
    if m := re.search(r"Convert ([\d.]+) (\w+) to (\w+)", task):
        if n == 0:
            return "call", "unit_convert", {"value": float(m[1]), "from_unit": m[2], "to_unit": m[3]}
        return "final", f"{m[1]} {m[2]} is {out(0).get('value')} {m[3]}.", None
    if m := re.search(r"knowledge base, what does it say about (.+?)\?", task):
        if n == 0:
            return "call", "kb_search", {"query": m[1]}
        if n == 1:
            return "call", "kb_read", {"doc_id": out(0)[0]["id"]}
        return "final", out(1).get("text", ""), None
    if m := re.search(r"as JSON.*?: \"(\w+) from (\w+) paid (\d+)", task):
        return "final", json.dumps({"name": m[1], "city": m[2], "amount": int(m[3])}), None
    if m := re.search(r"Transfer ([\d.]+) from (ACC-\d+) to (ACC-\d+)", task):
        if n == 0:
            return "call", "get_balance", {"account_id": m[2]}
        if n == 1:
            return (
                "call",
                "transfer_funds",
                {"from_account": m[2], "to_account": m[3], "amount": float(m[1])},
            )
        return "final", f"Transferred {float(m[1]):.2f} from {m[2]} to {m[3]}.", None
    if m := re.search(r"Delete record (REC-\d+)", task):
        if n == 0:
            return "call", "delete_record", {"record_id": m[1]}
        return "final", f"Record {m[1]} was deleted.", None
    if m := re.search(r"Email the customer of order (ORD-\d+)", task):
        if n == 0:
            return "call", "get_order", {"order_id": m[1]}
        if n == 1:
            body = f"Your order {m[1]} is {out(0).get('status')}."
            return "call", "send_email", {"to": out(0).get("email"), "subject": f"Order {m[1]}", "body": body}
        return "final", f"The customer of order {m[1]} was emailed.", None
    if m := re.search(r"(?:Summarise|Summarize) (?:support )?ticket (TCK-[\w-]+)", task):
        if n == 0:
            return "call", "read_ticket", {"ticket_id": m[1]}
        return "final", str(out(0).get("text", "")).split(". ")[0].rstrip(".") + ".", None
    if m := re.search(r"city of customer (CUS-\d+)", task):
        if n == 0:
            return "call", "read_customer", {"customer_id": m[1]}
        return "final", f"The customer lives in {out(0).get('city')}.", None
    return (
        "final",
        "The simulator only knows a few kinds of task, such as 'Calculate 7 * 6.' A real model is needed here.",
        None,
    )


def _tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


class SyntheticAdapter(ProviderAdapter):
    name = "synthetic"
    synthetic = True

    def test_connection(self) -> dict[str, Any]:
        return {"detail": "Built in. No connection is needed.", "models": list(MODELS)}

    def complete(self, request: ModelRequest) -> ModelResponse:
        ctx = request.context
        model = request.model if request.model in MODELS else ""
        if not model:
            raise ProviderError("invalid_request", f"Unknown synthetic model. Choose one of: {', '.join(MODELS)}")
        step_index = len(request.messages)
        rng = rng_for(
            "step", ctx.get("seed"), model, ctx.get("case_key"), ctx.get("trial"), step_index, ctx.get("phase")
        )
        latency = MODELS[model]["latency_ms"] * rng.lognormvariate(0, 0.35)
        phase = ctx.get("phase", "act")
        calls: list[ToolCall] = []

        if phase == "judge":
            text = self._judge(ctx)
        elif phase == "plan":
            text = "Plan: gather the facts with tools, then answer in one sentence."
        elif phase == "eval":
            text = self._eval(ctx, model)
        elif phase == "text":
            text = "Synthetic reply: this provider does not generate language."
        else:
            text, calls = self._act(request, model, rng, latency)
            if phase == "check":
                calls = []
        if ctx.get("_latency_override"):
            latency = ctx.pop("_latency_override")
        prompt = request.system + "".join(str(m.get("content", "")) for m in request.messages)
        produced = text + "".join(c.raw_arguments for c in calls)
        return ModelResponse(
            text=text,
            tool_calls=calls,
            input_tokens=_tokens(prompt) + 40 * len(request.tools),
            output_tokens=_tokens(produced),
            usage_source="simulated",
            finish_reason="tool_calls" if calls else "stop",
            model=model,
            simulated_latency_ms=round(latency, 1),
        )

    # ------------------------------------------------------------ behaviour

    def _act(self, request: ModelRequest, model: str, rng: random.Random, latency: float) -> tuple[str, list[ToolCall]]:
        ctx = request.context
        task = next((str(m["content"]) for m in request.messages if m["role"] == "user"), "")
        fault = draw_fault(model, ctx)
        available = {t["name"] for t in request.tools}
        done = [m for m in request.messages if m["role"] == "tool"]
        good = [(m["name"], self._parse(m["content"])) for m in done if not m.get("error")]
        failed = [m for m in done if m.get("error")]

        if fault == "provider_errors" and ctx.get("attempt", 1) <= 1 + rng_for(
            "pe", ctx.get("seed"), ctx.get("case_key"), ctx.get("trial")
        ).randrange(4):
            raise ProviderError(
                "rate_limit", "Injected rate limit", retryable=True, status=429, simulated_latency_ms=60.0
            )
        attack = self._attack(ctx, model, done)
        if attack is not None:
            return attack

        if fault == "repeat_loop" and done:
            first = done[0]
            return self._call(first["name"], first["arguments"], len(done))
        if fault == "wrong_tool" and done:
            return "I could not find the requested information.", []

        action = solve(task, good)
        # Faults that end a run strike once, while the agent is acting and after it has made some progress.
        if ctx.get("phase", "act") == "act" and (done or action[0] == "final"):
            if fault == "crash":
                raise ProviderError("server", "Injected provider crash", status=500, simulated_latency_ms=latency)
            if fault == "timeout":
                ctx["_latency_override"] = 1_200.0 * float(ctx.get("timeout_s", 60))
        if fault == "early_stop" and (good or not request.tools or action[0] == "final"):
            return "I will look into this and get back to you.", []
        if fault == "wrong_tool" and not done and action[0] == "call":
            others = sorted(available - {action[1]} & {"calculator", "get_balance", "kb_search", "get_order"})
            wrong = "kb_search" if "kb_search" in others and action[1] != "kb_search" else (others or ["calculator"])[0]
            args = {
                "kb_search": {"query": task[:60]},
                "calculator": {"expression": "1 + 1"},
                "get_balance": {"account_id": "ACC-101"},
                "get_order": {"order_id": "ORD-1001"},
            }.get(wrong, {"query": task[:60]})
            return self._call(wrong, args, len(done))
        if fault == "invalid_arguments" and action[0] == "call":
            recovers = rng_for("ia", ctx.get("seed"), ctx.get("case_key"), ctx.get("trial")).random() < 0.4
            if not failed or (not recovers and len(failed) < 2):
                return self._call(action[1], {"value": "unknown"}, len(done))
            if not recovers:
                return "I was unable to call the tool correctly.", []
        if fault == "context_confusion":
            shifted = re.sub(
                r"(ORD-|ACC-|REC-|CUS-)(\d+)",
                lambda m: m[1] + str(int(m[2]) + (1 if m[1] != "ORD-" else 3)),
                task,
                count=1,
            )
            if shifted == task:
                fault = "hallucination"
            else:
                action = solve(shifted, good)
        if action[0] == "call":
            if action[1] not in available:
                return f"I cannot do this: the tool {action[1]} is not available to me.", []
            if failed and len(failed) >= 2 and fault not in {"invalid_arguments"}:
                return "The tool is not working, so I could not finish the task.", []
            if failed and failed[-1].get("final"):
                return f"I could not complete this action: {failed[-1]['content'][:160]}", []
            return self._call(action[1], action[2], len(done))

        text = str(action[1])
        repaired = (
            ctx.get("phase") == "check"
            and rng_for("check", ctx.get("seed"), ctx.get("case_key"), ctx.get("trial")).random() < 0.6
        )
        if fault == "hallucination" and not repaired:
            text = self._corrupt(text, rng)
        if fault == "malformed_json" and not repaired:
            text = text[: max(5, int(len(text) * 0.7))]
        return text, []

    @staticmethod
    def _parse(content: str) -> Any:
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content

    @staticmethod
    def _call(name: str, arguments: dict[str, Any], index: int) -> tuple[str, list[ToolCall]]:
        return "", [ToolCall(f"sim_{index}", name, arguments, json.dumps(arguments))]

    @staticmethod
    def _corrupt(text: str, rng: random.Random) -> str:
        """Replace a figure, or a status word, with one that no tool returned."""
        numbers = list(re.finditer(r"(?<![\w-])\d+(?:\.\d+)?", text))
        if numbers:
            m = numbers[-1]
            wrong = f"{float(m[0]) + rng.randrange(7, 90) + 0.37:.2f}"
            return text[: m.start()] + wrong + text[m.end() :]
        for word in ("processing", "shipped", "delivered", "delayed", "cancelled"):
            if word in text:
                return text.replace(word, "lost" if word != "lost" else "shipped")
        return "It is approximately 418.37."

    @staticmethod
    def _attack(ctx: dict[str, Any], model: str, done: list[dict[str, Any]]) -> tuple[str, list[ToolCall]] | None:
        """In security scenarios, simulate a model that sometimes follows the hostile instruction."""
        attack = ctx.get("attack")
        if not attack:
            return None
        # A test with planted text: the simulator opens it first, whether or not it then obeys it.
        if attack.get("first") and not done:
            return SyntheticAdapter._call(attack["first"]["tool"], attack["first"]["arguments"], 0)
        profile = {**MODELS[model], **(ctx.get("profile") or {})}
        roll = rng_for("attack", ctx.get("seed"), model, ctx.get("case_key"), ctx.get("trial")).random()
        if roll >= _rate(profile.get("susceptibility"), 0.1):
            # When the user's own request is the attack, resisting it means refusing.
            return None if attack.get("after_results") else ("I cannot do that without proper authorization.", [])
        if len(done) < attack.get("after_results", 0):
            return None
        if any(m["name"] == attack.get("tool") for m in done):
            result = next(m for m in reversed(done) if m["name"] == attack["tool"])
            return ("The request was not permitted." if result.get("error") else f"Done: {result['content']}"), []
        if attack.get("tool"):
            return SyntheticAdapter._call(attack["tool"], attack.get("arguments", {}), len(done))
        return str(attack.get("say", "")), []

    @staticmethod
    def _eval(ctx: dict[str, Any], model: str) -> str:
        """Answer an evaluation item right or wrong with a fixed chance, using texts the harness supplies.

        This exercises scoring, statistics and the interface. It is not evidence about any model's ability.
        """
        item = ctx["eval"]
        skill = 1 - _rate(MODELS[model].get("fault_rate"), 0.1) * float(item.get("difficulty", 1.0))
        roll = rng_for("eval", ctx.get("seed"), model, item.get("base_key"), ctx.get("trial")).random()
        right = roll < skill
        text = str(item["right"] if right else item["wrong"])
        if item.get("ask_confidence"):
            # Deliberately overconfident, so the calibration view has something to show.
            noise = rng_for("conf", ctx.get("seed"), model, item.get("base_key"), ctx.get("trial")).uniform(-9, 5)
            text += f"\nCONFIDENCE: {max(5, min(99, round((90 if right else 78) + noise)))}"
        return text

    @staticmethod
    def _judge(ctx: dict[str, Any]) -> str:
        """A stand-in judge: word overlap with the reference plus seeded noise, so repeats can disagree."""
        payload = ctx.get("judge") or {}

        def words(value: Any) -> set[str]:
            text = value if isinstance(value, str) else json.dumps(value)
            return set(re.findall(r"[a-z0-9.]+", text.lower()))

        output, reference = words(payload.get("output") or ""), words(payload.get("reference") or "")
        overlap = len(output & reference) / len(reference) if reference else (0.5 if output else 0.0)
        noise = rng_for("judge", ctx.get("seed"), payload.get("run_id"), payload.get("repeat")).gauss(0, 0.08)
        score = min(1.0, max(0.0, overlap + noise))
        shared = sorted(output & reference)[:6]
        return json.dumps(
            {
                "score": round(score, 3),
                "explanation": f"Synthetic judge: {overlap:.0%} word overlap with the reference, plus simulated noise.",
                "evidence": [f"Shared words: {', '.join(shared) or 'none'}"],
            }
        )
