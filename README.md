# AgentOps

[![CI](https://github.com/LakshanGA-DEV/Agentops/actions/workflows/ci.yml/badge.svg)](https://github.com/LakshanGA-DEV/Agentops/actions/workflows/ci.yml)

A self-hosted platform to run, trace, evaluate and compare AI agents, and to evaluate the models behind them.

An agent that works once may fail the next time. I wanted a tool that shows how often it fails, at which step, what it costs, and whether a change really made it better or was only luck. AgentOps runs offline with a built-in simulator, so you can try all of it without an API key.

![Overview of the demo project](docs/ui/screenshots/01-overview.webp)

> **Name.** This is a personal project. It is not connected to [AgentOps-AI](https://github.com/AgentOps-AI/agentops), an existing product with the same name, or to its `agentops` package on PyPI. This project's SDK is imported as `agentops_sdk`.

## What it does

| Area | What you can do |
|---|---|
| Agents | Run agents here, call your own HTTP endpoint, or report from any Python code. Every configuration is a version. |
| Traces | See each model call, tool call, retry and approval on a timeline, with inputs, outputs, tokens and errors. |
| Evaluation | Objective checks and model judges, kept visibly apart. Judges are compared with human reviews. |
| Benchmarks | Same tasks, same seeds, repeated trials, paired comparison with 95% intervals. |
| Reliability | 13 failure types, each with the evidence that led to it. |
| Security | 16 attacks in 8 categories, run in a sandbox with made-up data. |
| Approvals | Risky actions wait for a person, who approves exactly the payload that will run. |
| Model Intelligence Lab | Evaluate a model alone: reasoning, knowledge, robustness, safety, calibration, languages, images, long text, speed and cost. |
| Research | Experiments with a hypothesis, stored settings, and reports as Markdown, JSON or CSV. |

![A failed run](docs/ui/screenshots/05-trace.webp)
![The Model Intelligence Lab](docs/ui/screenshots/15-model-lab.webp)

More pictures are in [docs/ui/screenshots](docs/ui/screenshots). All figures in them are synthetic.

## Start it

You need Python 3.11 or newer and Node.js 20.9 or newer (on a Mac: `brew install python@3.12 node`).

```bash
git clone https://github.com/LakshanGA-DEV/Agentops.git
cd Agentops
./scripts/setup.sh
./scripts/dev.sh
```

Open http://127.0.0.1:3000, create an account, and choose **Look around first** for a filled demo project.

With Docker, which also starts PostgreSQL:

```bash
cp .env.example .env      # then fill in the two secrets, as the file explains
docker compose up --build
```

Details and problems: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Report from your own agent

```python
from agentops_sdk import AgentOps

client = AgentOps()  # reads AGENTOPS_BASE_URL and AGENTOPS_API_KEY

with client.run(agent="research-agent", input="Summarise the findings") as run:
    with run.tool("search", input={"query": "findings"}) as tool:
        tool.output = {"hits": 3}
    run.output = "Three findings."

client.flush()
```

LangChain, LangGraph and OpenTelemetry work too: [docs/SDK.md](docs/SDK.md).

## How it is built

FastAPI, SQLAlchemy and Alembic on SQLite or PostgreSQL. Next.js, React, TypeScript and Tailwind for the web app. The SDK uses only the Python standard library. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
backend/    API, execution engine, evaluators, statistics, Model Intelligence Lab
frontend/   web app
sdk/        Python SDK
scripts/    set-up, checks and measurements
docs/       guides, research and reports
```

## Tests

```bash
cd backend && .venv/bin/pytest          # 321 tests
cd frontend && npm test                 # 22 unit tests
cd frontend && npm run e2e              # 20 browser tests, needs: npx playwright install chromium
```

Every push also runs them on GitHub, on SQLite and PostgreSQL, and starts the Docker set-up from a clean checkout. What was tested, how, and what was not: [docs/reports/QUALITY_REPORT.md](docs/reports/QUALITY_REPORT.md).

## What to know before you rely on it

- No real model provider was called while building this. The adapters for OpenAI, Anthropic, Gemini and OpenAI-style servers are tested against local stand-in servers only.
- Every demo result comes from a simulator and says nothing about a real model.
- It runs as one server process. Background jobs and rate limits live in its memory.
- The security suite is a fixed list of known attacks. Passing it does not make an agent safe.
- It has not been reviewed by a security professional, and it is not deployed anywhere.

The full list is in the [quality report](docs/reports/QUALITY_REPORT.md) and in [research limitations](docs/research/RESEARCH_LIMITATIONS.md).

## How it was made

I set the goal, wrote the specifications and chose the design. The code, tests and documents were written with heavy help from an AI assistant (Claude), working from my specifications. The commit history and [development log](docs/DEVELOPMENT_LOG.md) show how it went, including the mistakes that testing found.

## Licence

[MIT](LICENSE)
