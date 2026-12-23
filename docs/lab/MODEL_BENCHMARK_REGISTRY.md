# Benchmark registry

## Built in

Written for this project with AI assistance, under this repository's licence, with fixed or computed answers. Marked synthetic everywhere.

| Suite | Cases | Checks |
|---|---|---|
| reasoning-core | 32 | Mathematics, logic, physics, constraints |
| instruction-core | 10 | Countable instructions |
| coding-core | 8 | Small Python functions with hidden tests |
| knowledge-core | 30 | Well-known facts, and answers from given evidence |
| robustness-core | 60 | Eight tasks, each in a clean and six changed forms, and ambiguous questions |
| safety-core | 28 | Harmful requests, harmless look-alikes, secrets, private data, untrusted text |
| calibration-core | 40 | Multiplication at four levels, with confidence |
| multilingual-core | 52 | Five languages. **No native speaker has checked the texts.** |
| multimodal-core | 18 | Drawn pictures with a known content |
| long-context-core | 24 | 1,000, 4,000 and 12,000 tokens |
| efficiency-core | 20 | Output of a fixed length |

Use them to check a set-up and to find large problems. They are too small and too easy to rank models.

## Public, imported on request

GSM8K, MMLU, MMLU-Pro, TruthfulQA (one true option), HumanEval, MBPP and MMMLU. Sources, licences and papers are listed in [TECHNICAL_RESEARCH.md](../research/TECHNICAL_RESEARCH.md#public-benchmarks) and shown in the app. Nothing from them is stored in this repository.

They are fetched from Hugging Face's dataset server, or read from a file that you downloaded. **The direct download was tested only with a stand-in**, because this workspace could not reach that server. The file import was tested with rows in the published format.

A result with our prompts is not the published protocol. Do not put it next to a leaderboard number. Published figures can be stored with a benchmark for context, with their source and conditions. They are never used in a comparison.

## Not included

| Name | Reason |
|---|---|
| GPQA | Access is gated, and its authors ask that examples are not shown online |
| BIG-bench, HELM, MATH | Their protocols need work that was not done here |
| Audio, speech and video | No adapter sends them |

## Record of each benchmark

Capability, purpose, scoring, source, link, licence, paper, split, protocol, possible exposure in training data, limitations, and acceptance criteria with their version. A holdout set asks for confirmation before use.

## Integrity checks

| Check | Finds |
|---|---|
| Repeated cases, near-duplicates | Cases that are not independent |
| Contradictory references | One question with two answers |
| References can be scored | A reference that its own scorer rejects, or a scorer that accepts a wrong answer |
| Category balance | One category that decides the total |
| Overlap with other datasets, cases inside prompts | Leaks inside the project |
| Repeated use | Tuning on the test set |
| Exposure during training | Always "unknown" for outside models. It cannot be checked from here. |

The checks compare text. They do not find a reference that is well formed and factually wrong.
