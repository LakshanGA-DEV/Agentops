# Audit before the Model Intelligence Lab

23 December 2026, before the extension began.

**The assignment assumed that AgentOps was nearly complete. It was not.** The backend, the SDK and 201 tests existed. Of the web app, only sign-in, the shell and the overview were built. Nothing had been pushed. Docker files, CI and documents were missing. The extension was therefore built together with the rest.

| Part | State then | State now |
|---|---|---|
| Agent execution, SDK, tracing | IMPLEMENTED AND VERIFIED | same |
| Evaluators, benchmarks, experiments | IMPLEMENTED AND VERIFIED | same, plus evaluator validation |
| Security tests, approvals | IMPLEMENTED AND VERIFIED | same |
| Provider adapters | IMPLEMENTED BUT NOT VERIFIED with real providers | same |
| Web app | PARTIALLY IMPLEMENTED: 4 screens | IMPLEMENTED AND VERIFIED |
| Model evaluation | NOT IMPLEMENTED | IMPLEMENTED AND VERIFIED with the simulator and stand-in servers |
| Calibration, drift, benchmark records, integrity checks | NOT IMPLEMENTED | IMPLEMENTED AND VERIFIED |
| Limits for evaluations | PARTIALLY IMPLEMENTED: benchmarks only | IMPLEMENTED AND VERIFIED |
| Docker | NOT IMPLEMENTED | IMPLEMENTED AND VERIFIED on GitHub |

## Defects found in the existing code during the extension

| Defect | State |
|---|---|
| Changing a table on SQLite could delete dependent rows during a migration | Fixed, with a test |
| Wilson interval used a rounded constant | Fixed |
| A benchmark in which every task passed showed an interval of 100% to 100% | Fixed |
| Intervals from very few tasks were far too narrow | Fixed, checked by simulation |
| A link after sign-in could lead to another website by using a tab character | Fixed, with a test |

Nothing was found BROKEN beyond this. BLOCKED BY ENVIRONMENT: real providers (no keys, on purpose) and the live download from Hugging Face.
