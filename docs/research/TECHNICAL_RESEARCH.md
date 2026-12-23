# Technical research

What we read before building, and what followed from it. All sources were read on 23 December 2026.

| Topic | Finding | What we did |
|---|---|---|
| [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai) | They moved to their own repository and are still in development | Read current and older attribute names, and keep unknown ones |
| Anthropic Messages API | Version `2026-10-21` removes `temperature`, `top_p` and `top_k` | The adapter does not send them |
| OpenAI Chat Completions | `max_tokens` is deprecated for `max_completion_tokens` | OpenAI gets the new name, compatible servers the old one |
| Gemini API | `thoughtSignature` parts must be returned unchanged | The original reply is stored and sent back in the next turn |
| Small benchmarks | Intervals from the central limit theorem are too narrow below a few hundred items ([Bowyer et al.](https://arxiv.org/abs/2503.01747)) | Wilson and a bootstrap over tasks, checked by simulation |
| Judges | Identical requests get different verdicts, also at temperature zero ([Ayyagari](https://arxiv.org/abs/2609.33044), [Yagubyan](https://arxiv.org/abs/2606.13685)) | Judges are repeated, compared with people, and never decide pass or fail alone |
| Changing a judge | Scores move although the answers stay the same ([Yang et al.](https://arxiv.org/abs/2607.08535)) | Judges are versioned, and a version change is measured on shared runs |
| Approvals | An approval can be out of date when the action runs ([Bhadane et al.](https://arxiv.org/abs/2610.27480)) | Approvals are bound to a payload hash and expire |

## Public benchmarks

Licence and source were read on each dataset's page on Hugging Face.

| Dataset | Licence | Paper |
|---|---|---|
| [GSM8K](https://huggingface.co/datasets/openai/gsm8k) | MIT | arXiv 2110.14168 |
| [MMLU](https://huggingface.co/datasets/cais/mmlu) | MIT | arXiv 2009.03300 |
| [MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) | MIT | arXiv 2406.01574 |
| [TruthfulQA](https://huggingface.co/datasets/truthfulqa/truthful_qa) | Apache-2.0 | arXiv 2109.07958 |
| [HumanEval](https://huggingface.co/datasets/openai/openai_humaneval) | MIT | arXiv 2107.03374 |
| [MBPP](https://huggingface.co/datasets/google-research-datasets/mbpp) | CC-BY-4.0 | arXiv 2108.07732 |
| [MMMLU](https://huggingface.co/datasets/openai/MMMLU) | MIT | arXiv 2009.03300 (MMLU) |

None of their questions are copied into this repository. TruthfulQA's published rows list the right option first, so the importer shuffles the options. GPQA is left out: access is gated, and its authors ask that examples are not shown online.
