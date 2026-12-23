# Regression report

**Question:** did the lab and the web app break what existed before?

The test files from commit `d68a59d`, before the lab, were taken from Git unchanged and run against the final code.

```
collected 201 items
tests/test_access.py      28 passed
tests/test_core.py        48 passed
tests/test_evaluators.py  43 passed
tests/test_providers.py   20 passed
tests/test_runs.py        25 passed
tests/test_telemetry.py   15 passed
tests/test_workflows.py   22 passed
201 passed in 118.56s
```

23 December 2026, SQLite, Python 3.12.3.

No test was deleted or weakened. Two kinds of change were made:

- One helper in `test_workflows.py` was reformatted. Its meaning is the same, and the original also passes.
- In `test_metrics.py`, which belongs to the new work, the expected method for few tasks changed together with the method. The [statistical report](STATISTICAL_VALIDATION_REPORT.md) explains why.
