# Existing products

Read on 23 December 2026 from the products' own pages. Prices and features change. "Not found" means that the page we read did not say it, not that the product lacks it.

| Product | What its own page says | Licence and price as read |
|---|---|---|
| [AgentOps](https://github.com/AgentOps-AI/agentops) (AgentOps-AI) | Python SDK to monitor agents, many framework integrations, session replay, cost tracking, self-hosting | MIT for the app and SDK |
| [Langfuse](https://github.com/langfuse/langfuse) | Tracing on OpenTelemetry, prompts, evaluations, datasets, playground. Part of ClickHouse since January 2026 | MIT except the `ee` folders. Cloud: free with 50,000 units, then $29, $199 and $2,499 a month |
| [LangSmith](https://www.langchain.com/pricing) | Tracing, evaluation, prompt tools, deployment. Experiments can [repeat each example](https://docs.langchain.com/langsmith/repetition) | Free with 5,000 traces, then $39 per seat. Traces are kept 14 days, or 180 for an extra charge |
| [Phoenix](https://github.com/Arize-ai/phoenix) (Arize) | Tracing on OpenTelemetry, evaluators, datasets, experiments, prompts, tests with pytest and Vitest | Elastic License 2.0, free to self-host |
| [Braintrust](https://www.braintrust.dev/pricing) | Traces, evaluations, experiments, scorers | Free, then $249 a month, or a custom plan |
| [W&B Weave](https://docs.wandb.ai/weave) | Tracing, evaluation and comparison for language model apps. The documentation now sits with CoreWeave and names CoreWeave Agent Lens as its successor | Not checked |
| [MLflow](https://mlflow.org) | Tracing, evaluation, prompts and an AI gateway, compatible with OpenTelemetry | Open source, Linux Foundation |

## What this means for this project

These products are mature, and tracing, evaluation, datasets, prompts and cost tracking are standard among them. AgentOps does not do any of these for the first time. Repeated trials are not new either.

What this project puts together in one self-hosted program:

- a full offline path with a simulator, for learning and for testing the tool itself
- intervals over tasks, paired comparison, and a verdict of "not enough evidence" as the normal output
- a check of the evaluators themselves
- model evaluation next to agent evaluation, kept separate

We did not test the other products side by side, so this is no claim to be better.

## Name

`agentops` is taken by an established product. If this project is ever released more widely, it should get another name.
