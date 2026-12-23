# Metric validation

The metrics in `backend/agentops_server/lab/metrics.py` are written in plain Python, so that the server needs no scientific packages. Here they are compared with independent libraries on random inputs, including ties and missing classes.

**Command**

```bash
uv run --no-project --python backend/.venv/bin/python --with scikit-learn --with scipy --with statsmodels \
  --with sacrebleu --with numpy --with-editable ./backend python scripts/verify_metrics.py
```

**Result**, 23 December 2026, Python 3.12.3 on Linux. 21 of 21 agree, up to rounding. The same command runs on every push.

```
Metric                      Largest difference
Brier score                 8.33e-17  ok
Cohen's kappa               3.33e-16  ok
ECE                         8.33e-17  ok
Holm adjustment             0.00e+00  ok
MAE                         6.66e-16  ok
MSE                         1.78e-15  ok
PR-AUC (average precision)  4.44e-16  ok
R squared                   2.22e-16  ok
RMSE                        4.44e-16  ok
ROC-AUC                     2.22e-16  ok
Wilson interval             2.22e-16  ok
accuracy                    0.00e+00  ok
chrF                        1.67e-16  ok
confusion matrix            0.00e+00  ok
macro F1                    2.22e-16  ok
micro F1                    0.00e+00  ok
paired sign-flip p-value    0.00e+00  ok
per-class F1                0.00e+00  ok
per-class precision         0.00e+00  ok
per-class recall            0.00e+00  ok
percentiles                 1.78e-15  ok
```

| Metric | Compared with |
|---|---|
| accuracy, precision, recall, F1, confusion matrix, ROC-AUC, PR-AUC, MAE, MSE, RMSE, R squared, Brier score, Cohen's kappa | scikit-learn |
| paired sign-flip test | SciPy |
| Wilson interval, Holm adjustment | statsmodels |
| chrF | sacreBLEU |
| ECE, percentiles | NumPy |

## Notes on use

- **ECE** depends on the number of bins, so the bins are shown with it. The Brier score does not have this weakness and stands beside it.
- **PR-AUC** is average precision, not an area by straight lines.
- **Macro F1** leaves out classes without any example and says so.
- **pass@k** is the unbiased estimator from the HumanEval paper. It needs at least k programs for each task.
- **chrF** compares characters with one reference. It does not prove that the meaning is right.

16 further tests in `backend/tests/test_metrics.py` use values worked out by hand and properties that must always hold.
