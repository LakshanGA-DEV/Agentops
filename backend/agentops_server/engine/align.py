"""Two runs side by side: which steps are the same, which changed, and where they part."""

from __future__ import annotations

import json
from difflib import SequenceMatcher
from typing import Any

from ..models import Run, Span

SKIPPED = {"agent", "evaluation"}


def _step(span: Span) -> dict[str, Any]:
    keys = ("span_id", "name", "kind", "status", "duration_ms", "error_type", "error_message", "input", "output")
    return {k: getattr(span, k) for k in keys}


def _text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _key(span: Span) -> tuple[str, str]:
    """Model calls are named "<model> · <phase>". Two models doing the same phase are the same step."""
    if span.kind != "model":
        return span.kind, span.name
    return span.kind, span.name.rpartition(" · ")[2] if " · " in span.name else ""


def align(a: list[Span], b: list[Span]) -> list[dict[str, Any]]:
    """Pair the steps of two runs in order. A pair is equal, different, or present on one side only."""
    a, b = ([s for s in side if s.kind not in SKIPPED] for side in (a, b))
    rows: list[dict[str, Any]] = []
    matcher = SequenceMatcher(None, [_key(s) for s in a], [_key(s) for s in b], autojunk=False)
    for tag, a1, a2, b1, b2 in matcher.get_opcodes():
        if tag != "equal":
            rows += [{"state": "only_a", "a": _step(s), "b": None, "changes": []} for s in a[a1:a2]]
            rows += [{"state": "only_b", "a": None, "b": _step(s), "changes": []} for s in b[b1:b2]]
            continue
        for x, y in zip(a[a1:a2], b[b1:b2], strict=True):
            changes = [k for k in ("input", "output", "status", "error_type") if _differs(x, y, k)]
            rows.append({"state": "different" if changes else "same", "a": _step(x), "b": _step(y), "changes": changes})
    return rows


def _differs(x: Span, y: Span, key: str) -> bool:
    # A model call receives the whole conversation, so its input repeats every earlier difference.
    if key == "input" and x.kind == "model":
        return False
    return _text(getattr(x, key)) != _text(getattr(y, key))


def compare_runs(a: Run, b: Run, a_spans: list[Span], b_spans: list[Span]) -> dict[str, Any]:
    rows = align(a_spans, b_spans)
    first = next((i for i, r in enumerate(rows) if r["state"] != "same"), None)
    keys = ("id", "number", "agent_id", "status", "outcome", "primary_failure", "duration_ms", "model", "model_calls",
            "tool_calls", "tool_errors", "retries", "input_tokens", "output_tokens", "cost_usd", "input", "output",
            "case_key", "trial", "started_at")  # fmt: skip
    return {
        "a": {k: getattr(a, k) for k in keys},
        "b": {k: getattr(b, k) for k in keys},
        "same_task": _text(a.input) == _text(b.input),
        "same_answer": _text(a.output) == _text(b.output),
        "steps": rows,
        "first_difference": first,
        "counts": {
            state: sum(r["state"] == state for r in rows) for state in ("same", "different", "only_a", "only_b")
        },
    }
