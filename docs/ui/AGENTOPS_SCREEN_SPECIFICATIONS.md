# Screens

State: **V** built, and opened by an automatic browser test in four sizes and with an accessibility check.

## Main screens

| # | Screen | Address | Main content | State |
|---|---|---|---|---|
| 1 | Overview | `/overview` | Planet with agents, six figures, latest runs, trends, failures | V |
| 2 | Agent registry | `/agents` | List or cards, search, state | V |
| 3 | Agent health | `/agents/[id]` | Health, configuration, versions, manage | V |
| 4 | Trace explorer | `/traces` | Filters, search, sorting | V |
| 5 | Run details | `/traces/[id]` | Timeline, flow, inputs and outputs, evaluations, reviews | V |
| 6 | Evaluation centre | `/evaluations` | Evaluators, failed runs, human review | V |
| 7 | Benchmark lab | `/benchmarks` | Create, watch, compare, export | V |
| 8 | Models in use | `/models` | How agents did with each model | V |
| 9 | Datasets | `/datasets` | Import, edit, versions, quality checks | V |
| 10 | Security tests | `/security` | Scans, findings, remediation | V |
| 11 | Analytics | `/analytics` | Cost and reliability | V |
| 12 | Experiments | `/experiments` | Plan, results, report | V |
| 13 | Approvals | `/approvals` | Payload, decision, history | V |
| 14 | Integrations | `/integrations` | Providers, own agents, prices | V |
| 15 | Settings | `/settings` | Six sections | V |

## The ten extra screens

| # | Screen | Address | Picture |
|---|---|---|---|
| 01 | Onboarding | `/onboarding` | [14](screenshots/14-onboarding.webp) |
| 02 | Agent health profile | `/agents/[id]` | [03](screenshots/03-agent-health.webp) |
| 03 | Create and configure an agent | `/agents/new` | [04](screenshots/04-create-agent.webp) |
| 04 | Trace investigation | `/traces/[id]` | [05](screenshots/05-trace.webp) |
| 05 | Integration centre | `/integrations` | [09](screenshots/09-integrations.webp) |
| 06 | API and SDK | `/developer` | [10](screenshots/10-api-and-sdk.webp) |
| 07 | Evaluator builder | `/evaluations/new` | [06](screenshots/06-evaluator-builder.webp) |
| 08 | Prompts | `/prompts` | [11](screenshots/11-prompts.webp) |
| 09 | Team and access | `/team` | [12](screenshots/12-team.webp) |
| 10 | Platform settings | `/settings` | [13](screenshots/13-settings.webp) |

Onboarding has eight steps: welcome, workspace with organisation, project, provider, agent, dataset, benchmark, done. It continues after a reload.

## Model Intelligence Lab

`/lab` with the overview, registry, capability evaluation, reasoning and knowledge, robustness, safety, calibration, multilingual, multimodal, long context, efficiency, comparison, history and the benchmark registry. Pictures: [overview](screenshots/15-model-lab.webp), [evaluation](screenshots/16-model-evaluation.webp), [calibration](screenshots/17-calibration.webp), [integrity](screenshots/18-integrity.webp), [estimate](screenshots/20-estimate.webp).

The multimodal page is empty in the demo, because the simulator does not accept images.

## States

Every screen has a loading state, an empty state that says what to do next, an error with a retry button, and a view for people who may not make changes.
