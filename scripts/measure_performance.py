"""Measures a real AgentOps server on this machine and prints the numbers with their conditions.

It starts its own server with an empty database, sends synthetic traces over HTTP, and reads them back.

  backend/.venv/bin/python scripts/measure_performance.py                      # SQLite
  AGENTOPS_DATABASE_URL=postgresql://... backend/.venv/bin/python scripts/measure_performance.py

Point AGENTOPS_DATABASE_URL at an empty database: the script writes thousands of runs into it.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

PORT = 8020
BASE = f"http://127.0.0.1:{PORT}/api/v1"


def cpu() -> str:
    try:
        lines = Path("/proc/cpuinfo").read_text().splitlines()
        return next(x.split(":", 1)[1].strip() for x in lines if x.startswith("model name"))
    except (OSError, StopIteration):
        return platform.processor() or "unknown"


def memory_mb(pid: int) -> float | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def run_events(spans: int, minutes_ago: float) -> list[dict[str, Any]]:
    """One agent run: a root step, then model and tool calls, each with a start and an end."""
    run_id, begin = uuid4().hex, datetime.now(UTC) - timedelta(minutes=minutes_ago)

    def event(type_: str, at: float, span: str | None = None, parent: str | None = None, **data: Any) -> dict[str, Any]:
        stamp = (begin + timedelta(milliseconds=at)).isoformat()
        return {"event_id": uuid4().hex, "type": type_, "run_id": run_id, "timestamp": stamp, "span_id": span,
                "parent_span_id": parent, "data": data}  # fmt: skip

    root = uuid4().hex[:16]
    out = [
        event("run.start", 0, agent=f"agent-{random.randrange(5)}", input="What is the status of order 1001?"),
        event("span.start", 0, root, name="agent", kind="agent"),
    ]
    for i in range(spans - 1):
        span, at = uuid4().hex[:16], i * 120.0
        if i % 2 == 0:
            out.append(event("span.start", at, span, root, name="model", kind="model", provider="synthetic", model="m",
                             input="A prompt of ordinary length. " * 20))  # fmt: skip
            out.append(event("span.end", at + 100, span, output="An answer.", usage={"input_tokens": 180, "output_tokens": 30}))  # fmt: skip
        else:
            out.append(event("span.start", at, span, root, name="get_order", kind="tool", input={"id": 1001}))
            out.append(event("span.end", at + 40, span, output={"status": "shipped", "total": 12.5}))
    failed = random.random() < 0.1
    out.append(event("span.end", spans * 120.0, root, output="Done"))
    end = {"status": "failed", "error": {"type": "ToolError", "message": "timeout"}} if failed else {"status": "completed", "output": "Shipped"}  # fmt: skip
    out.append(event("run.end", spans * 120.0 + 5, **end))
    return out


def summary(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "n": len(values),
        "p50_ms": round(statistics.median(ordered), 1),
        "p95_ms": round(ordered[max(0, int(0.95 * len(ordered)) - 1)], 1),
        "max_ms": round(ordered[-1], 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3000)
    parser.add_argument("--spans", type=int, default=10, help="spans per run")
    parser.add_argument("--json", type=Path, help="also write the figures to this file")
    args = parser.parse_args()
    random.seed(7)
    results: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as folder:
        env = {**os.environ, "AGENTOPS_DATA_DIR": folder, "AGENTOPS_INGEST_RATE_PER_MINUTE": "1000000",
               "AGENTOPS_EXECUTE_RATE_PER_MINUTE": "100000", "AGENTOPS_LOG_LEVEL": "ERROR"}  # fmt: skip
        server = subprocess.Popen(  # noqa: S603  (our own server, fixed arguments)
            [str(Path(sys.executable).parent / "agentops-server"), "serve", "--port", str(PORT)], env=env
        )
        try:
            http = httpx.Client(base_url=BASE, headers={"X-AgentOps-CSRF": "1"}, timeout=120, trust_env=False)
            for _ in range(100):
                try:
                    http.get("/health").raise_for_status()
                    break
                except httpx.HTTPError:
                    time.sleep(0.2)

            def call(method: str, path: str, body: Any = None) -> Any:
                response = http.request(method, path, json=body)
                response.raise_for_status()
                return response.json()

            call("POST", "/auth/signup", {"name": "Bench", "email": f"{uuid4().hex}@example.com", "password": "a long password"})  # fmt: skip
            workspace = call("POST", "/workspaces", {"name": "Bench"})
            pid = call("POST", "/projects", {"workspace_id": workspace["id"], "name": "Bench"})["id"]
            token = call("POST", f"/projects/{pid}/api-keys", {"name": "bench", "scopes": ["ingest"]})["token"]
            results["memory_idle_mb"] = memory_mb(server.pid)

            # 1. Ingestion: five runs in each request, one sender and then four.
            def send(batch: list[dict[str, Any]]) -> float:
                begin = time.perf_counter()
                response = httpx.post(f"{BASE}/ingest/events", json={"schema_version": "1.0", "events": batch},
                                      headers={"Authorization": f"Bearer {token}"}, timeout=120, trust_env=False)  # fmt: skip
                response.raise_for_status()
                assert not response.json()["rejected"], response.text
                return (time.perf_counter() - begin) * 1000

            batches = [
                [e for _ in range(5) for e in run_events(args.spans, random.uniform(0, 20 * 1440))]
                for _ in range(args.runs // 5)
            ]
            half = len(batches) // 2
            for name, part, senders in (("one sender", batches[:half], 1), ("four senders", batches[half:], 4)):
                begin = time.perf_counter()
                with ThreadPoolExecutor(senders) as pool:
                    times = list(pool.map(send, part))
                seconds, events = time.perf_counter() - begin, sum(len(b) for b in part)
                results[f"ingestion, {name}"] = {
                    "events_per_second": round(events / seconds),
                    "runs_per_second": round(len(part) * 5 / seconds, 1),
                    "events_per_request": len(part[0]),
                    **summary(times),
                }
            big = run_events(1500, 1)
            for i in range(0, len(big), 1000):
                send(big[i : i + 1000])
            results["memory_after_ingestion_mb"] = memory_mb(server.pid)

            # 2. Reading back, one request at a time.
            def timed(path: str, times: int) -> dict[str, float]:
                values = []
                for _ in range(times):
                    begin = time.perf_counter()
                    http.get(path).raise_for_status()
                    values.append((time.perf_counter() - begin) * 1000)
                return summary(values)

            listed = call("GET", f"/projects/{pid}/runs?limit=100&offset=50")["items"]
            values = []
            for run in listed:
                begin = time.perf_counter()
                http.get(f"/projects/{pid}/runs/{run['id']}").raise_for_status()
                values.append((time.perf_counter() - begin) * 1000)
            results[f"one trace, {args.spans} steps"] = summary(values)
            longest = call("GET", f"/projects/{pid}/runs?limit=1&sort=slowest")["items"][0]["id"]
            results["one trace, 1,500 steps"] = timed(f"/projects/{pid}/runs/{longest}", 20)
            results["list of 50 runs"] = timed(f"/projects/{pid}/runs?limit=50", 40)
            results["list of 50 failed runs"] = timed(f"/projects/{pid}/runs?limit=50&status=failed", 40)
            results["text search in runs"] = timed(f"/projects/{pid}/runs?limit=50&q=order", 20)
            results["overview, 30 days"] = timed(f"/projects/{pid}/analytics/overview?days=30", 20)

            # 3. Executing and scoring. The simulator answers at once, so this is AgentOps' own overhead.
            call("POST", f"/projects/{pid}/evaluators/defaults")
            data = call("POST", f"/projects/{pid}/datasets/builtin/support-desk")
            tools = [{"name": n, "permission": "allow"} for n in ("get_order", "calculator", "kb_search", "kb_read")]
            agent = call("POST", f"/projects/{pid}/agents", {"name": "Bench agent", "kind": "model", "config": {"provider": "synthetic", "model": "sim-comet", "tools": tools}})  # fmt: skip
            evaluators = [e["version"]["id"] for e in call("GET", f"/projects/{pid}/evaluators") if e["nature"] == "objective"]  # fmt: skip
            begin = time.perf_counter()
            bench = call("POST", f"/projects/{pid}/benchmarks", {"name": "b", "dataset_version_id": data["current_version_id"], "trials": 10, "evaluator_version_ids": evaluators, "configurations": [{"agent_id": agent["id"]}]})  # fmt: skip
            while (state := call("GET", f"/projects/{pid}/benchmarks/{bench['id']}"))["status"] in {"queued", "running"}:  # fmt: skip
                time.sleep(0.1)
            seconds = time.perf_counter() - begin
            results["agent benchmark"] = {
                "runs": state["done"],
                "runs_per_second": round(state["done"] / seconds, 1),
                "evaluations_per_second": round(state["done"] * len(evaluators) / seconds, 1),
            }
            suite = call("POST", f"/projects/{pid}/lab/suites/reasoning-core")
            model = call("POST", f"/projects/{pid}/lab/models", {"name": "m", "provider": "synthetic", "model": "sim-comet", "deployment": "synthetic"})  # fmt: skip
            begin = time.perf_counter()
            made = call("POST", f"/projects/{pid}/lab/evaluations", {"profile_ids": [model["id"]], "dataset_id": suite["dataset_id"], "trials": 50})  # fmt: skip
            while (state := call("GET", f"/projects/{pid}/lab/evaluations/{made['ids'][0]}"))["status"] in {"queued", "running"}:  # fmt: skip
                time.sleep(0.1)
            seconds = time.perf_counter() - begin
            results["model evaluation"] = {"answers": state["done"], "answers_per_second": round(state["done"] / seconds)}  # fmt: skip
            results["memory_at_the_end_mb"] = memory_mb(server.pid)
            file = Path(folder) / "agentops.db"
            if file.exists():
                results["database_file_mb"] = round(file.stat().st_size / 1e6, 1)
        finally:
            server.terminate()
            server.wait(10)
    conditions = {
        "date": datetime.now(UTC).date().isoformat(), "cpu": f"{cpu()}, {os.cpu_count()} cores visible",
        "system": f"{platform.system()} {platform.machine()}", "python": platform.python_version(),
        "database": "PostgreSQL" if "postgres" in os.environ.get("AGENTOPS_DATABASE_URL", "") else "SQLite",
        "runs_stored": args.runs, "spans_per_run": args.spans,
        "note": "Client and server share the same machine. One server process. Synthetic data.",
    }  # fmt: skip
    print(json.dumps({"conditions": conditions, "results": results}, indent=2))
    if args.json:
        args.json.write_text(json.dumps({"conditions": conditions, "results": results}, indent=2) + "\n")


if __name__ == "__main__":
    main()
