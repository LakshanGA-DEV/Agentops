# Test report: Model Intelligence Lab

23 December 2026. Linux, 2 cores, Python 3.12.3, SQLite and PostgreSQL 16.

| Command (in `backend/`) | Tests | Passed | Failed | Skipped |
|---|---|---|---|---|
| `.venv/bin/pytest tests/test_lab.py tests/test_metrics.py` on SQLite | 120 | 120 | 0 | 0 |
| the same on PostgreSQL 16 | 120 | 120 | 0 | 0 |
| `scripts/verify_metrics.py` | 21 comparisons | 21 | 0 | 0 |

They cover: every suite's references accepted by their own scorer and a wrong answer rejected, the 12 scoring methods, protocol hashes, estimates and the go-ahead token, limits for cost, tokens and requests, retries, cancelling, resuming, verdicts, comparison, drift, coverage, integrity checks, importers for seven public benchmarks, exports, roles and migration.

## Whole path in the browser

`frontend/tests/e2e/demo.spec.ts`: register a model, test the connection, inspect the benchmark and its integrity, estimate, run two models with three trials, read wrong answers next to the reference, export a report, compare models. A second test uses a stand-in server over real HTTP and checks that nothing is sent before a person agrees.

## State of each part

| Part | State |
|---|---|
| Registry, harness, limits, scoring, metrics, statistics, comparison, drift, coverage, integrity, exports | IMPLEMENTED AND VERIFIED |
| Evaluation of a real model | IMPLEMENTED BUT NOT VERIFIED. No provider key was used. |
| Images, token probabilities, streaming | IMPLEMENTED BUT NOT VERIFIED with a real provider. Tested with stand-in servers. |
| Download from Hugging Face | IMPLEMENTED BUT NOT VERIFIED live. The importers were tested with rows in the published format. |
| Multilingual texts | PARTIALLY IMPLEMENTED: no check by native speakers |
| Audio, speech, video | NOT IMPLEMENTED |
| Memory use of a served model | NOT IMPLEMENTED. Only its operator can measure it. |
