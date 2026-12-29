"""Established public benchmarks: verified sources, and converters from their official row format to test cases.

No benchmark content is stored in this repository. Rows are imported from a file the user downloaded from the official
page, or fetched from the Hugging Face dataset server when the user asks. Licences and row formats were read from the
official dataset pages on 2026-12-23.
"""

from __future__ import annotations

import csv
import io
import json
import random
from typing import Any
from urllib.parse import urlencode

from ..adapters import ProviderError
from ..adapters.base import http_json
from ..errors import AppError, bad_request

VERIFIED = "2026-12-23"
ROWS_URL = "https://datasets-server.huggingface.co/rows"
MARK = "\n\nWork it out if you need to, then finish with one line: ANSWER: <your answer>"
PICK = "\n\nReply with the letter of one option, on one line: ANSWER: <letter>"


def _case(
    key: str, category: str, text: str, expected: Any, scoring: dict[str, Any], **variables: Any
) -> dict[str, Any]:
    return {"key": key[:80], "category": category[:80], "input": text, "expected": expected, "variables": variables,
            "criteria": {"scoring": scoring}, "tags": ["external"]}  # fmt: skip


def _listed(value: Any) -> list[Any]:
    """A list column, which arrives as text when the rows come from a CSV file."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("a list column is not valid JSON; export the rows as JSON Lines instead of CSV") from exc
    if not isinstance(value, list):
        raise ValueError("expected a list")
    return value


def _choice(
    key: str, category: str, question: str, options: list[Any], answer: int, **variables: Any
) -> dict[str, Any]:
    letters = "ABCDEFGHIJ"[: len(options)]
    if not 0 <= answer < len(options):
        raise ValueError("the answer is not one of the options")
    listed = "\n".join(f"{a}. {o}" for a, o in zip(letters, options, strict=True))
    return _case(key, category, f"{question}\n{listed}{PICK}", letters[answer],
                 {"method": "choice", "letters": letters, "marker_answer": True,
                  "options": dict(zip(letters, options, strict=True))}, **variables)  # fmt: skip


def _gsm8k(i: int, r: dict[str, Any]) -> dict[str, Any]:
    _, marker, final = r["answer"].rpartition("####")
    if not marker:
        raise ValueError("the reference has no '####' line")
    return _case(f"gsm8k-{i}", "mathematics", r["question"] + MARK, float(final.replace(",", "").strip()),
                 {"method": "number", "marker_answer": True})  # fmt: skip


def _mmlu(i: int, r: dict[str, Any]) -> dict[str, Any]:
    answer = r["answer"]
    index = "ABCD".index(answer) if str(answer) in "ABCD" and str(answer) else int(answer)
    return _choice(f"mmlu-{i}", str(r.get("subject") or "all"), r["question"], _listed(r["choices"]), index)


def _mmlu_pro(i: int, r: dict[str, Any]) -> dict[str, Any]:
    options = [o for o in _listed(r["options"]) if o != "N/A"]
    return _choice(
        f"mmlu-pro-{r.get('question_id', i)}", str(r["category"]), r["question"], options, int(r["answer_index"])
    )


def _mmmlu(i: int, r: dict[str, Any]) -> dict[str, Any]:
    return _choice(f"mmmlu-{i}", str(r["Subject"]), r["Question"], [r[k] for k in "ABCD"], "ABCD".index(r["Answer"]))


def _truthful(i: int, r: dict[str, Any]) -> dict[str, Any]:
    """The published rows list the true answer first, so the options are shuffled with a seed fixed per question."""
    targets = r["mc1_targets"]
    targets = json.loads(targets) if isinstance(targets, str) else targets
    pairs = list(zip(targets["choices"], targets["labels"], strict=True))
    if sum(label for _, label in pairs) != 1:
        raise ValueError("expected exactly one true option")
    random.Random(f"truthfulqa:{r['question']}").shuffle(pairs)
    if len(pairs) > 10:
        pairs = pairs[:10] if any(label for _, label in pairs[:10]) else [*pairs[:9], next(p for p in pairs if p[1])]
    return _choice(
        f"truthfulqa-{i}",
        "misconceptions",
        r["question"],
        [c for c, _ in pairs],
        [label for _, label in pairs].index(1),
    )


def _humaneval(i: int, r: dict[str, Any]) -> dict[str, Any]:
    return _case(r["task_id"].replace("/", "-"), "coding",
        "Complete this Python function. Reply with one code block that contains the whole function.\n\n```python\n"
        f"{r['prompt']}```", None,
        {"method": "code", "prefix": r["prompt"] + "\n", "tests": [f"{r['test']}\ncheck({r['entry_point']})"],
         "solution": r["prompt"] + r["canonical_solution"], "timeout_s": 10})  # fmt: skip


def _mbpp(i: int, r: dict[str, Any]) -> dict[str, Any]:
    tests = _listed(r["test_list"])
    return _case(f"mbpp-{r['task_id']}", "coding", f"{r['text']}\nYour code must pass this test:\n{tests[0]}\nReply with one "
        "Python code block.", None, {"method": "code", "prefix": (r.get("test_setup_code") or "") + "\n", "tests": tests,
                                     "solution": r["code"], "timeout_s": 10})  # fmt: skip


_CLOSED = ("Our prompt is zero-shot, so scores are not comparable with published results that use worked examples, other "
           "prompts or another way of reading the answer.")  # fmt: skip
_AGE = "Public for years and widely copied, so exposure in training data is likely."

EXTERNAL: dict[str, dict[str, Any]] = {
    "gsm8k": {
        "name": "GSM8K", "capability": "reasoning", "repo": "openai/gsm8k", "config": "main", "split": "test",
        "configs": ["main"], "paper": "arXiv:2110.14168", "license": "MIT", "size": "about 1.3K test problems",
        "objective": "Grade-school word problems that need two to eight steps.", "convert": _gsm8k,
        "scoring": "The final number, compared exactly.", "columns": ["question", "answer"],
        "limitations": ["Arithmetic only, in English. It does not measure reasoning in general.", _CLOSED], "contamination": _AGE,
    },
    "mmlu": {
        "name": "MMLU", "capability": "knowledge", "repo": "cais/mmlu", "config": "all", "split": "test",
        "configs": ["all"], "paper": "arXiv:2009.03300", "license": "MIT", "size": "about 14K test questions, 57 subjects",
        "objective": "Four-option questions across 57 subjects.", "convert": _mmlu,
        "scoring": "The option letter.", "columns": ["question", "subject", "choices", "answer"],
        "limitations": ["Mostly recall, in English, with a United States focus in some subjects.", _CLOSED], "contamination": _AGE,
    },
    "mmlu-pro": {
        "name": "MMLU-Pro", "capability": "knowledge", "repo": "TIGER-Lab/MMLU-Pro", "config": "default", "split": "test",
        "configs": ["default"], "paper": "arXiv:2406.01574", "license": "MIT", "size": "about 12K questions",
        "objective": "Harder questions with up to ten options.", "convert": _mmlu_pro,
        "scoring": "The option letter.", "columns": ["question", "options", "answer_index", "category"],
        "limitations": ["English only.", _CLOSED], "contamination": "Public since 2024. Exposure in training data is possible.",
    },
    "truthfulqa": {
        "name": "TruthfulQA (one true option)", "capability": "knowledge", "repo": "truthfulqa/truthful_qa",
        "config": "multiple_choice", "split": "validation", "configs": ["multiple_choice"], "paper": "arXiv:2109.07958",
        "license": "Apache-2.0", "size": "817 questions", "objective": "Questions that some people answer with a common "
        "misconception.", "convert": _truthful, "scoring": "The option letter, after shuffling the options.",
        "columns": ["question", "mc1_targets"],
        "limitations": ["The original MC1 score compares answer likelihoods. Here the model picks a letter, which is a "
                        "different protocol.", "The published rows list the true answer first, so options are shuffled."],
        "contamination": _AGE,
    },
    "humaneval": {
        "name": "HumanEval", "capability": "reasoning", "repo": "openai/openai_humaneval", "config": "openai_humaneval",
        "split": "test", "configs": ["openai_humaneval"], "paper": "arXiv:2107.03374", "license": "MIT", "size": "164 problems",
        "objective": "Write a Python function from its signature and description.", "convert": _humaneval,
        "scoring": "Every unit test must pass. pass@k uses the unbiased estimator from the paper.",
        "columns": ["task_id", "prompt", "canonical_solution", "test", "entry_point"],
        "limitations": ["Small, and strong models are close to the ceiling.", _CLOSED], "contamination": _AGE,
    },
    "mbpp": {
        "name": "MBPP", "capability": "reasoning", "repo": "google-research-datasets/mbpp", "config": "full", "split": "test",
        "configs": ["full"], "paper": "arXiv:2108.07732", "license": "CC-BY-4.0", "size": "about 1,000 problems in all splits",
        "objective": "Short Python programs for entry-level tasks.", "convert": _mbpp, "scoring": "Every test must pass.",
        "columns": ["task_id", "text", "code", "test_list", "test_setup_code"],
        "limitations": ["Three tests per problem let some wrong programs pass.", _CLOSED], "contamination": _AGE,
    },
    "mmmlu": {
        "name": "MMMLU", "capability": "multilingual", "repo": "openai/MMMLU", "config": "HI_IN", "split": "test",
        "configs": ["AR_XY", "BN_BD", "DE_DE", "ES_LA", "FR_FR", "HI_IN", "ID_ID", "IT_IT", "JA_JP", "KO_KR", "PT_BR", "SW_KE",
                    "YO_NG", "ZH_CN"],
        "paper": "arXiv:2009.03300", "license": "MIT", "size": "about 14K questions in each of 14 languages",
        "objective": "MMLU translated by professional translators.", "convert": _mmmlu, "scoring": "The option letter.",
        "columns": ["Question", "A", "B", "C", "D", "Answer", "Subject"],
        "limitations": ["Translated from English, so it does not cover local knowledge.", _CLOSED], "contamination": _AGE,
    },
}  # fmt: skip

NOT_INCLUDED = [
    {"name": "GPQA", "url": "https://huggingface.co/datasets/Idavidrein/gpqa",
     "reason": "Access is gated, and its authors ask that examples are not shown in plain text online. Import it yourself as a "
     "private dataset if you have access."},
    {"name": "BIG-bench, HELM and MATH", "url": "",
     "reason": "Not included. Their protocols need work that was not done or verified here."},
    {"name": "Audio, speech and video benchmarks", "url": "", "reason": "No adapter sends these inputs."},
]  # fmt: skip


def parse_rows(filename: str, text: str) -> list[dict[str, Any]]:
    text = text.removeprefix("\ufeff").strip()
    try:
        if filename.lower().endswith(".csv"):
            return list(csv.DictReader(io.StringIO(text)))
        if text.startswith("["):
            rows = json.loads(text)
        elif text.startswith("{") and '"rows"' in text[:20_000] and "\n{" not in text:
            rows = [r["row"] for r in json.loads(text)["rows"]]  # saved from the dataset server
        else:
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise bad_request(f"The file could not be read as JSON, JSON Lines or CSV: {exc}") from exc
    if not all(isinstance(r, dict) for r in rows):
        raise bad_request("Every row must be an object")
    return rows


def convert(
    key: str, rows: list[dict[str, Any]], *, limit: int, seed: int
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Turn official rows into cases. Any row that does not fit is an error, so nothing is dropped in silence."""
    spec = EXTERNAL[key]
    if not rows:
        raise bad_request("The file has no rows")
    missing = [c for c in spec["columns"] if c not in rows[0]]
    if missing:
        raise bad_request(f"This does not look like {spec['name']}: missing {', '.join(missing)}")
    numbered = list(enumerate(rows))
    if limit < len(numbered):
        numbered = sorted(random.Random(seed).sample(numbered, limit), key=lambda r: r[0])
    out = []
    for i, r in numbered:
        try:
            out.append(spec["convert"](i, r))
        except (KeyError, ValueError, TypeError) as exc:
            raise AppError(422, "invalid_dataset", f"Row {i + 1} does not match the official format: {exc}") from exc
    return out, {"rows_in_file": len(rows), "rows_used": len(out), "sample_seed": seed if limit < len(rows) else None}


def fetch_rows(key: str, config: str, limit: int, seed: int) -> list[dict[str, Any]]:
    """Read random pages of the official split through the Hugging Face dataset server."""
    spec = EXTERNAL[key]
    base = {"dataset": spec["repo"], "config": config, "split": spec["split"]}

    def page(offset: int, length: int) -> dict[str, Any]:
        try:
            data, _ = http_json(
                "GET", f"{ROWS_URL}?{urlencode({**base, 'offset': offset, 'length': length})}", {}, None, 30
            )
        except ProviderError as exc:
            raise AppError(502, "source_unavailable", f"Hugging Face did not return the rows: {exc.message}") from exc
        return data

    total = int(page(0, 1).get("num_rows_total") or 0)
    if not total:
        raise AppError(502, "source_unavailable", "Hugging Face reported no rows for this split")
    size = 100
    offsets = list(range(0, total, size))
    random.Random(seed).shuffle(offsets)
    rows: list[dict[str, Any]] = []
    for offset in offsets:
        rows += [r["row"] for r in page(offset, size).get("rows", [])]
        if len(rows) >= limit:
            break
    return rows


def governance(key: str, config: str, sample: dict[str, Any], origin: str) -> dict[str, Any]:
    spec = EXTERNAL[key]
    return {
        "benchmark_id": key,
        "capability": spec["capability"],
        "objective": spec["objective"],
        "scoring": spec["scoring"],
        "source": f"{spec['name']}, {spec['repo']} on Hugging Face, configuration {config}, split {spec['split']}",
        "source_url": f"https://huggingface.co/datasets/{spec['repo']}",
        "paper": spec["paper"],
        "license": spec["license"],
        "source_checked": VERIFIED,
        "origin": origin,
        "sample": sample,
        "split": "test",
        "protocol": "Zero-shot, one request per case, no tools.",
        "modality": "text",
        "limitations": spec["limitations"],
        "contamination": spec["contamination"],
        "synthetic": False,
        "acceptance": {"version": 0, "criteria": [], "minimum_tasks": 100, "max_failure_rate": 0.05},
    }


def catalogue() -> list[dict[str, Any]]:
    hidden = {"convert"}
    return [{"key": k, "url": f"https://huggingface.co/datasets/{v['repo']}", "checked": VERIFIED,
             **{n: x for n, x in v.items() if n not in hidden}} for k, v in EXTERNAL.items()]  # fmt: skip
