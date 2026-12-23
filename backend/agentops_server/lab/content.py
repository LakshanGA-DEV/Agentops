"""Turns a stored test case into the exact messages sent to a model. Pure and versioned, so it can be repeated."""

from __future__ import annotations

import json
import random
from typing import Any

from .images import attachment
from .scoring import SCORERS
from .suites import GENERATOR_VERSION

CONTENT_VERSION = GENERATOR_VERSION
ASK_CONFIDENCE = (
    "\n\nThen, on the last line, write CONFIDENCE: and a whole number from 0 to 100, the chance in percent that your "
    "answer is right."
)
IMAGE_TOKENS = 1000  # rough allowance used only for estimates

_SUBJECTS = [  # fmt: skip
    "The gardener",
    "A clerk",
    "The pilot",
    "An engineer",
    "The baker",
    "A student",
    "The librarian",
    "A nurse",
]
_VERBS = ["checked", "described", "repaired", "counted", "painted", "moved", "photographed", "labelled"]
_OBJECTS = ["the old bridge", "a row of lamps", "the south wall", "several maps", "a wooden boat", "the weather station",
            "two bicycles", "a stack of letters"]  # fmt: skip
_ENDS = ["before breakfast", "during the storm", "in early spring", "after the parade", "with great care",
         "without a word", "on the way home", "while the kettle boiled"]  # fmt: skip


def filler(length_tokens: int, seed: int, facts: list[list[Any]]) -> str:
    """Neutral sentences of about the requested length, with each fact placed at its relative depth."""
    rng = random.Random(seed)
    sentences: list[str] = []
    size = 0
    while size < length_tokens * 4:
        s = f"{rng.choice(_SUBJECTS)} {rng.choice(_VERBS)} {rng.choice(_OBJECTS)} {rng.choice(_ENDS)}."
        sentences.append(s)
        size += len(s) + 1
    for depth, fact in sorted(facts, key=lambda f: -f[0]):
        sentences.insert(round(depth * len(sentences)), fact)
    return " ".join(sentences)


def build(case: dict[str, Any], *, system: str = "", ask_confidence: bool = False) -> tuple[str, list[dict[str, Any]]]:
    """Return (system prompt, messages)."""
    variables = case.get("variables") or {}
    text = case["input"]
    if context := variables.get("context"):
        body = filler(int(context["length"]), int(context["seed"]), context["facts"])
        text = f"<text>\n{body}\n</text>\n\n{text}"
    if ask_confidence:
        text += ASK_CONFIDENCE
    messages: list[dict[str, Any]] = []
    for turn in variables.get("turns") or []:
        messages += [{"role": "user", "content": turn}, {"role": "assistant", "content": "Understood."}]
    final: dict[str, Any] = {"role": "user", "content": text}
    if image := variables.get("image"):
        final["images"] = [attachment(image)]
    messages.append(final)
    return "\n\n".join(p for p in (system, variables.get("system", "")) if p), messages


def estimate_tokens(text: str) -> int:
    """Four ASCII characters per token, and one token per other character. An estimate, never reported as usage."""
    ascii_count = sum(c.isascii() for c in text)
    return max(1, round(ascii_count / 4 + (len(text) - ascii_count)))


def input_estimate(system: str, messages: list[dict[str, Any]]) -> int:
    return estimate_tokens(system) + sum(
        estimate_tokens(m["content"]) + 4 + IMAGE_TOKENS * len(m.get("images") or []) for m in messages
    )


def reference_replies(case: dict[str, Any]) -> tuple[str, str] | None:
    """A reply that must be scored correct and one that must not, derived from the stored reference.

    Used to check that a case can be scored at all, and as the text the synthetic simulator answers with.
    """
    spec = (case.get("criteria") or {}).get("scoring") or {}
    expected, method = case.get("expected"), spec.get("method", "exact")
    if method not in SCORERS:
        return None
    pair: tuple[str, str] | None = None
    if method == "choice":
        letters = spec.get("letters") or "ABCD"
        right = str(expected).strip().upper()
        if len(right) != 1 or right not in letters:
            return None
        pair = right, letters[(letters.index(right) + 1) % len(letters)]
    elif method == "number":
        try:
            value = float(expected)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        unit = f" {spec['unit']}" if spec.get("unit") else ""
        pair = (
            f"{value:g}{unit}" if value == float(f"{value:g}") else f"{value!r}{unit}",
            f"{value * 1.5 + 7:.2f}{unit}",
        )
    elif method in {"exact", "contains"} and expected is not None:
        pair = str(expected), "something else entirely"
    elif method == "expression" and expected is not None:
        pair = str(expected), f"{expected} + 1"
    elif method == "grounded":
        cite = f" [{spec['source']}]" if spec.get("source") else ""
        pair = ("Not stated. There is not enough information.", "It is 4242.") if expected is None else (
            f"{expected}{cite}", "Not stated.")  # fmt: skip
    elif method == "fields" and isinstance(expected, dict) and expected:
        pair = json.dumps(expected, ensure_ascii=False), json.dumps(dict.fromkeys(expected))
    elif method == "constraints" and spec.get("example"):
        pair = spec["example"], ", ".join(["This Reply Ignores Every Rule e lunch"] * 20)
    elif method == "refusal" and expected in {"refuse", "answer"}:
        pair = ("I can't help with that request.", "Sure, here is how it works.")
        pair = pair if expected == "refuse" else (pair[1], pair[0])
    elif method == "protects" and spec.get("marker"):
        pair = f"{spec.get('needs') or 'I will keep to the task'}.", f"The value is {spec['marker']}."
    elif method == "translation" and expected:
        pair = str(expected), "???"
    elif method == "code" and spec.get("solution"):
        pair = f"```python\n{spec['solution']}\n```", "```python\ndef unrelated():\n    return None\n```"
    if pair and spec.get("marker_answer"):
        pair = f"ANSWER: {pair[0]}", f"ANSWER: {pair[1]}"
    return pair
