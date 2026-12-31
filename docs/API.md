# API

The complete description of all 162 operations is generated from the code: [`api/openapi.json`](api/openapi.json). A running server shows it at `/api/docs`. The SDK's event format is in [`api/event-schema.json`](api/event-schema.json). CI fails when either file is out of date.

All paths start with `/api/v1`.

## Sign in

| Client | How |
|---|---|
| Browser or script for a person | `POST /auth/login`, then send the cookie. Add `X-AgentOps-CSRF: 1` to every request that is not a GET. |
| An agent | `Authorization: Bearer <API key>`. Works only for the routes below. |

```bash
curl -c jar -H 'X-AgentOps-CSRF: 1' -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"..."}' http://127.0.0.1:3000/api/v1/auth/login
curl -b jar http://127.0.0.1:3000/api/v1/auth/me
```

## Errors

```json
{"error": {"code": "conflict", "message": "'Support' is already in the project", "details": null}}
```

| Status | Meaning |
|---|---|
| 400, 422 | The request is not valid. `details` lists the fields. |
| 401 | Not signed in, or the key is unknown or revoked |
| 403 | Your role does not allow this |
| 404 | It does not exist, or you have no access to it |
| 409 | It conflicts with something. `authorization_required` means that an evaluation needs a go-ahead. |
| 429 | Too many requests in one minute. Wait, then try again. |

## Routes for agents

| Route | Key scope | Purpose |
|---|---|---|
| `POST /ingest/events` | `ingest` | Up to 1,000 events in one request |
| `POST /otlp/v1/traces` | `ingest` | OpenTelemetry traces, JSON or Protobuf |
| `GET /ingest/runs/{id}` | `read` | The state of a run that you sent |
| `POST /agent/approvals`, `GET /agent/approvals/{id}` | `approvals` | Ask a person, and read the answer |
| `GET /ci/benchmarks/{id}` | `read` | State of a benchmark |
| `POST /ci/benchmarks/{id}/gate` | `read` | Check a benchmark against limits. Nothing is stored. |
| `POST /ci/benchmarks/{id}/run` | `run` | Repeat a benchmark with the agents as they are now. This can cost money when they use a paid model. |
| `PUT /ci/agents` | `agents` | Connect an agent that answers over HTTP. The same name gets a new version when its address changed. |
| `POST /ci/benchmarks/{id}/cancel` | `run` | Stop a benchmark. Answers that came in are kept. |
| `POST /ci/benchmarks/{id}/resume` | `run` | Continue one that a restart interrupted. |
| `POST /ci/datasets` | `datasets` | Store cases that were made from a checked dataset version, with its verdict. Blocked data is refused. |
| `PUT /ci/evaluators` | `datasets` | The evaluator with this name, created when it is new. Only the two that compare with the expected answer. |
| `GET /ci/agents` | `read` | Agents that a benchmark can start, without their configuration |
| `POST /ci/benchmarks` | `run` | Start a benchmark on a dataset version. This can cost money as well. |
| `GET /ci/benchmarks/{id}/results`, `GET /ci/benchmarks/{id}/runs` | `read` | Its figures, and every run with the expected and the actual answer |

Every event has its own `event_id`. Sending it again changes nothing, so retrying is safe. Events may arrive out of order.

## Checked data

Another program can check a dataset first and then bring it here with proof:

```json
{"name": "Weather", "cases": [{"key": "r-1", "input": "...", "expected": "rain"}],
 "provenance": {"dataset_id": "library:vega/seattle-weather", "version": "v1", "sha256": "...", "verdict": "WARNING"}}
```

- The provenance is stored with that dataset version and copied into every benchmark that uses it, so a failure leads back to the exact data.
- `BLOCK` is refused, and nothing is stored. A blocked version can never run, whichever way it got in.
- Editing the cases makes a new version without a verdict, because nobody checked the edit.
- **Settings, Limits, Only evaluate on checked data** refuses every version without a verdict. It is off until you turn it on.

## Quality gate

```json
{"min_success": 0.8, "max_latency_p95_ms": 5000, "max_cost_per_run_usd": 0.01, "max_error_rate": 0.05, "baseline_id": "...", "allowed_drop": 0.05}
```

Every field is optional, but one rule is needed. The answer has a `verdict` for each check, each configuration and the whole benchmark:

| Verdict | Meaning |
|---|---|
| `pass` | For success and errors, the whole 95% interval is on the right side of the limit |
| `fail` | It is not, and the evidence is enough to say so |
| `insufficient` | The interval contains the limit. It is never counted as a pass. |

The [command line tool](SDK.md#quality-gate) uses these routes.

## OpenTelemetry

Spans that follow the GenAI conventions become model calls, tool calls or agents. The current attribute names are read, and these older ones: `gen_ai.system`, `gen_ai.usage.prompt_tokens`, `gen_ai.usage.completion_tokens`, `gen_ai.prompt`, `gen_ai.completion`, `llm.provider`, `llm.model_name`, `input.value` and `output.value`. The conventions are still in development, so names may change again. Other spans are kept as plain steps with their attributes.

## Webhooks

Events: `run.failed`, `benchmark.completed`, `security.finding`, `approval.requested`, `approval.decided`. Each delivery has the headers `X-AgentOps-Event`, `X-AgentOps-Timestamp` and `X-AgentOps-Signature`. The signature is `sha256=` and the HMAC-SHA256 of `timestamp + "." + body`. The page **API and SDK, Webhooks** has code to check it. A delivery is tried three times.
