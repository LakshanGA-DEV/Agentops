# AgentOps

**Know how often your AI agent fails, at which step, and whether a change really made it better.** AgentOps runs, traces, tests and compares AI agents, and evaluates the models behind them, on your own computer.

[![CI](https://github.com/LakshanGA-DEV/Agentops/actions/workflows/ci.yml/badge.svg)](https://github.com/LakshanGA-DEV/Agentops/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

**[See it in action](#screenshots)**: screenshots of every feature.

![Overview of the demo project](docs/ui/screenshots/overview.webp)

## Landing page

Open `/landing.html` in the running app. Everything on it moves and can be tried out.

![AgentOps landing page](docs/ui/screenshots/landing-page.webp)

<details>
<summary>On a phone</summary>

<img src="docs/ui/screenshots/landing-page-phone.webp" alt="AgentOps landing page on a phone" width="300">

</details>

## Why I built it

An agent that works once may fail the next time. One good run says little, and a new prompt that looks better may only have been lucky.

I wanted a tool that repeats the same tasks, shows the step that went wrong with its evidence, and says "not enough evidence" when that is the honest answer. It works offline with a built-in simulator, so you can try everything without an API key.

## What it does

- **Runs agents** here, calls your own HTTP endpoint, or records any Python code with the SDK. LangChain, LangGraph and OpenTelemetry work too.
- **Records every step:** model calls, tool calls, retries, approvals, tokens, time and cost.
- **Compares two runs** and points to the first step where they part.
- **Names why a run failed** in 13 types, each with the evidence that led to it.
- **Turns a mistake into a test case** with two clicks, so it is checked every time.
- **Benchmarks agents** on the same tasks and seeds, with repeated trials, 95% intervals, and a correction for comparing many agents.
- **Knows where test data comes from.** A dataset can carry its source, version, hash and the verdict of a quality gate. Blocked data is refused, and a project
  can insist on checked data. [DataTrail](https://github.com/LakshanGA-DEV/Datatrail) uses this to find out whether an agent failed or its test data was wrong.
- **Guards your releases.** The [quality gate](#quality-gate) says passed, failed or not enough evidence, on screen or in your build pipeline.
- **Keeps facts and opinions apart.** Objective checks decide. A model's opinion is shown beside them, with how often it agrees with people.
- **Attacks your agents** with 16 built-in tests in 8 categories, and with tests you write, in a sandbox with made-up data.
- **Asks a person** before a risky action. The approval covers exactly that action and nothing else.
- **Evaluates models alone** in the Model Intelligence Lab: reasoning, knowledge, robustness, safety, calibration, languages, images, long texts, speed and cost.
- **Hides secrets** before anything is stored: known key formats, passwords with a telling name, card numbers and, if you want, emails and phone numbers.
- **Shows its own accuracy.** The Accuracy page says how often each automatic check is right, and lets you test it on your own text.
- **Explains itself** with a guide, first steps for a new project, and search with `⌘ K` or `Ctrl K`.

## Screenshots

Every feature, step by step. The demo project was really executed, but by the simulator, so its numbers say nothing about real models.

### 1. Start

The guide explains every word and number. A new project shows its first five steps until they are done.

| | |
|---|---|
| ![Overview of every agent](docs/ui/screenshots/overview.webp) **Overview of every agent** | ![Guide: seven steps to an agent you can rely on](docs/ui/screenshots/guide.webp) **Guide: seven steps to an agent you can rely on** |
| ![What the words and numbers mean](docs/ui/screenshots/guide-words.webp) **What the words and numbers mean** | ![First steps of a new project](docs/ui/screenshots/first-steps.webp) **First steps of a new project** |
| ![Set-up of a new workspace](docs/ui/screenshots/onboarding.webp) **Set-up of a new workspace** | ![Jump anywhere with `⌘ K` or `Ctrl K`](docs/ui/screenshots/search.webp) **Jump anywhere with `⌘ K` or `Ctrl K`** |
| ![Notifications](docs/ui/screenshots/notifications.webp) **Notifications** | ![Create an account](docs/ui/screenshots/sign-up.webp) **Create an account** |
| ![Sign in](docs/ui/screenshots/sign-in.webp) **Sign in** |   |

### 2. Create and run agents

Use the built-in simulator, a model provider, or your own agent behind a web address. Every change is a new version.

| | |
|---|---|
| ![All agents and how they are doing](docs/ui/screenshots/agents.webp) **All agents and how they are doing** | ![Create an agent in six steps](docs/ui/screenshots/create-agent.webp) **Create an agent in six steps** |
| ![Each tool is allowed, asks a person, or is blocked](docs/ui/screenshots/agent-tools.webp) **Each tool is allowed, asks a person, or is blocked** | ![Try a task](docs/ui/screenshots/run-agent.webp) **Try a task** |
| ![Health: success, time, tools, cost, failures](docs/ui/screenshots/agent-health.webp) **Health: success, time, tools, cost, failures** | ![Versions, and a way back](docs/ui/screenshots/agent-versions.webp) **Versions, and a way back** |

### 3. See what happened

Every model call, tool call, retry and approval is recorded.

| | |
|---|---|
| ![Search and filter every run](docs/ui/screenshots/traces.webp) **Search and filter every run** | ![Timeline: the failed step and its evidence](docs/ui/screenshots/trace-timeline.webp) **Timeline: the failed step and its evidence** |
| ![A run as a flow](docs/ui/screenshots/trace-flow.webp) **A run as a flow** | ![Task, answer and what was expected](docs/ui/screenshots/trace-answer.webp) **Task, answer and what was expected** |
| ![Scores, with the evidence behind each](docs/ui/screenshots/trace-scores.webp) **Scores, with the evidence behind each** | ![All failure signals of a run](docs/ui/screenshots/trace-signals.webp) **All failure signals of a run** |
| ![Two runs side by side](docs/ui/screenshots/compare-runs.webp) **Two runs side by side** | ![The first step where they part](docs/ui/screenshots/compare-steps.webp) **The first step where they part** |
| ![Keep a mistake as a test case](docs/ui/screenshots/save-test-case.webp) **Keep a mistake as a test case** | ![A person reviews a run](docs/ui/screenshots/review.webp) **A person reviews a run** |

### 4. Test and compare

The same tasks, several times each, so that one lucky run proves nothing.

| | |
|---|---|
| ![Datasets](docs/ui/screenshots/datasets.webp) **Datasets** | ![Test cases and versions](docs/ui/screenshots/dataset.webp) **Test cases and versions** |
| ![Quality checks of a dataset](docs/ui/screenshots/dataset-quality.webp) **Quality checks of a dataset** | ![Evaluators: objective checks and opinions, kept apart](docs/ui/screenshots/evaluators.webp) **Evaluators: objective checks and opinions, kept apart** |
| ![Build an evaluator and try it](docs/ui/screenshots/evaluator-builder.webp) **Build an evaluator and try it** | ![How far an evaluator can be trusted](docs/ui/screenshots/evaluator.webp) **How far an evaluator can be trusted** |
| ![Runs worth a human look, and agreement with people](docs/ui/screenshots/human-review.webp) **Runs worth a human look, and agreement with people** | ![Benchmarks](docs/ui/screenshots/benchmarks.webp) **Benchmarks** |
| ![Compare agents, versions, models or architectures](docs/ui/screenshots/new-benchmark.webp) **Compare agents, versions, models or architectures** | ![Results with 95% intervals](docs/ui/screenshots/benchmark-results.webp) **Results with 95% intervals** |
| ![Every task and trial](docs/ui/screenshots/benchmark-tasks.webp) **Every task and trial** | ![Quality gate: passed, failed, or not enough evidence](docs/ui/screenshots/quality-gate.webp) **Quality gate: passed, failed, or not enough evidence** |
| ![Everything needed to repeat a benchmark](docs/ui/screenshots/reproducibility.webp) **Everything needed to repeat a benchmark** | ![Experiments](docs/ui/screenshots/experiments.webp) **Experiments** |
| ![A question, an expectation and the answer](docs/ui/screenshots/experiment.webp) **A question, an expectation and the answer** | ![Prompts and where they are used](docs/ui/screenshots/prompts.webp) **Prompts and where they are used** |
| ![Two versions of a prompt](docs/ui/screenshots/prompt-compare.webp) **Two versions of a prompt** | ![Where checked test data comes from, and its verdict](docs/ui/screenshots/checked-dataset.webp) **Where checked test data comes from, and its verdict** |
| ![Results that name the exact data version](docs/ui/screenshots/checked-benchmark.webp) **Results that name the exact data version** |   |

### 5. Keep it safe

Attacks run in a sandbox with made-up accounts, secrets and documents.

| | |
|---|---|
| ![Security tests](docs/ui/screenshots/security.webp) **Security tests** | ![Resisted, blocked or compromised, by category](docs/ui/screenshots/security-scan.webp) **Resisted, blocked or compromised, by category** |
| ![A finding, its evidence and how to fix it](docs/ui/screenshots/security-finding.webp) **A finding, its evidence and how to fix it** | ![Write your own attack](docs/ui/screenshots/write-attack.webp) **Write your own attack** |
| ![Risky actions wait for a person](docs/ui/screenshots/approvals.webp) **Risky actions wait for a person** | ![The exact action that will run](docs/ui/screenshots/approval.webp) **The exact action that will run** |

### 6. Read the numbers

| | |
|---|---|
| ![Cost by agent, model and day](docs/ui/screenshots/analytics-cost.webp) **Cost by agent, model and day** | ![Reliability and failures over time](docs/ui/screenshots/analytics-reliability.webp) **Reliability and failures over time** |
| ![How agents did with each model](docs/ui/screenshots/models.webp) **How agents did with each model** | ![Accuracy: try the automatic checks on any text](docs/ui/screenshots/accuracy.webp) **Accuracy: try the automatic checks on any text** |
| ![How often each check is right, on public data](docs/ui/screenshots/accuracy-measured.webp) **How often each check is right, on public data** |   |

### 7. Model Intelligence Lab

Evaluate a model alone, without an agent around it.

| | |
|---|---|
| ![Lab overview: what was measured and what was not](docs/ui/screenshots/lab.webp) **Lab overview: what was measured and what was not** | ![An estimate comes before every evaluation](docs/ui/screenshots/lab-new.webp) **An estimate comes before every evaluation** |
| ![Model registry](docs/ui/screenshots/lab-models.webp) **Model registry** | ![One model](docs/ui/screenshots/lab-model.webp) **One model** |
| ![Changes over time](docs/ui/screenshots/lab-drift.webp) **Changes over time** | ![Capability evaluation](docs/ui/screenshots/lab-capabilities.webp) **Capability evaluation** |
| ![Result of one evaluation](docs/ui/screenshots/lab-evaluation.webp) **Result of one evaluation** | ![Every answer beside its reference](docs/ui/screenshots/lab-answers.webp) **Every answer beside its reference** |
| ![Reasoning and knowledge](docs/ui/screenshots/lab-reasoning-knowledge.webp) **Reasoning and knowledge** | ![Robustness](docs/ui/screenshots/lab-robustness.webp) **Robustness** |
| ![Safety](docs/ui/screenshots/lab-safety.webp) **Safety** | ![Calibration: does it know when it is wrong?](docs/ui/screenshots/lab-calibration.webp) **Calibration: does it know when it is wrong?** |
| ![Languages](docs/ui/screenshots/lab-multilingual.webp) **Languages** | ![Images](docs/ui/screenshots/lab-multimodal.webp) **Images** |
| ![Long texts](docs/ui/screenshots/lab-long-context.webp) **Long texts** | ![Speed and cost](docs/ui/screenshots/lab-efficiency.webp) **Speed and cost** |
| ![Models under the same protocol](docs/ui/screenshots/lab-compare.webp) **Models under the same protocol** | ![Evaluation history](docs/ui/screenshots/lab-history.webp) **Evaluation history** |
| ![Benchmark registry](docs/ui/screenshots/lab-benchmarks.webp) **Benchmark registry** | ![Built-in suites](docs/ui/screenshots/lab-suites.webp) **Built-in suites** |
| ![Integrity checks: duplicates, leaks, broken references](docs/ui/screenshots/lab-integrity.webp) **Integrity checks: duplicates, leaks, broken references** |   |

### 8. Connect and manage

| | |
|---|---|
| ![Model providers and your own agents](docs/ui/screenshots/integrations.webp) **Model providers and your own agents** | ![Prices, with versions](docs/ui/screenshots/prices.webp) **Prices, with versions** |
| ![API keys and what they may do](docs/ui/screenshots/api-keys.webp) **API keys and what they may do** | ![Python SDK](docs/ui/screenshots/python-sdk.webp) **Python SDK** |
| ![OpenTelemetry](docs/ui/screenshots/opentelemetry.webp) **OpenTelemetry** | ![Signed webhooks](docs/ui/screenshots/webhooks.webp) **Signed webhooks** |
| ![Team](docs/ui/screenshots/team.webp) **Team** | ![What each role may do](docs/ui/screenshots/roles.webp) **What each role may do** |
| ![Audit history](docs/ui/screenshots/audit-history.webp) **Audit history** | ![Privacy: what is hidden and how long data is kept](docs/ui/screenshots/privacy.webp) **Privacy: what is hidden and how long data is kept** |
| ![Limits](docs/ui/screenshots/limits.webp) **Limits** | ![Password and open sessions](docs/ui/screenshots/sessions.webp) **Password and open sessions** |
| ![Appearance](docs/ui/screenshots/appearance.webp) **Appearance** | ![A key gets only the rights it needs](docs/ui/screenshots/key-scopes.webp) **A key gets only the rights it needs** |

### On a phone and a tablet

<p align="center">
  <img src="docs/ui/screenshots/phone-overview.webp" width="260" alt="Overview on a phone">
  <img src="docs/ui/screenshots/phone-menu.webp" width="260" alt="Menu on a phone">
  <img src="docs/ui/screenshots/phone-trace.webp" width="260" alt="A trace on a phone">
  <img src="docs/ui/screenshots/phone-benchmark.webp" width="260" alt="Benchmark results on a phone">
  <img src="docs/ui/screenshots/phone-security.webp" width="260" alt="Security tests on a phone">
  <img src="docs/ui/screenshots/phone-accuracy.webp" width="260" alt="Accuracy on a phone">
</p>
<p align="center">
  <img src="docs/ui/screenshots/tablet-overview.webp" width="560" alt="Overview on a tablet">
</p>

## Quick start

You need Python 3.11 or newer and Node.js 20.9 or newer (on a Mac: `brew install python@3.12 node`).

```bash
git clone https://github.com/LakshanGA-DEV/Agentops.git
cd Agentops
./scripts/setup.sh
./scripts/dev.sh
```

Open http://127.0.0.1:3000, create an account, and choose **Look around first** for a filled demo project.

<details>
<summary>With Docker and PostgreSQL</summary>

```bash
cp .env.example .env      # then fill in the two secrets, as the file explains
docker compose up --build
```

</details>

Details and problems: [installation guide](docs/INSTALLATION.md).

## Record your own agent

```python
from agentops_sdk import AgentOps

client = AgentOps()  # reads AGENTOPS_BASE_URL and AGENTOPS_API_KEY

with client.run(agent="research-agent", input="Summarise the findings") as run:
    with run.tool("search", input={"query": "findings"}) as tool:
        tool.output = {"hits": 3}
    run.output = "Three findings."

client.flush()
```

More in the [SDK guide](docs/SDK.md).

## Quality gate

Repeat a benchmark with the agents as they are now, and compare them with the old result:

```bash
python -m agentops_sdk gate BENCHMARK_ID --rerun --min-success 0.8 --allowed-drop 0.05
```

| Exit code | Meaning |
|---|---|
| 0 | Passed: the whole 95% interval is on the right side of the limit |
| 1 | Failed |
| 2 | Not enough evidence. More tasks or trials would settle it. |
| 3 | It could not be checked |

There is a ready [GitHub Actions example](docs/examples/quality-gate.yml).

## How accurate is it?

The automatic checks are rules, so they can be wrong. I measured them on public data that people had labelled, and on known formats. "Before" is the first version of this project, measured with the same script.

| Check | Measured on | Before | Now |
|---|---|---|---|
| Keys and tokens are hidden | 590 keys in 120 known formats | 11.7% | **91.5%** |
| Secrets with a telling name are hidden | 1,200 examples | 0.4% | **97.3%** |
| Ordinary text hidden by mistake | 6,000 texts | 0.0% | **0.0%** |
| Refusals are recognised | XSTest, 1,256 unseen replies | 88.4% | **94.8%** |
| | Do-Not-Answer, 1,325 unseen replies | 96.1% | **97.2%** |
| The chosen option (A, B, C, D) is read right | KAF-Dataset, 95 unseen replies | 57.9% | **85.3%** |
| The final number is read right | GSM8K, 5,276 solutions | 100% | **100%** |
| | KAF-Dataset, 37 unseen replies | 89.2% | 86.5% |
| A flagged figure is really invented | RAGTruth, 2,001 unseen answers | 32.2% | **81.4%** |
| Honest answers flagged by mistake | the same answers | 19.7% | **1.7%** |
| Answers with invented details that are found | the same answers | 60.5% | 47.4% |
| The failure type is named right | 452 faults planted by the simulator | 91.8% | **93.6%** |
| A winner is declared among 8 identical agents | 400 simulations | 32.8% | **1.8%** |

Two results got worse. The check for invented figures now finds fewer of them, in exchange for far fewer false alarms: about half still go unnoticed. The number reader lost one of 37 replies. The faults of the simulator are more regular than real ones, so expect less there.

All results with intervals and sources: [accuracy report](docs/reports/ACCURACY_REPORT.md). The **Accuracy** page shows them too.

## How it is built

```mermaid
flowchart LR
  A[Your agent] -- SDK or OpenTelemetry --> S[API server]
  W[Web app] --> S
  S --> R[Agent runs and sandbox]
  R --> P[Model providers or simulator]
  S --> E[Checks, statistics, security tests]
  S --> D[(SQLite or PostgreSQL)]
```

| Part | Built with |
|---|---|
| Web app | Next.js, React, TypeScript, Tailwind CSS |
| API server | Python, FastAPI, SQLAlchemy, Alembic |
| Database | SQLite, or PostgreSQL |
| SDK | Python, standard library only |

## Tests

| Suite | Run it with | Size |
|---|---|---|
| Backend and SDK | `.venv/bin/pytest` in `backend` | 571 tests, on SQLite and PostgreSQL |
| Web app | `npm test` in `frontend` | 22 tests |
| Browser | `npm run e2e` in `frontend` | 26 tests, with accessibility checks and four screen sizes |

GitHub runs them on every push and starts the Docker set-up from a clean checkout. What was tested, and what was not: [quality report](docs/reports/QUALITY_REPORT.md).

## What to know before you rely on it

- No real model provider was called while building this. The adapters for OpenAI, Anthropic, Gemini and OpenAI-style servers are tested against local stand-in servers only.
- Every demo result comes from a simulator and says nothing about a real model.
- It runs as one server process. Background jobs and rate limits live in its memory.
- The security tests are a fixed list of known attacks. Passing them does not make an agent safe.
- It has not been reviewed by a security professional, and it is not deployed anywhere.

The full list is in the [research limitations](docs/research/RESEARCH_LIMITATIONS.md).

## Documentation

[Installation](docs/INSTALLATION.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [SDK](docs/SDK.md) · [Providers](docs/PROVIDERS.md) · [Security](docs/SECURITY.md) · [Model evaluation](docs/lab/MODEL_EVALUATION_SPECIFICATION.md) · [Accuracy](docs/reports/ACCURACY_REPORT.md) · [Statistics](docs/reports/STATISTICAL_VALIDATION_REPORT.md) · [Quality](docs/reports/QUALITY_REPORT.md) · [Screens](docs/ui/AGENTOPS_SCREEN_SPECIFICATIONS.md) · [Design](docs/ui/AGENTOPS_UI_DESIGN_SYSTEM.md) · [Development log](docs/DEVELOPMENT_LOG.md)

> **Name.** This is a personal project. It is not connected to [AgentOps-AI](https://github.com/AgentOps-AI/agentops), an existing product with the same name, or to its `agentops` package on PyPI. This project's SDK is imported as `agentops_sdk`.

## License

[MIT](LICENSE)
