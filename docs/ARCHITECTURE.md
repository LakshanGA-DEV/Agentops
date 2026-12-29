# Architecture

One API server, one web app, one database. The reasons for each choice are in [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md).

```mermaid
flowchart LR
  browser[Browser] --> web[Next.js web app]
  web -- "/api/* forwarded" --> api[FastAPI server]
  sdk[Your agent with the SDK] -- "events, API key" --> api
  otel[OpenTelemetry exporter] -- "OTLP/HTTP, API key" --> api
  api --> db[(SQLite or PostgreSQL)]
  api --> jobs[Worker threads in the same process]
  jobs --> db
  jobs -- "HTTPS, checked addresses" --> providers[Model providers and your endpoints]
```

## Backend modules (`backend/agentops_server`)

| Module | Job |
|---|---|
| `api/` | HTTP routes. Each one names the permission it needs. |
| `context.py`, `permissions.py` | Who is asking, for which project, with which role. A stranger gets 404, not 403. |
| `engine/` | Runs agents (`runtime.py`), records steps (`tracing.py`), runs benchmarks, simulated tools (`sandbox.py`) |
| `adapters/` | One class for each provider, behind the same request and response types |
| `evaluation/` | Objective evaluators, judges, code evaluators, and checks of the evaluators themselves |
| `engine/gate.py`, `engine/align.py` | Quality gate, and two runs side by side |
| `readers.py`, `accuracy.json` | The checks on the Accuracy page, and their measured results |
| `evaluation/figures.py`, `lab/reading.py` | Find invented figures, and read options, numbers and refusals in a reply |
| `reliability.py` | Sorts failures into 13 types and names the evidence |
| `security_suite.py` | The 16 built-in attack tests, and tests written by users |
| `stats.py`, `lab/metrics.py` | Intervals, paired comparison, calibration and the other metrics |
| `lab/` | Model Intelligence Lab: suites, scoring, harness, analysis, public benchmark importers |
| `ingest.py`, `events.py` | SDK events and OpenTelemetry spans |
| `redaction.py`, `secret_patterns.py`, `netguard.py`, `security.py` | Removes secrets before storage (the SDK has the same patterns, and a test compares both files), blocks unsafe addresses, passwords, keys and encryption |

## Life of an agent run

1. The API checks the role, stores a `queued` run and returns at once.
2. A worker thread builds the prompt, calls the model, and runs the tools the model asks for. Each tool has a permission: allow, ask a person, or block.
3. An action that needs a person stores the exact payload with its hash and ends the thread. After approval, the run continues from its stored messages. If the payload changed, the approval is not valid.
4. Every step is stored as a span, after redaction.
5. When the run ends, its evaluators score it, failures are sorted, and the cost is computed with the price version of that moment.

If the server stops in the middle, the run is marked `interrupted` at the next start. Benchmarks and model evaluations can then be resumed. Finished work is kept.

## Model evaluation

The harness turns a dataset version, a model profile and settings into a *protocol* with a hash. It estimates requests, tokens and cost, and asks for a go-ahead when the cost is unknown or above the project's limit. It then sends the missing requests, scores each answer, stores it, and checks the limits before the next request. Only evaluations with the same protocol hash are compared.

## Data

38 tables in `models.py`. Versions of agents, datasets, prompts, evaluators and prices are never changed after creation, so an old result always points to what produced it. Migrations are in `backend/migrations`. The second one added the Model Lab and the third one your own security tests, without touching existing rows.

## Limits of this design

- One process. Two servers on one database would not share rate limits or job queues. See ADR-003.
- SQLite allows one writer at a time. In our measurement it was faster than PostgreSQL for one sender. With four senders its total did not grow, and the longest wait was 3.4 seconds against 0.9 seconds with PostgreSQL. Several busy agents at once are a reason to choose PostgreSQL.
