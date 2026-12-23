"""Custom Python evaluators, run in a separate, resource-limited process.

Off by default (AGENTOPS_ENABLE_CODE_EVALUATORS) and restricted to owners and administrators. The limits contain
mistakes and runaway code. They are not a hardened sandbox against a determined attacker: the child process can
still read files that the server user can read. Run the server in a container if you enable this.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from typing import Any

from pydantic import Field

from ..config import get_settings
from .base import EvalContext, EvalResult, Evaluator, StrictConfig, register

MEMORY_BYTES = 256 * 1024 * 1024
OUTPUT_BYTES = 200_000

RUNNER = """
import json, sys
payload = json.load(sys.stdin)
scope = {"__name__": "evaluator"}
exec(compile(payload["code"], "<evaluator>", "exec"), scope)
result = scope["evaluate"](payload["context"])
if not isinstance(result, dict):
    result = {"score": result}
sys.stdout.write("\\n@@RESULT@@" + json.dumps({k: result.get(k) for k in ("score", "explanation", "evidence")}))
"""


def _limits(cpu_seconds: int) -> Any:
    def apply() -> None:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, 1_000_000))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if sys.platform != "darwin":  # macOS does not enforce RLIMIT_AS
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))

    return apply


@lru_cache
def network_isolation() -> list[str]:
    """Use an empty network namespace where the operating system allows it."""
    unshare = shutil.which("unshare")
    if not unshare:
        return []
    probe = subprocess.run([unshare, "-rn", "true"], capture_output=True, timeout=5, check=False)  # noqa: S603
    return [unshare, "-rn"] if probe.returncode == 0 else []


def run_code(code: str, context: dict[str, Any], timeout: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="agentops-eval-") as folder:
        try:
            done = subprocess.run(  # noqa: S603
                [*network_isolation(), sys.executable, "-I", "-S", "-c", RUNNER],
                input=json.dumps({"code": code, "context": context}, default=str),
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=folder,
                env={"PATH": os.defpath},  # no inherited variables, so no secrets
                preexec_fn=_limits(max(1, int(timeout))),  # noqa: PLW1509
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"The evaluator did not finish within {timeout:g} seconds") from exc
    if done.returncode != 0:
        last = done.stderr.strip().splitlines()[-1:] or [f"exit code {done.returncode}"]
        raise ValueError(f"The evaluator failed: {last[0][:300]}")
    _, marker, payload = done.stdout[-OUTPUT_BYTES:].rpartition("@@RESULT@@")
    if not marker:
        raise ValueError("The evaluator returned nothing")
    return json.loads(payload)


@register
class PythonCode(Evaluator):
    type = "python_code"
    title = "Custom Python"
    description = "Your own evaluate(context) function, run in an isolated and resource-limited process."

    class Config(StrictConfig):
        code: str = Field(
            "def evaluate(context):\n    ok = 'refund' in (context['output'] or '').lower()\n"
            "    return {'score': 1.0 if ok else 0.0, 'explanation': 'Mentions refund' if ok else 'No mention'}\n",
            max_length=20_000,
        )
        timeout_s: float = Field(5, ge=0.5, le=30)

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        if not get_settings().enable_code_evaluators:
            return EvalResult.error("Code evaluators are switched off on this server")
        context = {
            "input": ctx.input,
            "output": ctx.output,
            "expected": ctx.expected,
            "criteria": ctx.criteria,
            "tool_calls": ctx.tool_calls,
            "duration_ms": ctx.duration_ms,
            "status": ctx.status,
        }
        try:
            result = run_code(config.code, context, config.timeout_s)
            score = float(result["score"])
        except (ValueError, TypeError, KeyError) as exc:
            return EvalResult.error(str(exc))
        if not 0 <= score <= 1:
            return EvalResult.error(f"The score {score} is outside 0 to 1")
        return EvalResult(score, str(result.get("explanation") or "")[:1000], "Custom code", result.get("evidence"))
