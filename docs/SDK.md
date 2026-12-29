# Python SDK

It reports runs from your own agent. It needs Python 3.10 or newer and nothing else.

```bash
pip install ./sdk/python
export AGENTOPS_BASE_URL=http://127.0.0.1:3000
export AGENTOPS_API_KEY=...        # create one under API and SDK
```

The package on PyPI called `agentops` belongs to another product. Import this one as `agentops_sdk`.

## Record a run

```python
from agentops_sdk import AgentOps

client = AgentOps()

with client.run(agent="research-agent", input="Summarise the findings") as run:
    with run.tool("search", input={"query": "findings"}) as tool:
        tool.output = {"hits": 3}
    with run.model(provider="openai", model="your-model", input="...") as call:
        call.output = "Three findings."
        call.usage(input_tokens=812, output_tokens=64)
    run.event("cache_miss", level="warning", key="findings")
    run.output = "Three findings."

client.flush()
```

An exception inside a block marks that step or run as failed and is raised again. Steps can be nested, and `run.span(name, kind="step")` records anything else.

A whole function can be recorded with a decorator:

```python
@client.trace("summariser")
def summarise(text: str) -> str: ...
```

## Options

| Option | Default | Meaning |
|---|---|---|
| `enabled` | `True` | `False` records nothing |
| `capture_payloads` | `True` | `False` sends only types and sizes of inputs and outputs |
| `redactor` | built in | Your own function that removes private data before anything leaves the process. The built-in one uses the same patterns as the server. |
| `flush_interval` | 1 s | Events are sent in the background |
| `max_queue` | 10,000 | When full, the oldest events are dropped and counted in `client.dropped` |
| `max_retries`, `timeout` | 5, 10 s | For each request |

When the server is down, your agent continues. Recording never raises an error.

## LangChain and LangGraph

```python
from agentops_sdk.integrations.langchain import AgentOpsCallbackHandler

handler = AgentOpsCallbackHandler(client, agent="support-graph")
graph.invoke({"messages": [...]}, config={"callbacks": [handler]})
client.flush()
```

Tested with langchain-core 1.9.6 and langgraph 1.3.6 and a fake chat model.

## Ask a person before acting

The API key needs the `approvals` scope.

```python
from agentops_sdk import ApprovalDenied

try:
    client.require_approval("transfer_funds", {"amount": 250, "to": "ACC-104"}, category="financial", risk="high")
    transfer(250, "ACC-104")
except ApprovalDenied as reason:
    print("Not allowed:", reason)
```

This waits for the answer (one hour by default). A rejection, a timeout, a missing key or an unreachable server all raise `ApprovalDenied`. Without a clear yes, nothing runs.

## Quality gate

The package also has a command for a build pipeline. The API key needs the `read` scope, and `run` for `--rerun`.

```bash
python -m agentops_sdk gate BENCHMARK_ID --min-success 0.8                  # check stored results
python -m agentops_sdk gate BENCHMARK_ID --rerun --allowed-drop 0.05       # repeat with the current agents, then compare
```

| Option | Meaning |
|---|---|
| `--min-success 0.8` | Lowest accepted success rate |
| `--max-error-rate 0.05` | Largest accepted share of runs that end in an error |
| `--max-p95-ms 5000` | Longest accepted P95 of the run time |
| `--max-cost 0.01` | Highest accepted average cost of one run, in US dollars |
| `--baseline ID`, `--allowed-drop 0.05` | Must not be clearly worse than another benchmark of the same dataset version |
| `--configuration LABEL` | Check one agent only |
| `--allow-unsure` | End with 0 when the evidence is not enough |
| `--timeout 1800`, `--json` | Longest wait in seconds, machine-readable output |

It ends with 0 for a pass, 1 for a fail, 2 when the evidence is not enough, and 3 when it could not check. The **Quality gate** tab of a benchmark shows the command with your limits filled in. A complete workflow for GitHub: [quality-gate.yml](examples/quality-gate.yml).

## Other languages

Use OpenTelemetry (see [API.md](API.md)), or send events in the format of [event-schema.json](api/event-schema.json).
