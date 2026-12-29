# Statistical validation

## Do the 95% intervals contain the truth 95% of the time?

Simulated agents have a success chance per task, drawn at random, so that tasks differ in difficulty and trials of one task belong together. The truth is known.

`backend/.venv/bin/python scripts/verify_intervals.py`, 23 December 2026, 27,000 simulated benchmarks:

```
Tasks  Situation                  Used here   Width  Bootstrap  All trials as independent
    3  varied tasks, mean 50%        100.0%    0.72      73.1%                      85.5%
    3  varied tasks, mean 80%         97.6%    0.66      69.4%                      94.7%
    3  similar tasks, mean 90%        98.8%    0.62      54.1%                      94.6%
    5  varied tasks, mean 50%         99.9%    0.64      84.5%                      88.1%
    5  varied tasks, mean 80%         99.5%    0.57      89.3%                      95.2%
    5  similar tasks, mean 90%        99.7%    0.52      75.1%                      94.3%
   10  varied tasks, mean 50%         94.1%    0.44      93.9%                      87.7%
   10  varied tasks, mean 80%         91.3%    0.32      90.3%                      90.7%
   10  similar tasks, mean 90%        99.3%    0.21      94.8%                      96.9%
   20  varied tasks, mean 50%         94.5%    0.33      94.1%                      85.9%
   20  varied tasks, mean 80%         93.3%    0.24      93.5%                      90.1%
   20  similar tasks, mean 90%        94.1%    0.15      93.7%                      94.5%
   50  varied tasks, mean 50%         94.9%    0.21      94.7%                      86.5%
   50  varied tasks, mean 80%         95.4%    0.16      94.9%                      89.0%
   50  similar tasks, mean 90%        95.1%    0.10      94.5%                      94.7%
  100  varied tasks, mean 50%         95.6%    0.15      95.4%                      84.9%
  100  varied tasks, mean 80%         94.4%    0.11      94.3%                      87.5%
  100  similar tasks, mean 90%        94.4%    0.07      93.9%                      93.5%
```

**This found a real error.** The first version always resampled tasks. With three tasks its "95%" interval held the truth only 54% to 73% of the time. Below ten tasks, Wilson over tasks is now used. It is wider than necessary, which is the safe side.

**Trials are not independent.** Counting every trial separately (last column) gives 85% to 90% when tasks differ in difficulty, and more tasks do not repair it.

**Weak spot:** with exactly ten tasks and uneven difficulty, coverage is about 91%. Use more tasks.

## How often is a winner declared among identical agents?

`scripts/measure_accuracy.py`, 29 December 2026, 400 simulated benchmarks each, 3 trials:

| Agents | Tasks | Unadjusted intervals, before | Now |
|---|---|---|---|
| 2 | 8 | 10.8% | 0.5% |
| 2 | 24 | 8.0% | 2.2% |
| 4 | 24 | 16.5% | 1.5% |
| 8 | 24 | 32.8% | 1.8% |

It should be at most 5%. The first version compared every agent with the baseline and did not correct for the number of comparisons.

## Methods

| Question | Method |
|---|---|
| Success rate | From 10 tasks and 2 trials: bootstrap over tasks. Otherwise Wilson over tasks. |
| Agent against baseline, model against model, robustness, drift | Mean difference over shared tasks, bootstrap over tasks, plus a sign-flip test with Holm adjustment for all comparisons. A difference counts only when both agree. |
| Repeated success | pass^k, estimated without replacement |
| Brier score, ECE | Bootstrap over tasks, from 10 tasks |
| Agreement with people | Cohen's kappa, marked as too little below 30 reviewed runs |

## Limits

- The simulation covers three kinds of difficulty. Others may behave differently.
- The intervals themselves are not adjusted, only the conclusion next to them. With many configurations, an interval can leave out zero and the text still says that the evidence is not enough.
- An interval describes these tasks. It does not cover a biased choice of tasks.
- "Not enough evidence" does not mean equal.
