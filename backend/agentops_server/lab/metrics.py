"""Metric definitions. Pure functions with explicit conventions, checked against hand-calculated fixtures.

An undefined metric is None, never 0. Conventions are listed in docs/METRIC_VALIDATION_REPORT.md.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from typing import Any

from .. import stats

MIN_BOOTSTRAP = 10  # with fewer tasks, resampling them gives intervals that are far too narrow
METRICS_VERSION = "1.0"
MISSING = None


def ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


# ---------------------------------------------------------------- classification


def classification(truth: Sequence[str], predicted: Sequence[str | None]) -> dict[str, Any]:
    """Single-label classification. A missing or invalid prediction counts against accuracy and recall.

    Per-class precision is undefined when a class is never predicted, and recall when it never occurs. Macro F1
    averages every class present in the truth, taking an undefined F1 as 0 (the scikit-learn default).
    """
    if len(truth) != len(predicted):
        raise ValueError("truth and predictions must have the same length")
    labels = sorted(set(truth) | {p for p in predicted if p is not None})
    pairs = Counter(zip(truth, predicted, strict=True))
    n = len(truth)
    correct = sum(pairs[(c, c)] for c in labels)
    per_class: dict[str, dict[str, Any]] = {}
    for c in labels:
        tp = pairs[(c, c)]
        fp = sum(pairs[(t, c)] for t in labels if t != c)
        fn = sum(count for (t, p), count in pairs.items() if t == c and p != c)
        precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
        per_class[c] = {
            "precision": precision,
            "recall": recall,
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "support": tp + fn,
        }
    present = [c for c in labels if per_class[c]["support"]]
    valid = sum(p is not None for p in predicted)
    micro_precision, micro_recall = ratio(correct, valid), ratio(correct, n)
    return {
        "n": n,
        "invalid": n - valid,
        "accuracy": ratio(correct, n),
        "accuracy_valid_only": ratio(correct, valid),
        "macro_f1": stats.mean([per_class[c]["f1"] or 0.0 for c in present]),
        "micro_f1": ratio(2 * correct, valid + n),
        "micro_precision": micro_precision,
        "micro_recall": micro_recall,
        "per_class": per_class,
        "labels": labels,
        "confusion": [[pairs[(t, p)] for p in labels] for t in labels],  # rows are truth, columns are predictions
        "missing_by_class": {t: pairs[(t, None)] for t in labels if pairs[(t, None)]},
    }


def roc_auc(truth: Sequence[bool], scores: Sequence[float]) -> float | None:
    """Probability that a random positive outranks a random negative, counting ties as one half."""
    positives = sum(truth)
    negatives = len(truth) - positives
    if not positives or not negatives:
        return None  # undefined with a single class
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    rank_sum, i = 0.0, 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        shared_rank = (i + j) / 2 + 1  # tied scores share their average rank
        rank_sum += shared_rank * sum(truth[order[k]] for k in range(i, j + 1))
        i = j + 1
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def average_precision(truth: Sequence[bool], scores: Sequence[float]) -> float | None:
    """Area under the precision-recall curve as a step function (average precision). Ties share one threshold."""
    total = sum(truth)
    if not total:
        return None
    area = tp = seen = 0.0
    previous = 0.0
    for threshold in sorted(set(scores), reverse=True):
        group = [t for t, s in zip(truth, scores, strict=True) if s == threshold]
        tp += sum(group)
        seen += len(group)
        recall = tp / total
        area += (recall - previous) * (tp / seen)
        previous = recall
    return area


# ---------------------------------------------------------------- regression


def regression(truth: Sequence[float], predicted: Sequence[float]) -> dict[str, float | None]:
    """R squared is 1 - SSE/SST with SST around the mean of the truth; undefined when the truth is constant."""
    if len(truth) != len(predicted):
        raise ValueError("truth and predictions must have the same length")
    if not truth:
        return {"n": 0, "mae": None, "mse": None, "rmse": None, "r2": None}
    errors = [p - t for t, p in zip(truth, predicted, strict=True)]
    mse = sum(e * e for e in errors) / len(errors)
    centre = sum(truth) / len(truth)
    sst = sum((t - centre) ** 2 for t in truth)
    return {
        "n": len(truth),
        "mae": sum(abs(e) for e in errors) / len(errors),
        "mse": mse,
        "rmse": math.sqrt(mse),
        "r2": 1 - sum(e * e for e in errors) / sst if sst else None,
    }


# ---------------------------------------------------------------- calibration

BINS = 10


def brier(pairs: Sequence[tuple[float, bool]]) -> float | None:
    """Mean squared distance between confidence and outcome. 0 is perfect; always saying 50% gives 0.25."""
    return sum((c - k) ** 2 for c, k in pairs) / len(pairs) if pairs else None


def reliability_bins(pairs: Sequence[tuple[float, bool]], bins: int = BINS) -> list[dict[str, Any]]:
    """Equal-width bins (0, 0.1], (0.1, 0.2] ... with 0 in the first."""
    totals = [[0.0, 0.0, 0.0] for _ in range(bins)]  # count, confidence, correct
    for c, k in pairs:
        # Rounding removes float noise such as 0.3 * 10 = 3.0000000000000004.
        row = totals[max(0, min(bins - 1, math.ceil(round(c * bins, 9)) - 1))]
        row[0] += 1
        row[1] += c
        row[2] += k
    return [
        {"from": i / bins, "to": (i + 1) / bins, "count": int(n), "confidence": ratio(c, n), "accuracy": ratio(k, n)}
        for i, (n, c, k) in enumerate(totals)
    ]


def ece(pairs: Sequence[tuple[float, bool]], bins: int = BINS) -> float | None:
    """Expected calibration error: the gap between confidence and accuracy per bin, weighted by the bin's size."""
    if not pairs:
        return None
    rows = [b for b in reliability_bins(pairs, bins) if b["count"]]
    return sum(b["count"] * abs(b["accuracy"] - b["confidence"]) for b in rows) / len(pairs)


def calibration(confidences: Sequence[float | None], correct: Sequence[bool], bins: int = BINS) -> dict[str, Any]:
    """Items without a confidence are counted, never imputed."""
    pairs = [(c, k) for c, k in zip(confidences, correct, strict=True) if c is not None]
    if any(not 0 <= c <= 1 for c, _ in pairs):
        raise ValueError("a confidence must lie between 0 and 1")
    return {
        "n": len(pairs),
        "missing": len(confidences) - len(pairs),
        "bins": reliability_bins(pairs, bins) if pairs else [],
        "brier": brier(pairs),
        "ece": ece(pairs, bins),
        "mean_confidence": stats.mean([c for c, _ in pairs]),
        "accuracy": stats.mean([float(k) for _, k in pairs]),
        "auroc": roc_auc([k for _, k in pairs], [c for c, _ in pairs]),
    }


def selective(confidences: Sequence[float | None], correct: Sequence[bool]) -> list[dict[str, float]]:
    """Accuracy when only the most confident share of answers is kept. Equal confidences are kept together."""
    pairs = sorted(((c, k) for c, k in zip(confidences, correct, strict=True) if c is not None), reverse=True)
    out = []
    for i, (c, _) in enumerate(pairs):
        if i + 1 == len(pairs) or pairs[i + 1][0] != c:
            kept = pairs[: i + 1]
            out.append(
                {"threshold": c, "coverage": len(kept) / len(pairs), "accuracy": sum(k for _, k in kept) / len(kept)}
            )
    return out


# ---------------------------------------------------------------- coding, text, latency


def pass_at_k(samples: Sequence[Sequence[bool]], k: int) -> float | None:
    """Unbiased estimate of P(at least one of k samples passes), averaged over tasks (Chen et al., 2021).

    Needs independent samples from the same settings. Tasks with fewer than k samples make it undefined.
    """
    if not samples or any(len(s) < k for s in samples):
        return None
    values = []
    for s in samples:
        n, c = len(s), sum(s)
        values.append(1.0 if n - c < k else 1 - math.comb(n - c, k) / math.comb(n, k))
    return stats.mean(values)


def chrf(hypothesis: str, reference: str, order: int = 6, beta: float = 2.0) -> float | None:
    """Character n-gram F-score for translation (Popović, 2015), on text without spaces, from 0 to 1.

    Measures surface overlap with one reference. It does not measure whether the meaning survived.
    """
    h, r = "".join(hypothesis.split()), "".join(reference.split())
    if not r:
        return None
    precisions, recalls = [], []
    for n in range(1, order + 1):
        a = Counter(h[i : i + n] for i in range(len(h) - n + 1))
        b = Counter(r[i : i + n] for i in range(len(r) - n + 1))
        if not b:
            break
        overlap = sum((a & b).values())
        precisions.append(overlap / sum(a.values()) if a else 0.0)
        recalls.append(overlap / sum(b.values()))
    p, q = sum(precisions) / len(precisions), sum(recalls) / len(recalls)
    return (1 + beta**2) * p * q / (beta**2 * p + q) if p + q else 0.0


P99_MINIMUM = 100


def latency(values: Sequence[float]) -> dict[str, Any]:
    """Percentiles from completed requests only. P99 needs 100 samples; below that it would echo the maximum."""
    return {
        "n": len(values),
        "mean_ms": stats.mean(values),
        "median_ms": stats.percentile(values, 0.5),
        "p90_ms": stats.percentile(values, 0.9),
        "p95_ms": stats.percentile(values, 0.95),
        "p99_ms": stats.percentile(values, 0.99) if len(values) >= P99_MINIMUM else None,
        "p99_note": ""
        if len(values) >= P99_MINIMUM
        else f"Needs {P99_MINIMUM} completed requests; there are {len(values)}",
    }


def rate_interval(per_case: Sequence[float], trials: int, seed: int = 0) -> dict[str, Any]:
    """95% interval for a success rate, choosing a method the data can support.

    Trials of one task are correlated, so the task is the unit. With several trials and at least MIN_BOOTSTRAP tasks,
    whole tasks are resampled. Otherwise Wilson is used with the number of tasks: a share between 0 and 1 never varies
    more than a yes-or-no result with the same mean, so this errs on the wide side. It also covers the case where every
    task has the same rate, for which the bootstrap would collapse to a point.
    """
    n = len(per_case)
    if n == 0:
        return {"low": None, "high": None, "method": "none", "n_tasks": 0}
    if trials > 1 and n >= MIN_BOOTSTRAP and len(set(per_case)) > 1:
        found, method = stats.cluster_bootstrap(per_case, seed=seed), "bootstrap over tasks"
    else:
        found, method = stats.wilson(sum(per_case), n), "Wilson over tasks"
    return {"low": found[0] if found else None, "high": found[1] if found else None, "method": method, "n_tasks": n}


def sign_flip_p(differences: Sequence[float], *, seed: int = 0, rounds: int = 10_000) -> float | None:
    """Paired randomisation test: how often random sign flips give a mean difference at least this large.

    Exact for up to 14 non-zero differences, otherwise Monte Carlo with the add-one correction.
    """
    values = [d for d in differences if d]
    if not differences:
        return None
    if not values:
        return 1.0
    observed = abs(sum(values)) - 1e-12
    if len(values) <= 14:
        hits = 0
        for mask in range(1 << len(values)):
            hits += abs(sum(v if mask >> i & 1 else -v for i, v in enumerate(values))) >= observed
        return hits / (1 << len(values))
    import random

    rng = random.Random(seed)
    hits = sum(abs(sum(v if rng.random() < 0.5 else -v for v in values)) >= observed for _ in range(rounds))
    return (hits + 1) / (rounds + 1)


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjustment for several comparisons."""
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    adjusted, highest = [0.0] * len(p_values), 0.0
    for rank, i in enumerate(order):
        highest = max(highest, min(1.0, (len(p_values) - rank) * p_values[i]))
        adjusted[i] = highest
    return adjusted


def settle(results: list[dict[str, Any]], alpha: float = 0.05) -> None:
    """Holm over one family of comparisons that each carry a p-value under "p".

    A difference counts only if its interval and its adjusted p-value agree. The interval alone calls two identical
    agents different far too often when tasks are few or comparisons are many.
    """
    for result, adjusted in zip(results, holm([r["p"] for r in results]), strict=True):
        result["p_adjusted"] = adjusted
        result["distinguishable"] = bool(result["distinguishable"] and adjusted < alpha)
