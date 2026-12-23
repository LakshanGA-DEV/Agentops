# Protocol: how many trials does a comparison need?

**State:** protocol written, simulated pilot done, study with real models not done.

## Question and expectation

How often does a benchmark with k trials per task rank two agents differently from a benchmark with 20 trials? Expected before the pilot: the error falls with k, and depends mostly on how far apart the agents are.

## Design

- **Compared:** k = 1, 3, 5 and 10, drawn from 20 stored trials for each task and agent.
- **Kept equal:** dataset version, prompts, tools, limits, evaluators, and seeds for each task and trial.
- **Reference:** the order from all 20 trials.
- **Measured:** share of draws with the opposite order or a tie. Also the paired difference with its 95% interval.
- **Tasks:** at least 50 for a real study. More tasks usually help more than more trials.
- **Analysis fixed in advance:** intervals over tasks, 5,000 draws, Holm adjustment over all pairs.
- **Stop rule:** none. All planned runs finish, or the study is reported as incomplete.
- **Exclusions:** only runs that failed because of the provider (for example a rate limit). Their number is reported.

## Pilot with the simulator

`backend/.venv/bin/python scripts/pilot_trials.py`, 23 December 2026. Three simulated agents, 24 tasks, 20 trials, 1,440 runs.

| Pair | Difference over 20 trials | 95% interval | k=1 | k=3 | k=5 | k=10 |
|---|---|---|---|---|---|---|
| comet, comet with self-check | +0.4 pp | 0.0 to +1.0 | 56.6% | 51.2% | 50.5% | 46.4% |
| comet, ember | −4.6 pp | −8.7 to −0.8 | 39.9% | 21.3% | 13.2% | 2.2% |
| comet with self-check, ember | −5.0 pp | −9.2 to −1.0 | 38.0% | 21.3% | 10.8% | 1.0% |

The k columns show how often the smaller benchmark gave the opposite order or a tie.

**What the pilot shows:** the procedure works and gives plausible numbers. With one trial, a gap of about five points was missed or reversed in roughly four of ten draws. When two agents are almost equal, more trials do not settle their order, and they should not.

**What it does not show:** anything about real agents. The simulator's faults are independent and have fixed rates. Real failures cluster, and services change over time. The small benchmarks are also drawn from the same 20 trials as the reference, which makes large k look better than it is.

## Before a real study

1. Choose tasks that are not public, and record where they come from.
2. Estimate the cost in AgentOps, set a limit, and get a go-ahead.
3. Write the plan and the expectation into an experiment before the first run.
4. Use two separate sets of 20 trials, one as reference and one to draw from.
5. Repeat on another day, to separate drift from noise.
