"""Command line checks for continuous integration.

    python -m agentops_sdk gate BENCHMARK_ID --min-success 0.8
    python -m agentops_sdk gate BENCHMARK_ID --rerun --allowed-drop 0.05

Exit codes: 0 pass, 1 fail, 2 not enough evidence, 3 could not check.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

PASS, FAIL, INSUFFICIENT, BROKEN = 0, 1, 2, 3
ENDED = {"completed", "failed", "cancelled", "interrupted"}
NAMES = {
    "min_success": "Success rate",
    "max_latency_p95_ms": "Latency P95",
    "max_cost_per_run_usd": "Cost per run",
    "max_error_rate": "Error rate",
    "baseline": "Against the baseline",
}


class CheckError(Exception):
    """The gate could not be evaluated."""


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    base = os.environ.get("AGENTOPS_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    key = os.environ.get("AGENTOPS_API_KEY", "")
    if not key:
        raise CheckError("Set AGENTOPS_API_KEY to a key with the 'read' scope, and 'run' for --rerun")
    if not base.startswith(("http://", "https://")):
        raise CheckError("AGENTOPS_BASE_URL must start with http:// or https://")
    request = urllib.request.Request(  # noqa: S310 - the scheme is checked above
        f"{base}/api/v1/ci/benchmarks/{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = exc.reason
        raise CheckError(f"The server answered {exc.code}: {detail}") from None
    except (OSError, ValueError) as exc:
        raise CheckError(f"Could not reach {base}: {exc}") from None


def _wait(benchmark: str, timeout: float, quiet: bool) -> None:
    deadline, shown = time.monotonic() + timeout, -1
    while True:
        state = _call("GET", benchmark)
        if state["status"] in ENDED:
            return
        if time.monotonic() > deadline:
            raise CheckError(f"The benchmark did not finish within {timeout:.0f} seconds")
        if not quiet and state["done"] != shown:
            shown = state["done"]
            print(f"  {shown} of {state['total']} runs", file=sys.stderr)
        time.sleep(2)


def _value(rule: str, value: Any) -> str:
    if value is None:
        return "unknown"
    if rule in {"min_success", "max_error_rate"}:
        return f"{value:.1%}"
    if rule == "baseline":
        return f"{value * 100:+.1f} points"
    return f"{value:,.0f} ms" if rule.endswith("_ms") else f"${value:.4f}"


def _show(result: dict[str, Any]) -> None:
    sign = {"pass": "PASS", "fail": "FAIL", "insufficient": "NOT SURE"}
    print(f"{result['benchmark']}: {sign[result['verdict']]}")
    for text in result["blockers"]:
        print(f"  ! {text}")
    for configuration in result["configurations"]:
        print(f"  {configuration['label']}")
        for c in configuration["checks"]:
            limit = "" if c["rule"] == "baseline" else f" (limit {_value(c['rule'], c['limit'])})"
            print(f"    {sign[c['verdict']]:<9}{NAMES[c['rule']]}: {_value(c['rule'], c['value'])}{limit}. {c['note']}")
    if result["synthetic"]:
        print("  Simulated runs: this shows that the check works and says nothing about a real model.")


def gate(args: argparse.Namespace) -> int:
    rules = {
        "min_success": args.min_success,
        "max_latency_p95_ms": args.max_p95_ms,
        "max_cost_per_run_usd": args.max_cost,
        "max_error_rate": args.max_error_rate,
        "baseline_id": args.baseline,
        "configuration": args.configuration,
    }
    benchmark = args.benchmark
    if args.rerun:
        started = _call("POST", f"{benchmark}/run", {})
        rules["baseline_id"] = args.baseline or benchmark
        benchmark = started["id"]
        if not args.json:
            print(f"Started '{started['name']}' with {started['total']} runs", file=sys.stderr)
    if rules["baseline_id"]:
        rules["allowed_drop"] = args.allowed_drop
    _wait(benchmark, args.timeout, args.json)
    result = _call("POST", f"{benchmark}/gate", {k: v for k, v in rules.items() if v is not None})
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _show(result)
    code = {"pass": PASS, "fail": FAIL, "insufficient": INSUFFICIENT}[result["verdict"]]
    return PASS if code == INSUFFICIENT and args.allow_unsure else code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentops_sdk", description="Checks for continuous integration")
    commands = parser.add_subparsers(dest="command", required=True)
    g = commands.add_parser(
        "gate", help="pass or fail a benchmark", epilog="Exit codes: 0 pass, 1 fail, 2 not sure, 3 error."
    )
    g.add_argument("benchmark", help="ID of the benchmark, from its address in the web app")
    g.add_argument("--rerun", action="store_true", help="repeat it with the current agents, then compare")
    g.add_argument("--min-success", type=float, metavar="SHARE", help="for example 0.8")
    g.add_argument("--max-p95-ms", type=float, metavar="MS")
    g.add_argument("--max-cost", type=float, metavar="USD", help="average cost of one run")
    g.add_argument("--max-error-rate", type=float, metavar="SHARE")
    g.add_argument("--baseline", metavar="ID", help="benchmark that must not be clearly better")
    g.add_argument("--allowed-drop", type=float, default=0.0, metavar="SHARE", help="accepted drop, for example 0.05")
    g.add_argument("--configuration", metavar="LABEL", help="check one configuration only")
    g.add_argument("--allow-unsure", action="store_true", help="exit with 0 when the evidence is not enough")
    g.add_argument("--timeout", type=float, default=1800, metavar="SECONDS")
    g.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        return gate(args)
    except CheckError as exc:
        print(f"Could not check: {exc}", file=sys.stderr)
        return BROKEN


if __name__ == "__main__":
    sys.exit(main())
