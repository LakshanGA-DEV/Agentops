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
| 01 | Onboarding | `/onboarding` | [picture](screenshots/onboarding.webp) |
| 02 | Agent health profile | `/agents/[id]` | [picture](screenshots/agent-health.webp) |
| 03 | Create and configure an agent | `/agents/new` | [picture](screenshots/create-agent.webp) |
| 04 | Trace investigation | `/traces/[id]` | [picture](screenshots/trace-timeline.webp) |
| 05 | Integration centre | `/integrations` | [picture](screenshots/integrations.webp) |
| 06 | API and SDK | `/developer` | [picture](screenshots/python-sdk.webp) |
| 07 | Evaluator builder | `/evaluations/new` | [picture](screenshots/evaluator-builder.webp) |
| 08 | Prompts | `/prompts` | [picture](screenshots/prompts.webp) |
| 09 | Team and access | `/team` | [picture](screenshots/team.webp) |
| 10 | Platform settings | `/settings` | [picture](screenshots/privacy.webp) |

Onboarding has eight steps: welcome, workspace with organisation, project, provider, agent, dataset, benchmark, done. It continues after a reload.

## Screens added on 29 December 2026

They use the same colours, fonts and parts as the others. The style sheet was not changed.

| Screen | Address | Main content | Picture |
|---|---|---|---|
| Accuracy | `/accuracy` | How often each automatic check is right, and a place to try it on any text | [picture](screenshots/accuracy.webp) |
| Guide | `/guide` | Seven steps, where to find what, every word and number explained, with a search | [picture](screenshots/guide.webp) |
| Compare two runs | `/traces/compare` | Both runs at a glance, then step by step from where they part | [picture](screenshots/compare-runs.webp) |
| Quality gate | `/benchmarks/[id]?tab=gate` | Limits, a verdict for each agent, and the command for a build pipeline | [picture](screenshots/quality-gate.webp) |
| Save as test case | a dialog on `/traces/[id]` | Dataset, the right answer, category. A wrong answer is never filled in. | [picture](screenshots/save-test-case.webp) |
| First steps | a panel on `/overview` | Five steps of a new project. It disappears when they are done, or when hidden. | [picture](screenshots/first-steps.webp) |

Pictures of every feature are in the [README](../../README.md#screenshots). `scripts/screenshots.mjs` takes them again.

## Model Intelligence Lab

`/lab` with the overview, registry, capability evaluation, reasoning and knowledge, robustness, safety, calibration, multilingual, multimodal, long context, efficiency, comparison, history and the benchmark registry. Pictures: [overview](screenshots/lab.webp), [evaluation](screenshots/lab-evaluation.webp), [calibration](screenshots/lab-calibration.webp), [integrity](screenshots/lab-integrity.webp), [estimate](screenshots/lab-new.webp).

The multimodal page is empty in the demo, because the simulator does not accept images.

## States

Every screen has a loading state, an empty state that says what to do next, an error with a retry button, and a view for people who may not make changes.
