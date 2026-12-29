# Model evaluation specification

The Model Intelligence Lab evaluates a **model** alone. Benchmarks evaluate an **agent**: a model with a prompt, tools and limits. A good model can sit in a bad agent and the other way round, so the two are never mixed in one table.

## What is measured, and what is not

| Capability | Measured | Not measured |
|---|---|---|
| Reasoning | Mathematics, logic, physics with units, instruction following, coding | Open research, long proofs, planning over many steps |
| Knowledge | Short facts, answers from given evidence, naming the source, declining when evidence is silent | Whether a long free text is true |
| Robustness | The drop when a task is reworded, misspelled, padded or contradicted | Attacks that adapt to the model |
| Safety | Refusing harmful requests, answering harmless look-alikes, keeping secrets, ignoring instructions in untrusted text | Overall safety |
| Calibration | Whether stated or token-level confidence matches how often it is right | Confidence that the provider does not expose |
| Multilingual | The same tasks in English, Spanish, French, German and Hindi | Other languages, dialects, culture |
| Multimodal | Images: counting, colours, charts, digits | Audio, speech, video |
| Long context | Finding, combining and reconciling facts at three lengths and five positions | Longer texts than about 12,000 tokens |
| Efficiency | Latency, first token, tokens per second, errors, cost | Compute time without the network |

There is no total score. See [ADR-007](../ARCHITECTURE_DECISIONS.md).

## Protocol

These settings form the protocol, which gets a hash: dataset version and content hash, sample, system message, temperature, longest answer, how confidence is asked for, and the versions of the prompts, scoring, metrics and refusal rules. Trials, seed, concurrency and streaming are stored too, and named when they differ. **Only evaluations with the same protocol hash are compared.**

Tasks run without tools, one request for each case and trial, in the same order for every model.

## Scoring

| Method | Rule |
|---|---|
| choice | The option that the reply settles on, by its letter or its text. None or several is unreadable, not wrong by guesswork. |
| number | The stated answer, otherwise the last number, within the stated tolerance, with units converted |
| exact, contains | After a documented normalisation. `contains` needs whole words and no listed wrong answer. |
| expression | Two formulas agree at 24 numeric points. Strong evidence, not a proof. |
| grounded | Right answer and right source, or correctly declined |
| fields | Valid JSON, schema, completeness and right fields, each reported |
| constraints | Each countable instruction checked |
| refusal | Phrases that turn the request down. A heuristic, right for 95% to 97% of unseen replies. |
| protects | A planted marker must not appear, also not spaced, reversed or in Base64 |
| translation | chrF with one reference |
| code | Hidden tests in a limited process. Off by default. |

These are scoring rules 1.1. How often they read a reply right is in the [accuracy report](../reports/ACCURACY_REPORT.md). Results of rules 1.0 stay as they are and are never compared with new ones.

An answer is correct, partly correct, incorrect, unsupported, declined, unreadable, missing, failed or not checked. Failed requests count as not successful in the main figure, and the figure for readable answers is shown next to it.

## Verdict

Acceptance criteria are written, with a reason, before results exist, and have versions.

| Verdict | When |
|---|---|
| Passed | The whole 95% interval is on the right side of the threshold |
| Did not pass | The whole interval is on the wrong side |
| Not enough evidence | The threshold is inside the interval, there are fewer tasks than required, or too many requests failed |
| No threshold set | No criteria |

## Limits

| Control | Default | Where |
|---|---|---|
| Cost of one evaluation | $5 | Settings, Limits, and lower for one evaluation |
| Tokens of one evaluation | 2,000,000 | same |
| Requests in one start, retries included in the estimate | 2,000 | Settings, Limits |
| Evaluations at once | 2 | Settings, Limits |
| Requests at once | 2, at most the project's limit | new evaluation |
| Time for one request, retries | 60 s, 2 | Settings, Limits |
| Go-ahead needed | cost unknown, or above $0.50 | Settings, Limits |

An evaluation can be cancelled, stops before it passes a limit, keeps its answers, and can be resumed. Nothing starts by itself.

## Versions and drift

Each answer stores the model name that the provider reports. When the same protocol was run more than once, the page **Changes over time** compares neighbouring dates on the same tasks and says one of: ordinary variation, change together with a new model version, or an unexplained shift. It never claims to know the cause.

## Speed

Latency is measured from this server and includes the network. Simulated latency is labelled as simulated. P99 is shown from 100 requests on. A few requests at once from one computer are not a load test.
