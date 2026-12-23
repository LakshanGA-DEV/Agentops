"""Metric formulas against results worked out by hand. These test the implementation, not any AI model."""

from __future__ import annotations

import math

import pytest

from agentops_server import stats
from agentops_server.lab import metrics as m
from agentops_server.pricing import estimate_cost


def test_eight_of_ten_is_eighty_percent():
    truth = ["a"] * 5 + ["b"] * 5
    predicted = ["a"] * 4 + ["b"] + ["b"] * 4 + ["a"]
    assert m.classification(truth, predicted)["accuracy"] == 0.8
    assert m.classification(truth, truth)["accuracy"] == 1.0
    assert m.classification(truth, truth)["macro_f1"] == 1.0


def test_confusion_matrix_precision_recall_f1():
    # cat: 3 right, 1 called dog. dog: 2 right, 1 called cat, 1 called bird. bird: 1 right, 1 invalid.
    truth = ["cat"] * 4 + ["dog"] * 4 + ["bird"] * 2
    predicted = ["cat", "cat", "cat", "dog", "dog", "dog", "cat", "bird", "bird", None]
    r = m.classification(truth, predicted)
    assert r["labels"] == ["bird", "cat", "dog"]
    assert r["confusion"] == [[1, 0, 0], [0, 3, 1], [1, 1, 2]]
    assert r["invalid"] == 1 and r["missing_by_class"] == {"bird": 1}
    assert r["accuracy"] == 6 / 10 and r["accuracy_valid_only"] == 6 / 9
    cat, dog, bird = (r["per_class"][c] for c in ("cat", "dog", "bird"))
    assert (cat["precision"], cat["recall"], cat["f1"]) == (3 / 4, 3 / 4, 3 / 4)
    assert (dog["precision"], dog["recall"]) == (2 / 3, 1 / 2)
    assert dog["f1"] == pytest.approx(4 / 7)
    assert (bird["precision"], bird["recall"], bird["f1"]) == (1 / 2, 1 / 2, 1 / 2)
    assert r["macro_f1"] == pytest.approx((3 / 4 + 4 / 7 + 1 / 2) / 3)
    assert r["micro_precision"] == 6 / 9 and r["micro_recall"] == 6 / 10
    assert r["micro_f1"] == pytest.approx(12 / 19)


def test_undefined_classification_values_are_none_not_zero():
    empty = m.classification([], [])
    assert empty["accuracy"] is None and empty["macro_f1"] is None and empty["micro_f1"] is None
    never = m.classification(["a", "a", "b"], ["a", "a", "a"])
    assert never["per_class"]["b"]["precision"] is None  # never predicted
    assert never["per_class"]["b"]["recall"] == 0
    assert never["macro_f1"] == pytest.approx((0.8 + 0) / 2)
    nothing = m.classification(["a", "b"], [None, None])
    assert nothing["accuracy"] == 0 and nothing["accuracy_valid_only"] is None
    with pytest.raises(ValueError):
        m.classification(["a"], [])


def test_roc_and_pr():
    truth, scores = [True, False, True, False], [0.9, 0.8, 0.7, 0.1]
    assert m.roc_auc(truth, scores) == 3 / 4  # 3 of the 4 positive-negative pairs are in the right order
    assert m.average_precision(truth, scores) == pytest.approx(0.5 * 1 + 0.5 * (2 / 3))
    assert m.roc_auc([True, False], [0.5, 0.5]) == 0.5
    assert m.roc_auc([True, True], [0.1, 0.9]) is None  # one class only
    assert m.average_precision([False], [0.3]) is None


def test_regression():
    r = m.regression([3, -0.5, 2, 7], [2.5, 0.0, 2, 8])
    assert r["mae"] == 0.5 and r["mse"] == 0.375
    assert r["rmse"] == pytest.approx(math.sqrt(0.375))
    assert r["r2"] == pytest.approx(1 - 1.5 / 29.1875)
    assert m.regression([2, 2], [1, 3])["r2"] is None  # a constant truth has no variance to explain
    assert m.regression([], [])["mae"] is None


def test_brier_and_ece():
    confidences, correct = [0.95, 0.95, 0.85, 0.35], [True, False, True, False]
    r = m.calibration(confidences, correct)
    assert r["brier"] == pytest.approx((0.0025 + 0.9025 + 0.0225 + 0.1225) / 4)
    # Bins: (0.9, 1] holds two with accuracy 0.5; (0.8, 0.9] one with 1; (0.3, 0.4] one with 0.
    assert r["ece"] == pytest.approx(2 / 4 * 0.45 + 1 / 4 * 0.15 + 1 / 4 * 0.35)
    assert r["accuracy"] == 0.5 and r["mean_confidence"] == pytest.approx(0.775)


def test_calibration_edges():
    assert m.calibration([1.0, 0.0], [True, False])["ece"] == 0
    assert m.calibration([0.5] * 4, [True, False] * 2) | {"bins": 0} == {
        "n": 4, "missing": 0, "bins": 0, "brier": 0.25, "ece": 0.0, "mean_confidence": 0.5, "accuracy": 0.5, "auroc": 0.5}  # fmt: skip
    bins = m.calibration([0.0, 0.1, 0.3, 0.30001], [True] * 4)["bins"]
    assert [b["count"] for b in bins[:4]] == [2, 0, 1, 1]  # an upper edge belongs to its bin
    absent = m.calibration([None, None], [True, False])
    assert absent["n"] == 0 and absent["missing"] == 2 and absent["brier"] is None and absent["ece"] is None
    partly = m.calibration([0.9, None], [True, False])
    assert partly["n"] == 1 and partly["missing"] == 1  # never filled in
    with pytest.raises(ValueError):
        m.calibration([1.2], [True])


def test_selective_prediction():
    curve = m.selective([0.9, 0.8, 0.8, 0.2, None], [True, True, False, False, True])
    assert [(c["coverage"], c["accuracy"]) for c in curve] == [(0.25, 1.0), (0.75, 2 / 3), (1.0, 0.5)]


def test_pass_at_k_is_the_unbiased_estimator():
    # One of four samples passes: P(at least one of 2) = 1 - C(3,2)/C(4,2) = 1/2.
    assert m.pass_at_k([[True, False, False, False]], 2) == 0.5
    assert m.pass_at_k([[True, False]], 1) == 0.5
    assert m.pass_at_k([[False] * 5], 3) == 0
    assert m.pass_at_k([[True]], 2) is None  # too few samples
    assert m.pass_at_k([], 1) is None


def test_chrf():
    assert m.chrf("the cat", "the cat") == pytest.approx(1)
    assert m.chrf("xyz", "abc") == 0
    # "ab" against "abc": precision 2/2, 1/1, 0; recall 2/3, 1/2, 0. F2 of the averages 2/3 and 7/18.
    p, r = 2 / 3, (2 / 3 + 1 / 2) / 3
    assert m.chrf("ab", "abc") == pytest.approx(5 * p * r / (4 * p + r))
    assert m.chrf("a", "") is None


def test_latency_percentiles():
    r = m.latency([float(v) for v in range(1, 101)])
    assert (r["mean_ms"], r["median_ms"]) == (50.5, 50.5)
    assert r["p90_ms"] == pytest.approx(90.1) and r["p95_ms"] == pytest.approx(95.05)
    assert r["p99_ms"] == pytest.approx(99.01)
    small = m.latency([10.0, 20.0, 30.0])
    assert small["median_ms"] == 20 and small["p99_ms"] is None and "100" in small["p99_note"]
    assert m.latency([])["mean_ms"] is None


def test_cost_with_cached_tokens():
    price = {"input_per_million": 2.0, "output_per_million": 10.0, "cached_input_per_million": 0.5}
    # 600 full-price input, 400 cached, 100 output: 0.0012 + 0.0002 + 0.001
    assert estimate_cost(price, 1000, 100, 400) == pytest.approx(0.0024)
    assert estimate_cost(price, 1000, 100) == pytest.approx(0.003)
    assert estimate_cost({**price, "cached_input_per_million": None}, 1000, 100, 400) == pytest.approx(0.003)
    assert estimate_cost(None, 1000, 100) is None
    assert estimate_cost(price, None, 100) is None


def test_interval_choice():
    single = m.rate_interval([1.0] * 8 + [0.0] * 2, 1)
    assert single["method"] == "Wilson over tasks"
    assert (single["low"], single["high"]) == pytest.approx((0.49016, 0.94332), abs=1e-4)
    repeated = m.rate_interval([1.0, 0.5, 0.0, 1.0, 1.0, 0.5] * 2, 2)
    assert repeated["method"] == "bootstrap over tasks" and repeated["low"] < 4 / 6 < repeated["high"]
    perfect = m.rate_interval([1.0] * 10, 5)  # ten tasks, not fifty observations
    assert perfect["method"] == "Wilson over tasks" and perfect["low"] == pytest.approx(0.7225, abs=1e-3)
    # Resampling three tasks would claim 67% to 100% here. Too few tasks get the wide interval that they deserve.
    few = m.rate_interval([2 / 3, 2 / 3, 1.0], 3)
    assert few["method"] == "Wilson over tasks" and few["low"] < 0.3 and few["high"] < 1.0
    assert m.rate_interval([], 1)["method"] == "none"


def test_sign_flip_and_holm():
    # Five differences of the same size and sign: only all-plus and all-minus are as extreme, 2 / 2^5.
    assert m.sign_flip_p([1, 1, 1, 1, 1]) == 2 / 32
    assert m.sign_flip_p([1, -1]) == 1
    assert m.sign_flip_p([0, 0]) == 1 and m.sign_flip_p([]) is None
    assert m.sign_flip_p([1.0] * 30) < 0.001
    assert m.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert m.holm([]) == []


def test_false_positive_rate_of_the_paired_test():
    """With no true difference, about 5% of comparisons may look significant. More would be a broken test."""
    import random

    rng, hits = random.Random(4), 0
    for _ in range(400):
        d = [(rng.random() < 0.6) - (rng.random() < 0.6) for _ in range(13)]
        hits += m.sign_flip_p(d) < 0.05
    assert hits / 400 < 0.08


def test_wilson_coverage():
    import random

    rng, covered = random.Random(9), 0
    for _ in range(1500):
        low, high = stats.wilson(sum(rng.random() < 0.85 for _ in range(30)), 30)
        covered += low <= 0.85 <= high
    assert covered / 1500 > 0.92
