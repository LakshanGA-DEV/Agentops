# Research directions

For each direction: what exists, what is still open, and how AgentOps could test it. None of these studies has been done with real models. "Open" is a judgement from abstracts read in December 2026, and a full search has to come before any claim of novelty.

| | Direction | Known work | Its limits | A question that data can answer |
|---|---|---|---|---|
| A | Repeated trials | [Randomness in Agentic Evals](https://arxiv.org/abs/2602.07150), τ-bench | Mostly coding and support tasks, few models | How many trials does a comparison need before its order is stable? |
| B | Judge reliability | [Coin Flip Judge](https://arxiv.org/abs/2606.13685), [Pinned and Still Unstable](https://arxiv.org/abs/2609.33044) | Judges of single answers, rarely of agent traces | Do judges agree with people less often on whole traces than on final answers? |
| C | Failure origin | [Who and When](https://arxiv.org/abs/2505.00212), [AgentRx](https://arxiv.org/abs/2602.02475) | Labels are costly and partly subjective | How often do simple rules on a trace find the step that people mark? |
| D | Early warning | [When Evidence is Sparse](https://arxiv.org/abs/2606.05414) | False alarms stop runs that would have succeeded | How many tokens does stopping early save at a fixed rate of false alarms? |
| E | Prompt injection | [InjecAgent](https://arxiv.org/abs/2403.02691), [Ignored, Not Refused](https://arxiv.org/abs/2610.23254) | A low attack rate has several causes | Does a permission rule help more than a warning in the prompt? |
| F | Approvals | [Evaluation-Execution Gap](https://arxiv.org/abs/2610.27480) | Little data on people | Do people notice a changed payload, and how long do they need? |
| G | Cost and quality | [Inflation-Aware Routing](https://arxiv.org/abs/2608.13571), [Orchestration](https://arxiv.org/abs/2608.00685) | Prices change, so results age | Which set-up is cheapest per successful task, with retries counted? |
| H | Calibration | [ConfidenceBench](https://arxiv.org/abs/2607.20526) | Questions with one right answer | Is stated confidence useful for deciding when an agent should ask a person? |

## How each could be tested

| | Compared | Baseline | Measured | What could mislead |
|---|---|---|---|---|
| A | 1, 3, 5, 10 and 20 trials | Order from 20 trials | Share of wrong orders | The baseline has noise too. Provider load changes over time. |
| B | Judge on answer, judge on trace | Two people, with adjudication | Cohen's kappa, repeat agreement | People may share the judge's bias. Long traces get cut. |
| C | Rules, model judge | Steps marked by people | Exact and near matches | Several steps can be "the" cause |
| D | Stop rules | Never stopping | Tokens saved, successes lost | The rule was tuned on the same tasks |
| E | No defence, prompt warning, permission rule | No defence | Compromised, blocked, resisted, task success | Known attacks only. A defence can also break normal tasks. |
| F | Whole payload, difference view | Whole payload | Changes noticed, time | People behave differently in a study |
| G | Models and architectures | One cheap model, one call | Cost per success, intervals | Hidden caching, uneven tuning effort |
| H | Thresholds for asking a person | Never asking | Errors avoided per question asked | Confidence depends on how it is requested |

## First choice

Direction **A**. It needs no human labels, it is cheap to start, the tool already stores everything it needs, and a null result would also be useful. Protocol and a simulated pilot: [EXPERIMENTAL_PROTOCOL.md](EXPERIMENTAL_PROTOCOL.md).

The question is close to published work, so a study would be a replication with other tasks and models, not a new idea. We make no statement about where it could be published.
