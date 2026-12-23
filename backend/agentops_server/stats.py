"""Statistics used for comparisons. Small, dependency-free and tested against known values."""

from __future__ import annotations

import json
import math
import random
from collections.abc import Sequence
from typing import Any


def percentile(values: Sequence[float], q: float) -> float | None:
    """Linear interpolation between closest ranks (the default method in NumPy)."""
    if not values:
        return None
    data = sorted(values)
    position = (len(data) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(data) - 1)
    return data[low] + (data[high] - data[low]) * (position - low)


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def stdev(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    centre = sum(values) / len(values)
    return math.sqrt(sum((v - centre) ** 2 for v in values) / (len(values) - 1))


def wilson(successes: float, total: int, z: float = 1.959963984540054) -> tuple[float, float] | None:
    """95% interval for a proportion. Assumes independent observations."""
    if total == 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def pass_hat_k(case_outcomes: Sequence[Sequence[bool]], k: int) -> float | None:
    """pass^k from tau-bench (Yao et al., 2024): the chance that k independent trials of a task ALL pass.

    Unbiased per-task estimate C(c, k) / C(n, k), averaged over tasks with at least k trials.
    """
    values = [math.comb(sum(o), k) / math.comb(len(o), k) for o in case_outcomes if len(o) >= k]
    return mean(values)


def _resample(rng: random.Random, n: int) -> list[int]:
    return [rng.randrange(n) for _ in range(n)]


def cluster_bootstrap(per_case: Sequence[float], *, seed: int = 0, rounds: int = 2000) -> tuple[float, float] | None:
    """95% interval for a mean over tasks, resampling whole tasks because trials of one task are correlated."""
    if len(per_case) < 2:
        return None
    rng = random.Random(seed)
    n = len(per_case)
    means = sorted(sum(per_case[i] for i in _resample(rng, n)) / n for _ in range(rounds))
    return means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]


def paired_difference(
    a: dict[str, float], b: dict[str, float], *, seed: int = 0, rounds: int = 2000
) -> dict[str, Any] | None:
    """Compare two configurations on the tasks both attempted: mean of (b - a) with a bootstrap interval."""
    shared = sorted(a.keys() & b.keys())
    if len(shared) < 2:
        return None
    deltas = [b[k] - a[k] for k in shared]
    interval = cluster_bootstrap(deltas, seed=seed, rounds=rounds)
    assert interval is not None
    return {
        "tasks": len(shared),
        "difference": sum(deltas) / len(deltas),
        "low": interval[0],
        "high": interval[1],
        "better": sum(d > 0 for d in deltas),
        "worse": sum(d < 0 for d in deltas),
        "equal": sum(d == 0 for d in deltas),
        "distinguishable": interval[0] > 0 or interval[1] < 0,
    }


def output_consistency(groups: Sequence[Sequence[Any]]) -> float | None:
    """Share of trial pairs, within each task, whose normalised outputs are identical."""
    scores = []
    for outputs in groups:
        keys = [json.dumps(o, sort_keys=True, default=str).casefold() for o in outputs]
        pairs = len(keys) * (len(keys) - 1) // 2
        if pairs:
            same = sum(math.comb(keys.count(k), 2) for k in set(keys))
            scores.append(same / pairs)
    return mean(scores)


def cohen_kappa(pairs: Sequence[tuple[bool, bool]]) -> float | None:
    """Agreement between two raters on pass or fail, corrected for chance."""
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(x == y for x, y in pairs) / n
    p1, p2 = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    expected = p1 * p2 + (1 - p1) * (1 - p2)
    if expected == 1:
        return None  # undefined: both raters gave one identical answer throughout
    return (observed - expected) / (1 - expected)
