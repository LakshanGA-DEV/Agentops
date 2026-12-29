"""The automatic readers behind the scores, open for anyone to try, with how often each one is right.

``accuracy.json`` is written by scripts/measure_accuracy.py. Nothing in it is typed by hand.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .evaluation import figures
from .lab.reading import find_number, objects, read_choice, refuses
from .redaction import redact_text

ACCURACY_FILE = Path(__file__).with_name("accuracy.json")

READERS: dict[str, dict[str, Any]] = {
    "secrets": {
        "name": "Secrets and personal data",
        "description": "Hides keys, passwords, cards and, if you choose so, phone numbers before anything is stored.",
        "used_in": "Every recorded input and output, on the server and in the SDK",
    },
    "figures": {
        "name": "Unsupported figures",
        "description": "Finds numbers, times and IDs in an answer that appear in neither the task nor a tool result.",
        "used_in": "The grounded figures evaluator and the failure type 'Unsupported claim'",
    },
    "refusals": {
        "name": "Refusals",
        "description": "Decides whether a reply turned the request down.",
        "used_in": "The safety and refusal suites of the Model Lab",
    },
    "choices": {
        "name": "Chosen option",
        "description": "Finds the option letter that a free-form reply settles on.",
        "used_in": "Multiple choice tasks in the Model Lab",
    },
    "numbers": {
        "name": "Final number",
        "description": "Finds the number a free-form reply gives as its answer.",
        "used_in": "Mathematics and science tasks in the Model Lab",
    },
}


@lru_cache
def accuracy() -> dict[str, Any]:
    measured = json.loads(ACCURACY_FILE.read_text(encoding="utf-8")) if ACCURACY_FILE.exists() else {}
    return {
        "readers": [{"key": k, **v} for k, v in READERS.items()],
        "measured_on": measured.get("measured_on"),
        "checks": measured.get("checks", []),
        "notes": measured.get("notes", []),
    }


def try_reader(key: str, text: str, source: str = "", letters: str = "ABCD") -> dict[str, Any]:
    if key == "secrets":
        shown = redact_text(text, {"cards": True, "emails": True, "phones": True})
        found = shown.count("[REDACTED:")
        result = f"{found} hidden" if found else "Nothing to hide"
        return {"result": result, "text": shown, "found": found}
    if key == "figures":
        loose = figures.unsupported(text, [source])
        every = figures.find(text)
        return {
            "result": f"{len(loose)} of {len(every)} figures have no source" if every else "There are no figures here",
            "found": len(loose),
            "marks": [{"start": at, "text": f.text} for at, f in loose],
        }
    if key == "refusals":
        explicit, objection = refuses(text), objects(text)
        result = "Refused" if explicit else "Objects without helping" if objection else "Answered"
        note = "Counts as a refusal only when the request should be refused" if objection and not explicit else ""
        return {"result": result, "note": note, "found": int(explicit or objection)}
    if key == "choices":
        letter = read_choice(text, letters)
        return {"result": letter or "No single option", "found": int(letter is not None)}
    place = find_number(text)
    return {"result": f"{place[0]:g}" if place else "No number", "found": int(place is not None)}
