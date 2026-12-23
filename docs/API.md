# API

The complete description of all 152 operations is generated from the code: [`api/openapi.json`](api/openapi.json). A running server shows it at `/api/docs`. The SDK's event format is in [`api/event-schema.json`](api/event-schema.json). CI fails when either file is out of date.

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

Every event has its own `event_id`. Sending it again changes nothing, so retrying is safe. Events may arrive out of order.

## OpenTelemetry

Spans that follow the GenAI conventions become model calls, tool calls or agents. The current attribute names are read, and these older ones: `gen_ai.system`, `gen_ai.usage.prompt_tokens`, `gen_ai.usage.completion_tokens`, `gen_ai.prompt`, `gen_ai.completion`, `llm.provider`, `llm.model_name`, `input.value` and `output.value`. The conventions are still in development, so names may change again. Other spans are kept as plain steps with their attributes.

## Webhooks

Events: `run.failed`, `benchmark.completed`, `security.finding`, `approval.requested`, `approval.decided`. Each delivery has the headers `X-AgentOps-Event`, `X-AgentOps-Timestamp` and `X-AgentOps-Signature`. The signature is `sha256=` and the HMAC-SHA256 of `timestamp + "." + body`. The page **API and SDK, Webhooks** has code to check it. A delivery is tried three times.
