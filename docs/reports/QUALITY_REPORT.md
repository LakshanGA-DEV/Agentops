# Quality report

State of 29 December 2026. Speed was measured on 23 December. Only what was run is reported.

## Tests

| What | Command | Tests | Passed | Failed | Skipped |
|---|---|---|---|---|---|
| Backend and SDK on SQLite | `cd backend && .venv/bin/pytest` | 510 | 510 | 0 | 0 |
| Backend and SDK on PostgreSQL 16 | the same with `AGENTOPS_TEST_DATABASE_URL` | 510 | 510 | 0 | 0 |
| Web app, unit | `cd frontend && npm test` | 22 | 22 | 0 | 0 |
| Web app, browser | `cd frontend && npm run e2e` | 26 | 26 | 0 | 0 |
| Metrics against other libraries | `scripts/verify_metrics.py` | 21 | 21 | 0 | 0 |
| Types and style | mypy, ruff, tsc, ESLint | | no errors | | |
| Known vulnerabilities in packages | `npm audit`, `pip-audit` | | none reported | | |

Run on Linux with 2 cores, and again on GitHub for every push: backend on SQLite and PostgreSQL 17, web app, browser tests, a search for secrets and programs in all commits, and Docker Compose from a clean checkout, where a script signs up, creates the demo project and reads its results.

Set-up was tested from a fresh clone with `uv` and with `pip`, on Linux. **It was not tested on a Mac or on Windows.**

## Accuracy of the automatic checks

Measured with `scripts/measure_accuracy.py` on public data and known formats. The [accuracy report](ACCURACY_REPORT.md) has every number with its interval and source, also for what got worse: the check for invented figures finds 47% of the affected answers (61% before) in exchange for 1.7% false alarms (19.7% before).

## Features

| Area | State |
|---|---|
| Agents, traces, evaluators, benchmarks, failure types, security tests, costs, datasets, approvals, experiments | IMPLEMENTED AND VERIFIED |
| All 15 main screens, 10 extra screens and 14 lab pages | IMPLEMENTED AND VERIFIED, see the [interface report](../ui/AGENTOPS_UI_QA_REPORT.md) |
| Quality gate, on screen and as a command | IMPLEMENTED AND VERIFIED. The example workflow for GitHub was not run against a public server. |
| Two runs side by side, a run as a test case, accuracy page, guide, first steps | IMPLEMENTED AND VERIFIED |
| Model Intelligence Lab | see its [test report](MODEL_EVALUATION_TEST_REPORT.md) |
| SDK, LangChain and LangGraph, OpenTelemetry | IMPLEMENTED AND VERIFIED with a fake chat model and the official exporter |
| OpenAI, Anthropic, Gemini, OpenAI-style servers | IMPLEMENTED BUT NOT VERIFIED with the real services |
| Judge evaluators with a real model | IMPLEMENTED BUT NOT VERIFIED |
| Custom code evaluators and coding tasks | IMPLEMENTED AND VERIFIED on Linux, off by default, not a full sandbox |
| Email, two-factor sign-in, single sign-on, password reset | NOT IMPLEMENTED |
| Several server processes on one database | NOT IMPLEMENTED |
| Integrations with CrewAI, AutoGen and others | NOT IMPLEMENTED. OpenTelemetry may cover them, untested. |

## Speed

`scripts/measure_performance.py --runs 10000`: 10,000 runs with 10 steps each, 220,000 events, then reading back. Client and server shared one machine with 2 cores (Intel Xeon), one server process, synthetic data. Pairs are median and P95 of single requests, one at a time.

| | SQLite | PostgreSQL 16 |
|---|---|---|
| Ingestion, one sender | 3,132 events/s (P95 43.7 ms, longest 148 ms per request) | 1,950 events/s (P95 70.2 ms, longest 162 ms) |
| Ingestion, four senders | 3,210 events/s (P95 475.4 ms, longest 3,403 ms per request) | 2,062 events/s (P95 388.8 ms, longest 868 ms) |
| One trace, 10 steps | 5.2 / 7.9 ms | 8.5 / 10.2 ms |
| One trace, 1,500 steps | 44.1 / 123.1 ms | 47.2 / 110.4 ms |
| List of 50 runs | 6.6 / 10.1 ms | 13.0 / 14.4 ms |
| List of 50 failed runs | 14.2 / 17.3 ms | 10.0 / 10.7 ms |
| Text search in runs | 19.1 / 21.2 ms | 30.2 / 31.1 ms |
| Overview, 30 days | 140.6 / 148.5 ms | 131.4 / 193.5 ms |
| Agent benchmark | 78.2 runs/s, 234.7 evaluations/s | 51.2 runs/s, 153.6 evaluations/s |
| Model evaluation | 573 answers/s | 338 answers/s |
| Server memory: idle, after ingestion, at the end | 116, 158, 164 MB | 123, 152, 158 MB |
| Database file | 109.7 MB | not measured |

The agent benchmark and the model evaluation use the simulator, so they show AgentOps' own overhead. These are single measurements on a small shared machine. They are not a load test, and yours will differ. The overview reads all runs of 30 days and gets slower as they grow.

## Known defects and limits

| | |
|---|---|
| SQLite with several senders | Single requests waited up to 3.4 seconds. No data was lost. |
| Rate limits and jobs | Kept in the memory of one process |
| Failure types | Rules. 94% right on faults planted by the simulator, never compared with human labels |
| Refusal detection | A heuristic based on phrases. 95% to 97% right on unseen replies |
| Invented figures | About half of them go unnoticed |
| ESLint 9 | npm says that it is no longer supported. The Next.js rules in use need it. It is a development tool only. |
| Security | No outside review. See [SECURITY.md](../SECURITY.md#known-gaps). |

## Deployment

Nothing is deployed. The software runs on your own computer.
