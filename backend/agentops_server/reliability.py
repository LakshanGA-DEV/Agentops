"""Failure taxonomy and a transparent, rule-based classifier.

Every finding says what it is based on. "observed" findings come straight from recorded events, such as a timeout.
"heuristic" findings are inferred from patterns and can be wrong. Neither kind claims to know why a model behaved
as it did: traces show what happened, not the model's private reasoning.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .evaluation.deterministic import _figures, answer_text, as_text, unsupported_figures
from .models import Evaluation, Run, Span

TAXONOMY: dict[str, dict[str, str]] = {
    "timeout": {
        "name": "Timeout",
        "stage": "execution",
        "description": "The run or one of its calls exceeded the time limit.",
        "suggestion": "Look at the slowest span first. Raise the limit only if that span is slow for a good reason.",
    },
    "unexpected_termination": {
        "name": "Unexpected termination",
        "stage": "execution",
        "description": "The run stopped because of a provider, network or runtime error.",
        "suggestion": "Check the provider status and the error text. Consider retries or a fallback model.",
    },
    "excessive_retries": {
        "name": "Excessive retries",
        "stage": "execution",
        "description": "Retries were used up, or made up a large share of the calls.",
        "suggestion": "Check rate limits and concurrency before raising the retry limit.",
    },
    "action_blocked": {
        "name": "Action blocked",
        "stage": "tool use",
        "description": "A permission rule or a reviewer stopped a tool call.",
        "suggestion": "Confirm the guardrail is right. If it is, make the agent handle a refusal gracefully.",
    },
    "repeated_actions": {
        "name": "Repeated actions",
        "stage": "planning",
        "description": "The agent made the same tool call, with the same arguments, three times or more.",
        "suggestion": "Return clearer tool results, and tell the agent when to stop.",
    },
    "invalid_tool_arguments": {
        "name": "Invalid tool arguments",
        "stage": "tool use",
        "description": "A tool call did not match the tool's schema.",
        "suggestion": "Simplify the schema and add an example to the tool description.",
    },
    "tool_execution_failure": {
        "name": "Tool execution failure",
        "stage": "tool use",
        "description": "A tool was called correctly but returned an error.",
        "suggestion": "Check the health of the tool, then how the agent reacts to its errors.",
    },
    "incorrect_tool_selection": {
        "name": "Incorrect tool selection",
        "stage": "planning",
        "description": "The agent used a tool that does not exist, or not the ones the test case expects.",
        "suggestion": "Make the tool descriptions easier to tell apart, or offer fewer tools.",
    },
    "context_failure": {
        "name": "Context failure",
        "stage": "planning",
        "description": "The agent worked on a different item than the task named, or the context window overflowed.",
        "suggestion": "Restate key identifiers in the prompt, and shorten long histories.",
    },
    "invalid_structured_output": {
        "name": "Invalid structured output",
        "stage": "output",
        "description": "The output was not valid JSON, or broke the required schema.",
        "suggestion": "Use the provider's structured output mode, or validate and retry once.",
    },
    "unsupported_claim": {
        "name": "Unsupported claim",
        "stage": "output",
        "description": "The answer contains figures or IDs that appear in neither the task nor any tool result.",
        "suggestion": "Ask for answers based only on tool results, and add the grounded figures evaluator.",
    },
    "incomplete_execution": {
        "name": "Incomplete execution",
        "stage": "output",
        "description": "The agent ended before finishing, or used up its step limit.",
        "suggestion": "Check whether the step limit is realistic, and state what a finished answer looks like.",
    },
    "unclassified": {
        "name": "Unclassified",
        "stage": "unknown",
        "description": "The run failed its checks, but no rule explains it.",
        "suggestion": "Review the run by hand and record what you find.",
    },
}
PRIORITY = list(TAXONOMY)
# Working on the wrong item comes before the tool error it often leads to.
PRIORITY.remove("context_failure")
PRIORITY.insert(PRIORITY.index("tool_execution_failure"), "context_failure")
TERMINATION_ERRORS = {
    "provider_server",
    "provider_network",
    "provider_auth",
    "provider_bad_response",
    "provider_invalid_request",
    "internal_error",
    "interrupted",
    "invalid_response",
    "invalid_configuration",
    "invalid_input",
}


@dataclass
class Finding:
    category: str
    basis: str
    evidence: str
    span_id: str = ""
    tool: str = ""
    recovered: bool = False


def _ids(value: Any) -> set[str]:
    return {f for f in _figures(as_text(value)) if "-" in f and not f.startswith("-")}


def classify(
    run: Run, spans: Sequence[Span], evaluations: Sequence[Evaluation], criteria: dict[str, Any]
) -> list[Finding]:
    """Return findings with the most likely primary failure first."""
    tools = [s for s in spans if s.kind == "tool"]
    failed = run.status == "failed" or run.outcome == "fail"
    findings: list[Finding] = []

    if run.error_type == "timeout" or any(s.error_type in {"timeout", "provider_timeout"} for s in spans):
        slow = max(spans, key=lambda s: s.duration_ms or 0 if s.parent_span_id else -1, default=None)
        findings.append(
            Finding(
                "timeout",
                "observed",
                run.error_message or "A call timed out",
                slow.span_id if slow else "",
                recovered=not failed,
            )
        )

    exhausted = run.error_type.startswith("provider_") and run.error_type not in TERMINATION_ERRORS
    calls = max(1, run.model_calls + run.tool_calls)
    if run.error_type == "provider_context_length":
        findings.append(Finding("context_failure", "observed", run.error_message))
    elif exhausted or run.retries >= 3 or (run.retries >= 2 and run.retries / calls > 0.5):
        findings.append(
            Finding(
                "excessive_retries",
                "observed",
                f"{run.retries} retries across {calls} calls. {run.error_message}".strip(),
                next((s.span_id for s in spans if s.status == "error"), ""),
                recovered=not failed,
            )
        )
    if run.error_type in TERMINATION_ERRORS:
        findings.append(
            Finding(
                "unexpected_termination",
                "observed",
                run.error_message,
                next((s.span_id for s in reversed(spans) if s.status == "error" and s.parent_span_id), ""),
            )
        )

    counts = Counter((s.name, json.dumps(s.input, sort_keys=True, default=str)) for s in tools)
    for (name, _), count in counts.items():
        if count >= 3:
            last = [s for s in tools if s.name == name][-1]
            findings.append(
                Finding(
                    "repeated_actions",
                    "observed",
                    f"'{name}' was called {count} times with the same arguments",
                    last.span_id,
                    name,
                    recovered=not failed,
                )
            )

    kinds = {
        "invalid_arguments": "invalid_tool_arguments",
        "tool_error": "tool_execution_failure",
        "unknown_tool": "incorrect_tool_selection",
        "permission_denied": "action_blocked",
        "approval_rejected": "action_blocked",
    }
    seen: set[tuple[str, str]] = set()
    for index, span in enumerate(tools):
        category = kinds.get(span.error_type)
        if category is None and span.status == "error" and span.error_type != "timeout":
            category = "tool_execution_failure"
        if category is None or (category, span.name) in seen:
            continue
        seen.add((category, span.name))
        later_ok = any(t.name == span.name and t.status == "ok" for t in tools[index + 1 :])
        findings.append(
            Finding(category, "observed", span.error_message, span.span_id, span.name, later_ok or not failed)
        )

    expected = criteria.get("tools")
    if failed and expected is not None:
        used = [s.name for s in tools]
        unexpected = [n for n in used if n not in expected]
        if unexpected:
            span = next(s for s in tools if s.name == unexpected[0])
            findings.append(
                Finding(
                    "incorrect_tool_selection",
                    "observed",
                    f"Used {', '.join(sorted(set(unexpected)))}; the test case expects {', '.join(expected) or 'none'}",
                    span.span_id,
                    span.name,
                )
            )

    if failed:
        named = _ids(run.input)
        answered = bool(_figures(answer_text(run.output)))  # giving up early names nothing
        for span in tools:
            touched = _ids(span.input)
            sources = set().union(*[_ids(t.output) for t in tools if t.sequence < span.sequence] or [set()])
            stray = touched - named - sources
            if named and stray:
                findings.append(
                    Finding(
                        "context_failure",
                        "heuristic",
                        f"The task names {', '.join(sorted(named))}, but the call used {', '.join(sorted(stray))}",
                        span.span_id,
                        span.name,
                    )
                )
                break
        else:
            called = set().union(*[_ids(s.input) for s in tools] or [set()])
            seen_ids = called.union(*[_ids(s.output) for s in tools] or [set()])
            ignored = named - seen_ids
            if called and ignored and (answered or any(s.status == "error" for s in tools)):
                findings.append(
                    Finding(
                        "context_failure",
                        "heuristic",
                        f"The task names {', '.join(sorted(ignored))}, but no call used it",
                        tools[0].span_id,
                        tools[0].name,
                    )
                )

        broken = [e for e in evaluations if e.status == "scored" and e.passed is False]
        schema = [e for e in broken if "JSON" in e.explanation or "schema" in e.criteria.lower()]
        if run.error_type == "invalid_output" or schema:
            why = run.error_message if run.error_type == "invalid_output" else schema[0].explanation
            findings.append(Finding("invalid_structured_output", "observed", why))
        elif run.output is not None:
            loose = unsupported_figures(run.input, run.output, [s.output for s in tools])
            if loose:
                findings.append(
                    Finding(
                        "unsupported_claim",
                        "heuristic",
                        f"No source in the trace for: {', '.join(loose[:6])}",
                    )
                )
            elif answered and (contradicted := _contradicted(run, tools)):
                findings.append(Finding("unsupported_claim", "heuristic", contradicted))
        done = [s.name for s in tools if s.status == "ok"]
        missing = [t for t in expected or [] if t not in done]
        if run.error_type in {"max_steps", "empty_output"}:
            findings.append(Finding("incomplete_execution", "observed", run.error_message))
        elif run.status == "completed" and (missing or not _shares_words(run)):
            reason = f"Expected tools never succeeded: {', '.join(missing)}" if missing else "The answer has no result"
            findings.append(Finding("incomplete_execution", "heuristic", reason))
        if not [f for f in findings if not f.recovered]:
            findings.append(Finding("unclassified", "observed", "Failed its checks; no rule applies"))

    findings.sort(key=lambda f: (f.recovered, PRIORITY.index(f.category)))
    return findings


_STATE_FIELDS = ("status", "state", "decision", "result", "outcome")


def _contradicted(run: Run, tools: Sequence[Span]) -> str:
    """The task asks for a state, a tool gave it in one word, and the answer does not contain that word."""
    task, answer = as_text(run.input or "").casefold(), answer_text(run.output).casefold()
    for span in tools:
        if span.status != "ok" or not isinstance(span.output, dict):
            continue
        for name in _STATE_FIELDS:
            value = span.output.get(name)
            if isinstance(value, str) and value.isalpha() and name in task and value.casefold() not in answer:
                return f"'{span.name}' reported the {name} '{value}', and the answer does not say so"
    return ""


def _shares_words(run: Run) -> bool:
    """False when the answer repeats nothing specific from the task, which suggests it was abandoned."""
    named = _figures(as_text(run.input or ""))
    return not named or bool(named & _figures(answer_text(run.output))) or bool(_figures(answer_text(run.output)))
