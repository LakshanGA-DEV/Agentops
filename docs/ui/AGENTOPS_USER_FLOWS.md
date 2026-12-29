# User flows

Each flow is a browser test in `frontend/tests/e2e`, unless noted.

| Flow | Steps | Test |
|---|---|---|
| A. First-time user | Sign up, workspace, project, provider, agent, dataset, benchmark, trace | `workflows.spec.ts`, A |
| B. Agent configuration | Create, choose model and tools, check, try once, save, new version, back to the old one | `workflows.spec.ts`, B |
| C. Failure investigation | Overview, failed runs, one trace, failed step, evidence | `demo.spec.ts`, C |
| D. Evaluation | Dataset, evaluators, run, results, compare versions | part of "the ten steps" |
| E. Benchmarking | Two configurations, repeated trials, paired comparison, export | part of "the ten steps" |
| F. Research experiment | Question, expectation, dataset, trials, report | part of "the ten steps" |
| G. Integration | Provider, wrong key, right key, agent, real HTTP call, trace | `workflows.spec.ts`, G |
| H. Security | Start the suite, read a finding, record what was done | `workflows.spec.ts`, H |
| Model Lab | Register, test, inspect the benchmark, estimate, run, wrong answers, compare, export | `demo.spec.ts`, Model Lab |
| Go-ahead for cost | A model without a price cannot start until a person agrees | `demo.spec.ts` |
| Team | Invite, join, a viewer cannot change anything | `workflows.spec.ts`, team |
| SDK | Create a key, send events twice, one run appears, revoke the key | `workflows.spec.ts`, SDK |
| Accuracy | Read what was measured, then try a check on a text | `quality.spec.ts` |
| Quality gate | Set a limit, see a pass and a fail, copy the command | `quality.spec.ts` |
| Learn from a mistake | Two runs side by side, then the failed one becomes a test case | `quality.spec.ts` |
| Help | Search the guide, jump to a page by its name, hide the first steps | `quality.spec.ts` |

```mermaid
flowchart LR
  o[Overview] -->|failed runs| t[Traces]
  t --> r[Run: failed step and evidence]
  r -->|"wrong prompt or tool"| a[Agent: new version]
  a --> b[Benchmark: old against new]
  b -->|"interval leaves out zero"| k[Keep it]
  b -->|"not enough evidence"| m[More tasks or trials]
```
