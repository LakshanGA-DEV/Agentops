"""Check the metric engine against independent, widely used implementations on random data.

    uv run --python backend/.venv/bin/python --with scikit-learn --with scipy --with statsmodels --with sacrebleu \\
        --with numpy python scripts/verify_metrics.py

These packages are not dependencies of AgentOps. They are only used here, as a second opinion.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np
from sacrebleu.metrics import CHRF
from scipy.stats import permutation_test
from sklearn import metrics as sk
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from agentops_server import stats
from agentops_server.lab import metrics as ours

ROUNDS = 300
rng = random.Random(20261223)
worst: dict[str, float] = {}


def check(name: str, mine: float | None, reference: float) -> None:
    assert mine is not None, name
    worst[name] = max(worst.get(name, 0.0), abs(mine - float(reference)))


for _ in range(ROUNDS):
    n = rng.randint(20, 200)
    labels = "abcd"[: rng.randint(2, 4)]
    truth = [rng.choice(labels) for _ in range(n)]
    predicted = [t if rng.random() < 0.7 else rng.choice(labels) for t in truth]
    result = ours.classification(truth, predicted)
    check("accuracy", result["accuracy"], sk.accuracy_score(truth, predicted))
    present = sorted(set(truth))
    check(
        "macro F1", result["macro_f1"], sk.f1_score(truth, predicted, labels=present, average="macro", zero_division=0)
    )
    check("micro F1", result["micro_f1"], sk.f1_score(truth, predicted, average="micro"))
    precision, recall, f1, _ = sk.precision_recall_fscore_support(
        truth, predicted, labels=result["labels"], average=None, zero_division=0
    )
    for i, label in enumerate(result["labels"]):
        row = result["per_class"][label]
        check("per-class precision", row["precision"] or 0.0, precision[i])
        check("per-class recall", row["recall"] or 0.0, recall[i])
        check("per-class F1", row["f1"] or 0.0, f1[i])
    assert (np.array(result["confusion"]) == sk.confusion_matrix(truth, predicted, labels=result["labels"])).all()
    worst["confusion matrix"] = 0.0

    binary = [rng.random() < 0.4 for _ in range(n)]
    if any(binary) and not all(binary):
        scores = [round(min(1, max(0, rng.gauss(0.6 if b else 0.4, 0.25))), 2) for b in binary]  # rounding makes ties
        check("ROC-AUC", ours.roc_auc(binary, scores), sk.roc_auc_score(binary, scores))
        check(
            "PR-AUC (average precision)",
            ours.average_precision(binary, scores),
            sk.average_precision_score(binary, scores),
        )
        check("Brier score", ours.brier(list(zip(scores, binary, strict=True))), sk.brier_score_loss(binary, scores))
        # ECE computed a second way, straight from the definition with NumPy.
        c, k = np.array(scores), np.array(binary, dtype=float)
        bins = np.clip(np.ceil(np.round(c * 10, 9)).astype(int) - 1, 0, 9)
        expected = sum(
            (bins == b).mean() * abs(k[bins == b].mean() - c[bins == b].mean()) for b in range(10) if (bins == b).any()
        )
        check("ECE", ours.ece(list(zip(scores, binary, strict=True))), expected)

    x = [rng.gauss(0, 5) for _ in range(n)]
    y = [v + rng.gauss(0, 2) for v in x]
    r = ours.regression(x, y)
    check("MAE", r["mae"], sk.mean_absolute_error(x, y))
    check("MSE", r["mse"], sk.mean_squared_error(x, y))
    check("RMSE", r["rmse"], sk.root_mean_squared_error(x, y))
    check("R squared", r["r2"], sk.r2_score(x, y))
    for q in (0.5, 0.9, 0.95, 0.99):
        check("percentiles", stats.percentile(y, q), np.percentile(y, q * 100))

    hits = rng.randint(0, n)
    low, high = stats.wilson(hits, n)  # type: ignore[misc]
    reference = proportion_confint(hits, n, method="wilson")
    check("Wilson interval", low, reference[0])
    check("Wilson interval", high, reference[1])
    p = [rng.random() ** 2 for _ in range(rng.randint(1, 8))]
    for a, b in zip(ours.holm(p), multipletests(p, method="holm")[1], strict=True):
        check("Holm adjustment", a, b)
    pairs = [(rng.random() < 0.6, rng.random() < 0.6) for _ in range(n)]
    check("Cohen's kappa", stats.cohen_kappa(pairs), sk.cohen_kappa_score(*zip(*pairs, strict=True)))

for _ in range(40):
    d = [rng.choice([-1, -0.5, 0.25, 0.5, 1]) for _ in range(rng.randint(5, 11))]
    exact = permutation_test(
        (np.array(d),), np.sum, permutation_type="samples", n_resamples=np.inf, alternative="two-sided"
    )
    check("paired sign-flip p-value", ours.sign_flip_p(d), exact.pvalue)

chrf = CHRF(char_order=6, word_order=0, beta=2)
words = [
    "the",
    "library",
    "opens",
    "at",
    "nine",
    "in",
    "morning",
    "my",
    "sister",
    "lives",
    "small",
    "house",
    "near",
    "river",
    "we",
    "bought",
    "books",
]
for _ in range(ROUNDS):
    a, b = (" ".join(rng.choice(words) for _ in range(rng.randint(3, 12))) for _ in range(2))
    check("chrF", ours.chrf(a, b), chrf.sentence_score(a, [b]).score / 100)

width = max(map(len, worst))
print(f"{'Metric'.ljust(width)}  Largest difference")
failed = False
for name, value in sorted(worst.items()):
    # chrF: sacrebleu smooths zero counts with 1e-16, and rounding differs in the last digits.
    ok = value < 1e-9
    failed |= not ok
    print(f"{name.ljust(width)}  {value:.2e}  {'ok' if ok else 'DIFFERENT'}")
sys.exit(failed)
