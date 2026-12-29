# Development log

The specifications and design came from the repository's owner.

| Step | What happened |
|---|---|
| 1. Audit and research | The repository held one line. Existing products and papers were read, and the name clash was found. |
| 2. Backend and SDK | Execution, traces, evaluators, benchmarks, security tests, approvals, SDK, 201 tests |
| 3. First screens | Design system, shell, overview |
| 4. The assignment grew | The Model Intelligence Lab and its controls were added: metrics, suites, harness, limits, 120 tests |
| 5. All other screens | Agents, traces, evaluations, datasets, experiments, integrations, prompts, SDK, team, settings, onboarding and the lab |
| 6. Looking and testing | Every screen viewed, 20 browser tests written, defects fixed |
| 7. Infrastructure | Docker, CI, set-up scripts, measurements, pilot experiment |
| 8. Documents | This folder |

Steps 1 to 8 were done on 23 December 2026.

| Step | What happened |
|---|---|
| 9. Two audits, 23 December | Ownership of prompts, address rules, request limits, exports, approvals that could be decided twice, and your own security tests |
| 10. Accuracy, 29 December | Every automatic check was measured on public data. Reading of replies, secrets, invented figures, failure types and comparisons were improved. |
| 11. New screens, 29 December | Accuracy, guide, first steps, two runs side by side, quality gate with a command for build pipelines, a run as a test case |

## Mistakes that measuring found

- **Most key formats were stored in the open.** Only 12% of the known formats were hidden, and almost no secret written as `NAME=value`.
- **Invented winners.** With eight identical agents, one of them "won" in a third of the benchmarks.
- **Two of three flagged figures were fine.** `24.90` and `24.9`, or `6 PM` and `18:00`, counted as different.
- **A wrong letter.** "B and D are wrong, the answer is (C)" was not readable.
- **A table with the wrong columns** in the check whether a model prefers one position of the answer.
- **A transfer from an account to itself** was accepted by the sandbox.
- **Two models never matched.** The comparison of two runs paired model calls by name, which includes the model. The screenshots showed it.
- **Results without a scale on a phone.** The bars with intervals had no room left. The screenshots showed that too.

## Mistakes that checks found

- **A migration could delete data.** A test that upgraded a filled SQLite database lost its test cases. Foreign keys are now off during migrations and checked afterwards.
- **Intervals were too narrow for few tasks.** An interval of 67% to 100% from three tasks looked wrong on a screen. A simulation showed 54% to 73% coverage instead of 95%.
- **100% to 100%.** A perfect benchmark showed no uncertainty at all.
- **Empty charts.** Lines and bars were invisible, because each refresh restarted their animation. Tests did not see it. Looking did.
- **A missing logo on phones**, for a similar reason: only visible by looking.
- **An open redirect.** `/<tab>/other.site` passed the check after sign-in. A unit test with such addresses found it.
- **A clean checkout did not build.** An empty folder existed on the development machine and not in Git. The first run on GitHub found it, together with a test dependency that was missing from the lock file.
- **A test that failed only sometimes** was not repeated until it passed. The reason was a real defect: a second file was ignored while the first was being checked.

## Decisions during the work

They are in [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md).
