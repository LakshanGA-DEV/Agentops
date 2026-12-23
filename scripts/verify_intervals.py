"""How often do the 95% intervals for a success rate contain the true rate? A simulation, not a proof.

Each simulated agent has a success chance per task drawn from a beta distribution, so tasks differ in difficulty and
trials of one task are correlated. The truth is the mean chance over all possible tasks.

Run from the repository root:  backend/.venv/bin/python scripts/verify_intervals.py
"""

from __future__ import annotations

import random

from agentops_server import stats
from agentops_server.lab.metrics import rate_interval

ROUNDS, TRIALS = 1500, 3
SHAPES = {
    "varied tasks, mean 50%": (0.8, 0.8),
    "varied tasks, mean 80%": (2.0, 0.5),
    "similar tasks, mean 90%": (18, 2),
}


def main() -> None:
    rng = random.Random(20261223)
    print(f"{ROUNDS} simulated benchmarks per row, {TRIALS} trials per task, nominal coverage 95%\n")
    print(
        f"{'Tasks':>5}  {'Situation':<26}{'Used here':>10}{'Width':>8}{'Bootstrap':>11}{'All trials as independent':>27}"
    )
    for tasks in (3, 5, 10, 20, 50, 100):
        for name, (a, b) in SHAPES.items():
            truth, hit, width, boot, naive = a / (a + b), 0, 0.0, 0, 0
            for i in range(ROUNDS):
                rates = [
                    sum(rng.random() < p for _ in range(TRIALS)) / TRIALS
                    for p in (rng.betavariate(a, b) for _ in range(tasks))
                ]
                used = rate_interval(rates, TRIALS, i)
                hit += used["low"] <= truth <= used["high"]
                width += used["high"] - used["low"]
                low, high = stats.cluster_bootstrap(rates, seed=i, rounds=400) or (0, 0)
                boot += low <= truth <= high
                low, high = stats.wilson(round(sum(rates) * TRIALS), tasks * TRIALS) or (0, 0)
                naive += low <= truth <= high
            print(
                f"{tasks:>5}  {name:<26}{hit / ROUNDS:>10.1%}{width / ROUNDS:>8.2f}{boot / ROUNDS:>11.1%}{naive / ROUNDS:>27.1%}"
            )


if __name__ == "__main__":
    main()
