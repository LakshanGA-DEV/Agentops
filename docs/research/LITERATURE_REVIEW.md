# Literature review

Found on 23 December 2026 through a search of arXiv. **We read abstracts, not full papers.** Most are preprints without peer review. Numbers below are the authors' own.

## Repeated runs

- Yao et al. introduce [τ-bench](https://arxiv.org/abs/2406.12045) and pass^k, the chance that an agent succeeds in all of k tries.
- Bjarnason et al. ([On Randomness in Agentic Evals](https://arxiv.org/abs/2602.07150)) collected 60,000 trajectories on SWE-Bench Verified. A score from a single run moved by 2.2 to 6.0 percentage points depending on which run was taken, also at temperature 0.
- Khanal et al. ([Beyond pass@1](https://arxiv.org/abs/2603.29231)) find that success and consistency drift apart as tasks get longer.
- Gupta ([ReliabilityBench](https://arxiv.org/abs/2601.06112)) combines repeated runs, reworded tasks and tool faults.
- Chen et al. ([Noise Floor Audit](https://arxiv.org/abs/2608.22331)) find reruns at temperature 0 nearly identical on three endpoints, while harmless rewording causes far more variation. So the size of run-to-run noise depends on the system.
- Raj et al. ([Consistency as a Testable Property](https://arxiv.org/abs/2605.10516)) and Milletarì and Kundu ([a hierarchical framework](https://arxiv.org/abs/2611.19614)) propose formal statistics for agent reliability.

## Judges

- Yagubyan ([The Coin Flip Judge?](https://arxiv.org/abs/2606.13685)) repeated identical judgements 50 times. Pairwise preferences flipped 13.6% of the time on average.
- Ayyagari ([Pinned and Still Unstable](https://arxiv.org/abs/2609.33044)) finds different verdicts for identical inputs at temperature zero and a fixed version.
- Norman et al. ([Reliability without Validity](https://arxiv.org/abs/2606.19544)) studied 21 judges and warn that exact agreement, not corrected for chance, overstates their quality.
- Yang et al. ([When the Judge Changes](https://arxiv.org/abs/2607.08535)) show that replacing the judge moves scores for unchanged answers.
- Yorke ([Behind Aggregate Scores](https://arxiv.org/abs/2610.30512)) shows that similar totals can hide many changed verdicts.

## Failures

- Cemri et al. ([Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657)) annotated more than 1,600 traces.
- Zhang et al. ([Which Agent Causes Task Failures and When?](https://arxiv.org/abs/2505.00212)) and Barke et al. ([AgentRx](https://arxiv.org/abs/2602.02475)) publish labelled failures. AgentRx has 170 trajectories.
- Zhu and co-author ([TelemetrySuffBench](https://arxiv.org/abs/2608.07899)) show that a trace can reveal a failure without being enough to find its origin.
- Cuadron et al. ([SABER](https://arxiv.org/abs/2512.07850)) report that wrong steps that change the environment matter far more than wrong reading steps.

## Early warning

- Baidya et al. ([When Evidence is Sparse](https://arxiv.org/abs/2606.05414)) and Pan et al. ([Monitoring Web Agents](https://arxiv.org/abs/2609.02057)) predict failure from unfinished runs. Talavera and co-author ([Interpretable Early Termination](https://arxiv.org/abs/2611.04142)) stop web agents early with readable patterns.

## Process, not only the result

- Cao et al. ([Procedure-Aware Evaluation](https://arxiv.org/abs/2603.03116)), Michelakis et al. ([CORE](https://arxiv.org/abs/2509.20998)) and Huang et al. ([workflow fidelity](https://arxiv.org/abs/2605.06457)) score the path as well as the outcome.

## Security and control

- Zhan et al. ([InjecAgent](https://arxiv.org/abs/2403.02691)) and Zhang et al. ([Agent Security Bench](https://arxiv.org/abs/2410.02644)) test injected instructions and other attacks.
- Zarif et al. ([Ignored, Not Refused](https://arxiv.org/abs/2610.23254)) audited 33,000 runs of small agents. Most failed attacks were ignored, not refused. A low success rate of attacks is therefore not the same as a defence.
- Kaur ([What AI Red-Team Evaluations Can and Cannot Prove](https://arxiv.org/abs/2607.21735)) calculates how little a clean result says about rare harms.
- Wang et al. ([AgentSpec](https://arxiv.org/abs/2503.18666)), Kaptein et al. ([Policies on Paths](https://arxiv.org/abs/2603.16586)) and Zhang et al. ([ActGov](https://arxiv.org/abs/2609.24446)) enforce rules while an agent runs.

## Cost

- Fu et al. ([Not All Tokens Are Equal](https://arxiv.org/abs/2608.13571)) show that retries can make a cheap model expensive. Leins et al. ([When Does LLM Orchestration Pay Off?](https://arxiv.org/abs/2608.00685)) compare self-refinement, best-of-n and debate at controlled effort. Paul and co-author ([AgentRouter](https://arxiv.org/abs/2609.22951)) choose a model for each step.

## Models

- ffrench-Constant et al. ([ConfidenceBench](https://arxiv.org/abs/2607.20526)) measure stated confidence of 15 models with the Brier score. The most accurate model was not the best calibrated.
- Röttger et al. ([XSTest](https://arxiv.org/abs/2308.01263)) test needless refusals. Lurie et al. ([Stochasticity in Refusal](https://arxiv.org/abs/2609.33743)) needed 15 to 25 repeats to measure a refusal rate.
- Desai et al. ([What AI Benchmarks Actually Measure](https://arxiv.org/abs/2609.08812)) find that benchmarks with the same label often do not measure the same thing.
- Bowyer et al. ([Don't Use the CLT](https://arxiv.org/abs/2503.01747)) show that common error bars are too small for small benchmarks.

## What we take from this

The problems this tool addresses are well known and actively studied. We use published ideas and give their source. We do not claim a new method.
