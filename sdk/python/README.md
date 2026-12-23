# AgentOps Python SDK

Reports runs from your own agent to a self-hosted AgentOps server. It uses only the Python standard library.

> This SDK belongs to this repository. It is **not** the `agentops` package on PyPI, which is a separate product by
> AgentOps-AI. That is why the import name here is `agentops_sdk`.

```bash
pip install -e sdk/python
```

```python
from agentops_sdk import AgentOps

client = AgentOps(base_url="http://localhost:8000", api_key="aok_...")  # or set the two variables below

with client.run(agent="research-agent", input="Summarise the findings") as run:
    with run.tool("search", input={"query": "findings"}) as tool:
        tool.output = {"hits": 3}
    with run.model(provider="openai", model="your-model", input="...") as call:
        call.output = "Three findings."
        call.usage(input_tokens=812, output_tokens=64)
    run.output = "Three findings."

client.flush()
```

`AGENTOPS_BASE_URL` and `AGENTOPS_API_KEY` are used when the arguments are left out.

The full guide is in [docs/SDK.md](../../docs/SDK.md).
