"""A small pilot of the protocol in docs/research/EXPERIMENTAL_PROTOCOL.md. It uses the simulator, so it tests the
method and says nothing about any real model.

Question: how often would a benchmark with few trials rank two agents in the wrong order?
Design: three simulated agents, 24 tasks, 20 trials each. The ranking from all 20 trials is the reference. Smaller
benchmarks are drawn from the stored outcomes: k trials per task, without replacement, 5,000 times.

  backend/.venv/bin/python scripts/pilot_trials.py
"""

from __future__ import annotations

import csv
import io
import os
import random
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

TRIALS, DRAWS, SEED = 20, 5000, 11


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(AGENTOPS_DATA_DIR=folder, AGENTOPS_LOG_LEVEL="ERROR", AGENTOPS_DATABASE_URL="")
        os.environ["AGENTOPS_EXECUTE_RATE_PER_MINUTE"] = "100000"
        from fastapi.testclient import TestClient

        from agentops_server import db, jobs, stats
        from agentops_server.cli import migrate
        from agentops_server.main import create_app

        jobs.inline = True
        migrate()
        http = TestClient(create_app(), headers={"X-AgentOps-CSRF": "1"})

        def call(method: str, path: str, body: object = None) -> dict:
            response = http.request(method, "/api/v1" + path, json=body)
            assert response.status_code < 300, response.text
            return response.json()

        call("POST", "/auth/signup", {"name": "Pilot", "email": "pilot@example.com", "password": "a long password"})
        workspace = call("POST", "/workspaces", {"name": "Pilot"})["id"]
        base = "/projects/" + call("POST", "/projects", {"workspace_id": workspace, "name": "Pilot"})["id"]
        call("POST", base + "/evaluators/defaults")
        data = call("POST", base + "/datasets/builtin/support-desk")
        names = ("get_order", "calculator", "unit_convert", "kb_search", "kb_read", "get_balance")
        tools = [{"name": n, "permission": "allow"} for n in names]
        configurations = []
        for label, model, shape in (
            ("comet", "sim-comet", "tool_loop"),
            ("comet, self-check", "sim-comet", "self_check"),
            ("ember", "sim-ember", "tool_loop"),
        ):
            body = {
                "name": label,
                "config": {"provider": "synthetic", "model": model, "architecture": shape, "tools": tools},
            }
            configurations.append({"agent_id": call("POST", base + "/agents", body)["id"], "label": label})
        checks = [e["version"]["id"] for e in call("GET", base + "/evaluators") if e["nature"] == "objective"]
        bench = call("POST", base + "/benchmarks", {"name": "Pilot", "dataset_version_id": data["current_version_id"], "trials": TRIALS, "seed": SEED, "evaluator_version_ids": checks, "configurations": configurations})  # fmt: skip
        table = http.get(f"/api/v1{base}/benchmarks/{bench['id']}/export?format=csv").text
        outcomes: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
        for r in csv.DictReader(io.StringIO(table)):
            outcomes[r["configuration"]][r["case_key"]].append(r["outcome"] == "pass")
        db.reset_engine()

    full = {c: {k: sum(v) / len(v) for k, v in cases.items()} for c, cases in outcomes.items()}
    print(f"{sum(len(v) for c in outcomes.values() for v in c.values())} simulated runs\n")
    for c, cases in full.items():
        print(f"  {c:<20} success {sum(cases.values()) / len(cases):.1%} over {len(cases)} tasks")
    rng, labels = random.Random(SEED), list(full)
    print(f"\n{'Pair':<34}{'Difference':>11}" + "".join(f"{f'k={k}':>9}" for k in (1, 3, 5, 10)))
    for i, a in enumerate(labels):
        for b in labels[i + 1 :]:
            result = stats.paired_difference(full[a], full[b], seed=SEED)
            assert result
            truth = result["difference"]
            line = f"{a + ' / ' + b:<34}{truth * 100:>+8.1f} pp"
            for k in (1, 3, 5, 10):
                wrong = 0
                for _ in range(DRAWS):
                    gap = sum(sum(rng.sample(outcomes[b][t], k)) - sum(rng.sample(outcomes[a][t], k)) for t in full[a])
                    wrong += gap * truth <= 0  # a tie also fails to show the order
                line += f"{wrong / DRAWS:>9.1%}"
            print(line + f"   95% interval {result['low'] * 100:+.1f} to {result['high'] * 100:+.1f}")
    print(f"\nk columns: share of {DRAWS:,} smaller benchmarks that gave the opposite order or a tie.")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
    main()
