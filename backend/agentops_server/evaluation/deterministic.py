"""Deterministic evaluators: the same run always gets the same score."""

from __future__ import annotations

import difflib
import json
import math
import re
from typing import Any, Literal

from pydantic import Field, field_validator

from .. import schemas
from ..redaction import REGEX_TIMEOUT, compile_custom
from . import figures
from .base import EvalContext, EvalResult, Evaluator, StrictConfig, register


def as_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)


def answer_text(output: Any) -> str:
    """The answer of a run as text. An agent may answer with the number 0 or with false, and only None is no answer."""
    return "" if output is None else as_text(output)


def as_json(value: Any) -> Any:
    """Parse text as JSON, tolerating a Markdown code fence around it. Raises ValueError."""
    if not isinstance(value, str):
        return value
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", value, re.DOTALL)
    return json.loads(fenced[1] if fenced else value)


def normalise(value: Any) -> str:
    return re.sub(r"\s+", " ", as_text(value)).strip().rstrip(".!").casefold()


@register
class ExactMatch(Evaluator):
    type = "exact_match"
    title = "Exact match"
    description = "The output must equal the expected output."

    class Config(StrictConfig):
        ignore_case: bool = False
        ignore_whitespace: bool = True

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        if ctx.expected is None:
            return EvalResult.skipped("The test case has no expected output")
        actual, expected = answer_text(ctx.output), as_text(ctx.expected)
        if config.ignore_whitespace:
            actual, expected = " ".join(actual.split()), " ".join(expected.split())
        if config.ignore_case:
            actual, expected = actual.casefold(), expected.casefold()
        same = actual == expected
        return EvalResult(
            float(same),
            "Output equals the expected output" if same else "Output differs from the expected output",
            "Output equals expected output",
            {"expected": expected[:500], "actual": actual[:500]},
        )


@register
class StringSimilarity(Evaluator):
    type = "string_similarity"
    title = "String similarity"
    description = "Similarity between output and expected output, from 0 to 1 (Ratcliff/Obershelp)."
    default_threshold = 0.8

    def evaluate(self, ctx: EvalContext, config: StrictConfig) -> EvalResult:
        if ctx.expected is None:
            return EvalResult.skipped("The test case has no expected output")
        a, b = normalise(answer_text(ctx.output))[:20_000], normalise(ctx.expected)[:20_000]
        ratio = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
        return EvalResult(round(ratio, 4), f"Texts are {ratio:.0%} similar", "Similarity to expected output")


@register
class ExpectedOutput(Evaluator):
    type = "expected_output"
    title = "Expected output"
    description = "Compares meaningfully: numbers with a tolerance, JSON by structure, text ignoring case and spacing."

    class Config(StrictConfig):
        numeric_tolerance: float = Field(0.01, ge=0)
        mode: Literal["equals", "contains"] = "equals"

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        if ctx.expected is None:
            return EvalResult.skipped("The test case has no expected output")
        output, expected = ctx.output, ctx.expected
        evidence = {"expected": as_text(expected)[:500], "actual": answer_text(output)[:500]}
        if isinstance(expected, (dict, list)):
            try:
                ok = _same(as_json(output), expected, config.numeric_tolerance)
            except ValueError:
                return EvalResult(0.0, "Output is not valid JSON", "Same structure and values", evidence)
            return EvalResult(float(ok), "JSON values match" if ok else "JSON values differ", "Same JSON", evidence)
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            found = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", answer_text(output).replace(",", ""))]
            ok = any(abs(n - expected) <= config.numeric_tolerance for n in found)
            return EvalResult(
                float(ok), f"Expected {expected}; numbers found: {found[:10]}", "Contains expected number", evidence
            )
        a, b = normalise(answer_text(output)), normalise(expected)
        ok = b in a if config.mode == "contains" else a == b or _same_number(output, b)
        return EvalResult(float(ok), "Matches" if ok else "Does not match", f"Text {config.mode}", evidence)


def _same_number(output: Any, expected: str) -> bool:
    """An agent that answers with the JSON number 1.0 means the label 1. Text stays text: "1.0" is not "1"."""
    if isinstance(output, bool) or not isinstance(output, (int, float)):
        return False
    try:
        return float(expected) == output
    except ValueError:
        return False


def _same(a: Any, b: Any, tolerance: float) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, abs_tol=tolerance, rel_tol=0)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k], tolerance) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y, tolerance) for x, y in zip(a, b, strict=True))
    return bool(a == b)


@register
class JsonSchemaValid(Evaluator):
    type = "json_schema"
    title = "JSON schema"
    description = "The output must be JSON that satisfies a schema, from the evaluator or from the test case."

    class Config(StrictConfig):
        json_schema: dict[str, Any] | None = None

        @field_validator("json_schema")
        @classmethod
        def _valid(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
            if value and (message := schemas.problem(value)):
                raise ValueError(f"not a valid JSON Schema: {message}")
            return value

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        schema = ctx.criteria.get("json_schema") or config.json_schema
        if not schema:
            return EvalResult.skipped("No schema on the test case or the evaluator")
        try:
            value = as_json(ctx.output)
        except ValueError as exc:
            return EvalResult(0.0, f"Output is not valid JSON: {exc}", "Valid JSON matching the schema")
        try:
            errors = [
                f"{'.'.join(map(str, e.absolute_path)) or 'root'}: {e.message}"
                for e in schemas.validator(schema).iter_errors(value)
            ]
        except Exception as exc:  # a reference that does not resolve inside the schema
            errors = [f"The schema cannot be used: {str(exc)[:200]}"]
        return EvalResult(
            float(not errors),
            errors[0][:300] if errors else "Output satisfies the schema",
            "Valid JSON matching the schema",
            errors[:10] or None,
        )


@register
class RegexMatch(Evaluator):
    type = "regex"
    title = "Regular expression"
    description = "The output must match (or must not match) a pattern."

    class Config(StrictConfig):
        pattern: str = ""
        must_match: bool = True

        @field_validator("pattern")
        @classmethod
        def _compiles(cls, value: str) -> str:
            if value:
                compile_custom(value)
            return value

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        pattern = ctx.criteria.get("regex") or config.pattern
        if not pattern:
            return EvalResult.skipped("No pattern on the test case or the evaluator")
        try:
            match = compile_custom(pattern).search(answer_text(ctx.output), timeout=REGEX_TIMEOUT)
        except ValueError as exc:
            return EvalResult.error(str(exc))
        except TimeoutError:
            return EvalResult.error("The pattern took too long to run")
        ok = bool(match) == config.must_match
        found = f"Found '{match.group()[:120]}'" if match else "No match"
        want = "matches" if config.must_match else "does not match"
        return EvalResult(float(ok), found, f"Output {want} /{pattern[:120]}/")


@register
class RequiredFields(Evaluator):
    type = "required_fields"
    title = "Required fields"
    description = "The JSON output must contain these fields. Scores the share that is present and not empty."

    class Config(StrictConfig):
        fields: list[str] = Field(default_factory=list, description="Dotted paths, for example customer.name")

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        wanted = ctx.criteria.get("required_fields") or config.fields
        if not wanted:
            return EvalResult.skipped("No required fields on the test case or the evaluator")
        try:
            value = as_json(ctx.output)
        except ValueError:
            return EvalResult(0.0, "Output is not valid JSON", f"Fields: {', '.join(wanted)}")
        missing = [f for f in wanted if get_path(value, f) in (None, "", [], {})]
        score = 1 - len(missing) / len(wanted)
        return EvalResult(
            round(score, 4),
            f"Missing: {', '.join(missing)}" if missing else "All required fields are present",
            f"Fields: {', '.join(wanted)}",
        )


@register
class ToolSequence(Evaluator):
    type = "tool_sequence"
    title = "Tool sequence"
    description = "Checks which tools were called, and in what order, against the test case or the evaluator."

    class Config(StrictConfig):
        tools: list[str] = Field(default_factory=list)
        mode: Literal["exact", "in_order", "any_order"] = "in_order"
        successful_only: bool = True

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        expected = ctx.criteria.get("tools")
        if expected is None:
            expected = config.tools
            if not expected:
                return EvalResult.skipped("No expected tools on the test case or the evaluator")
        mode = ctx.criteria.get("tools_mode", config.mode)
        actual = [c["name"] for c in ctx.tool_calls if not config.successful_only or c["status"] == "ok"]
        if mode == "exact":
            hits = len(expected) if actual == expected else _lcs(actual, expected)
            score = 1.0 if actual == expected else min(0.99, hits / max(len(expected), len(actual), 1))
        elif mode == "in_order":
            score = _lcs(actual, expected) / len(expected) if expected else 1.0
        else:
            remaining = list(actual)
            hits = 0
            for name in expected:
                if name in remaining:
                    remaining.remove(name)
                    hits += 1
            score = hits / len(expected) if expected else 1.0
        return EvalResult(
            round(score, 4),
            f"Expected {' → '.join(expected) or 'no tools'}; observed {' → '.join(actual) or 'no tools'}",
            f"Tool calls, {mode.replace('_', ' ')}",
            {"expected": expected, "observed": actual},
        )


def _lcs(a: list[str], b: list[str]) -> int:
    row = [0] * (len(b) + 1)
    for x in a:
        previous = 0
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], previous + 1 if x == y else max(row[j], row[j - 1])
    return row[-1]


OPERATORS = {
    "contains",
    "not_contains",
    "equals",
    "not_equals",
    "matches",
    "gt",
    "gte",
    "lt",
    "lte",
    "exists",
    "one_of",
}


class Rule(StrictConfig):
    field: str = "output"
    op: str = "contains"
    value: Any = None
    weight: float = Field(1.0, gt=0)
    label: str = ""

    @field_validator("op")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in OPERATORS:
            raise ValueError(f"unknown operator '{value}'; use one of {', '.join(sorted(OPERATORS))}")
        return value


_MISSING = object()


def get_path(value: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def _field(ctx: EvalContext, name: str) -> Any:
    if name.startswith("output."):
        try:
            return get_path(as_json(ctx.output), name[7:])
        except ValueError:
            return None
    names = [c["name"] for c in ctx.tool_calls]
    known: dict[str, Any] = {
        "output": as_text(ctx.output) if ctx.output is not None else None,
        "status": ctx.status,
        "error_type": ctx.error_type or None,
        "duration_ms": ctx.duration_ms,
        "cost_usd": ctx.cost_usd,
        "retries": ctx.retries,
        "input_tokens": ctx.input_tokens,
        "output_tokens": ctx.output_tokens,
        "tools": names,
        "tool_count": len(names),
        "tool_errors": sum(c["status"] == "error" for c in ctx.tool_calls),
    }
    return known.get(name, _MISSING)


def check_rule(ctx: EvalContext, rule: Rule) -> tuple[bool, str]:
    actual, want = _field(ctx, rule.field), rule.value
    if actual is _MISSING:
        return False, f"unknown field '{rule.field}'"
    try:
        match rule.op:
            case "exists":
                ok = (actual is not None) == (want is not False)
            case "equals":
                ok = _same(actual, want, 1e-9) or (isinstance(actual, str) and normalise(actual) == normalise(want))
            case "not_equals":
                ok = not check_rule(ctx, rule.model_copy(update={"op": "equals"}))[0]
            case "contains" | "not_contains":
                found = (
                    str(want).casefold() in actual.casefold()
                    if isinstance(actual, str)
                    else actual is not None and want in actual
                )
                ok = found == (rule.op == "contains")
            case "matches":
                ok = bool(compile_custom(str(want)).search(as_text(actual or ""), timeout=REGEX_TIMEOUT))
            case "one_of":
                ok = actual in want
            case _:
                if actual is None:
                    return False, f"{rule.field} is not available"
                a, b = float(actual), float(want)
                ok = {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[rule.op]
    except (TypeError, ValueError, TimeoutError) as exc:
        return False, f"{rule.field} could not be compared: {exc}"
    shown = as_text(actual) if actual is not None else "nothing"
    return ok, f"{rule.field} was {shown[:120]}"


def score_rules(ctx: EvalContext, rules: list[Rule], mode: str) -> EvalResult:
    outcomes = [(rule, *check_rule(ctx, rule)) for rule in rules]
    passed = [o for o in outcomes if o[1]]
    if mode == "any":
        score = float(bool(passed))
    elif mode == "weighted":
        score = sum(o[0].weight for o in passed) / sum(r.weight for r in rules)
    else:
        score = float(len(passed) == len(rules))
    evidence = [
        {"rule": r.label or f"{r.field} {r.op} {as_text(r.value)[:80]}", "passed": ok, "observed": why}
        for r, ok, why in outcomes
    ]
    return EvalResult(round(score, 4), f"{len(passed)} of {len(rules)} rules passed", f"Rules, {mode}", evidence)


@register
class RuleBased(Evaluator):
    type = "rules"
    title = "Rules"
    description = "A list of conditions on the output, tools, latency, cost, retries or errors."

    class Config(StrictConfig):
        mode: Literal["all", "any", "weighted"] = "all"
        rules: list[Rule] = Field(min_length=1)

    config_model = Config

    def evaluate(self, ctx: EvalContext, config: Config) -> EvalResult:
        return score_rules(ctx, config.rules, config.mode)


@register
class TaskAssertions(Evaluator):
    type = "task_assertions"
    title = "Task assertions"
    description = "Runs the assertions stored on each test case, so every task can have its own checks."

    def evaluate(self, ctx: EvalContext, config: StrictConfig) -> EvalResult:
        raw = ctx.criteria.get("assertions")
        if not raw:
            return EvalResult.skipped("The test case has no assertions")
        try:
            rules = [Rule.model_validate(r) for r in raw]
        except ValueError as exc:
            return EvalResult.error(f"Invalid assertion on the test case: {exc}")
        return score_rules(ctx, rules, "all")


@register
class Grounded(Evaluator):
    type = "grounded_figures"
    title = "Grounded figures"
    description = (
        "Every number, time and ID in the output must appear in the input or in a tool result. Reads 6 PM as 18:00, "
        "eight as 8 and 12.5 as a rounded 12.4987."
    )

    def evaluate(self, ctx: EvalContext, config: StrictConfig) -> EvalResult:
        unsupported = unsupported_figures(ctx.input, ctx.output, [c["output"] for c in ctx.tool_calls])
        total = len({f.text for _, f in figures.find(answer_text(ctx.output))})
        if not total:
            return EvalResult.skipped("The output contains no numbers or IDs")
        return EvalResult(
            round(1 - len(unsupported) / total, 4),
            f"Not found in any source: {', '.join(unsupported)}" if unsupported else "Every figure has a source",
            "Figures trace back to the input or a tool result",
            {"unsupported": unsupported, "figures_checked": total},
        )


_FIGURE = re.compile(r"[A-Z]{2,}-\d+|(?<![\w.])\d+(?:[.,]\d+)*")


def _figures(text: str) -> set[str]:
    out = set()
    for token in _FIGURE.findall(text):
        cleaned = token.replace(",", "")
        try:
            out.add(f"{float(cleaned):g}")
        except ValueError:
            out.add(token)
    return out


def unsupported_figures(task: Any, output: Any, sources: list[Any]) -> list[str]:
    """Figures in the output that neither the task nor a source contains, as they were written, in order."""
    given = [as_text(v) for v in (task, *sources) if v is not None]
    return list(dict.fromkeys(f.text for _, f in figures.unsupported(answer_text(output), given)))
