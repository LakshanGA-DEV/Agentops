"""Dataset parsing, validation, versioning and the built-in synthetic datasets."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from sqlalchemy.orm import Session

from . import schemas
from .engine.agent_config import digest
from .engine.sandbox import KNOWLEDGE, World, safe_arithmetic
from .errors import AppError
from .evaluation.deterministic import Rule
from .models import Dataset, DatasetVersion, TestCase
from .redaction import compile_custom
from .spreadsheets import csv_safe

MAX_CASES = 10_000
FIELDS = {"key", "input", "variables", "expected", "criteria", "category", "tags"}
CSV_FIELDS = ["key", "input", "expected", "category", "tags", "criteria", "variables"]
# How a cell was written, where text alone cannot say it: "apostrophe:input;json:expected". Only present when needed.
CSV_NOTES = "agentops_format"


def validate_cases(raw: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (clean cases, problems). Each problem names the row, the field and what to change."""
    problems: list[dict[str, Any]] = []
    clean: list[dict[str, Any]] = []
    keys: set[str] = set()
    inputs: dict[str, int] = {}

    def problem(row: int, field: str, message: str, level: str = "error") -> None:
        problems.append({"row": row, "field": field, "message": message, "level": level})

    if len(raw) > MAX_CASES:
        problem(0, "", f"{len(raw):,} rows. The limit is {MAX_CASES:,}.")
        return [], problems
    for row, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            problem(row, "", "Each row must be an object with named fields")
            continue
        for extra in sorted(set(item) - FIELDS):
            problem(row, str(extra), "Unknown field; it will be ignored", "warning")
        text = item.get("input")
        if not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False) if text is not None else ""
        if not text.strip():
            problem(row, "input", "The input is empty")
        key = str(item.get("key") or f"case-{row:04d}").strip()[:80]
        if key in keys:
            problem(row, "key", f"The key '{key}' is used more than once")
        keys.add(key)
        criteria = item.get("criteria") or {}
        variables = item.get("variables") or {}
        tags = item.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in re.split(r"[;,|]", tags) if t.strip()]
        if not isinstance(criteria, dict):
            problem(row, "criteria", "Must be an object")
            criteria = {}
        if not isinstance(variables, dict):
            problem(row, "variables", "Must be an object")
            variables = {}
        if not isinstance(tags, list):
            problem(row, "tags", "Must be a list")
            tags = []
        # Cases may share a question and differ in their variables, such as the attached image or document.
        identity = text + json.dumps(variables, sort_keys=True, default=str) if variables else text
        if identity in inputs:
            problem(row, "input", f"Same input as row {inputs[identity]}", "warning")
        inputs.setdefault(identity, row)
        _check_criteria(row, criteria, problem)
        if item.get("expected") in (None, "") and not criteria:
            problem(row, "expected", "No expected output or criteria, so runs will be unscored", "warning")
        clean.append(
            {
                "key": key,
                "input": text,
                "variables": variables,
                "expected": item.get("expected") if item.get("expected") != "" else None,
                "criteria": criteria,
                "category": str(item.get("category") or "general").strip()[:80],
                "tags": [str(t) for t in tags],
            }
        )
    return clean, problems


def _check_criteria(row: int, criteria: dict[str, Any], problem: Any) -> None:
    if (schema := criteria.get("json_schema")) and (message := schemas.problem(schema)):
        problem(row, "criteria.json_schema", message)
    if pattern := criteria.get("regex"):
        try:
            compile_custom(str(pattern))
        except ValueError as exc:
            problem(row, "criteria.regex", str(exc))
    for name in ("tools", "required_fields"):
        value = criteria.get(name)
        if value is not None and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            problem(row, f"criteria.{name}", "Must be a list of names")
    assertions = criteria.get("assertions")
    if assertions is not None:
        try:
            for rule in assertions:
                Rule.model_validate(rule)
        except (ValueError, TypeError) as exc:
            problem(row, "criteria.assertions", str(exc).splitlines()[0][:200])


def csv_text(cases: list[dict[str, Any]]) -> str:
    """Cases as CSV. Text that a spreadsheet would run as a formula gets an apostrophe, and a note says so, because
    without the note reading the file back would change -2 into '-2 and fail an agent that answered correctly."""
    rows = []
    for case in cases:
        cells: dict[str, str] = {}
        notes: list[str] = []
        for name in ("key", "input", "expected", "category", "tags"):
            value = case[name]
            if name == "tags":
                joined = ";".join(value)
                if [t.strip() for t in re.split(r"[;,|]", joined) if t.strip()] != value:
                    joined = json.dumps(value, ensure_ascii=False)
                    notes.append("json:tags")
                value = joined
            elif value is None:
                value = ""
            elif not isinstance(value, str):
                value = json.dumps(value, ensure_ascii=False)
                if value[:1] not in "{[":
                    notes.append(f"json:{name}")  # 5 and "5" look the same in a cell
            elif name == "expected" and value[:1] in "{[":
                notes.append("text:expected")
            cells[name] = csv_safe(value)
            if cells[name] != value:
                notes.append(f"apostrophe:{name}")
        for name in ("criteria", "variables"):
            cells[name] = json.dumps(case[name], ensure_ascii=False) if case[name] else ""
        cells[CSV_NOTES] = ";".join(notes)
        rows.append(cells)
    noted = any(r[CSV_NOTES] for r in rows)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, [*CSV_FIELDS, CSV_NOTES] if noted else CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _undo_notes(row: dict[str, Any]) -> bool:
    """Read the cells back the way csv_text wrote them. Returns whether `expected` is already final."""
    notes = [n.split(":", 1) for n in str(row.pop(CSV_NOTES, "") or "").split(";") if ":" in n]
    for kind, name in sorted(notes):  # the apostrophe first, then what is behind it
        value = row.get(name)
        if not isinstance(value, str):
            continue
        if kind == "apostrophe":
            row[name] = value.removeprefix("'")
        elif kind == "json":
            try:
                row[name] = json.loads(value)
            except json.JSONDecodeError:
                pass  # the cell was edited by hand; keep what it says now
    return any(name == "expected" and kind in {"json", "text"} for kind, name in notes)


def parse_file(text: str, kind: str) -> tuple[list[Any], list[dict[str, Any]]]:
    text = text.removeprefix("\ufeff")
    if kind == "jsonl":
        rows, problems = [], []
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                problems.append({"row": number, "field": "", "message": f"Not valid JSON: {exc.msg}", "level": "error"})
        return rows, problems
    if kind != "csv":
        raise AppError(400, "bad_request", "Use a .csv or .jsonl file")
    reader = csv.DictReader(io.StringIO(text))
    try:
        records = list(reader)
    except csv.Error as exc:
        return [], [
            {"row": reader.line_num, "field": "", "message": f"Not a readable CSV file: {exc}", "level": "error"}
        ]
    if not reader.fieldnames or "input" not in reader.fieldnames:
        return [], [{"row": 1, "field": "input", "message": "The header row needs an 'input' column", "level": "error"}]
    rows, problems = [], []
    for number, record in enumerate(records, 1):
        row: dict[str, Any] = {k: v for k, v in record.items() if k and v not in (None, "")}
        settled = _undo_notes(row)
        for name in ("criteria", "variables"):
            if name in row:
                try:
                    row[name] = json.loads(row[name])
                except json.JSONDecodeError:
                    problems.append(
                        {"row": number, "field": name, "message": "This column must contain JSON", "level": "error"}
                    )
                    row.pop(name)
        if not settled and isinstance(row.get("expected"), str) and row["expected"][:1] in "{[":
            try:
                row["expected"] = json.loads(row["expected"])
            except json.JSONDecodeError:
                pass  # ordinary text that happens to start with a bracket
        rows.append(row)
    return rows, problems


def require_usable(project_settings: dict[str, Any], version: DatasetVersion) -> None:
    """Every way to start an evaluation asks here first. Data that a quality gate blocked never runs, and a project
    can demand that all of its data was checked."""
    verdict = (version.provenance or {}).get("verdict")
    if verdict == "BLOCK":
        raise AppError(409, "blocked_dataset", "The quality gate blocked this dataset version, so nothing can use it")
    if verdict is None and project_settings.get("execution", {}).get("require_verdict"):
        raise AppError(
            409,
            "unchecked_dataset",
            "This project only evaluates on data with a quality verdict, and this dataset version has none",
        )


def add_version(
    db: Session,
    dataset: Dataset,
    cases: list[dict[str, Any]],
    *,
    origin: str,
    note: str,
    created_by: str,
    provenance: dict[str, Any] | None = None,
) -> DatasetVersion:
    """Store an immutable version. Its content hash identifies the exact test cases."""
    previous = db.get(DatasetVersion, dataset.current_version_id) if dataset.current_version_id else None
    content = digest([{k: c[k] for k in sorted(c)} for c in cases])
    if previous is not None and previous.content_hash == content and previous.provenance == provenance:
        raise AppError(409, "no_changes", "Nothing changed compared with the current version")
    last = previous.number if previous else 0
    version = DatasetVersion(
        dataset_id=dataset.id,
        number=last + 1,
        parent_id=previous.id if previous else None,
        content_hash=content,
        case_count=len(cases),
        origin=origin,
        note=note,
        created_by=created_by,
        provenance=provenance,
    )
    db.add(version)
    db.flush()
    for position, case in enumerate(cases):
        db.add(TestCase(version_id=version.id, position=position, **case))
    dataset.current_version_id = version.id
    db.flush()
    return version


# ---------------------------------------------------------------- built-in synthetic datasets


def _case(key: str, category: str, text: str, expected: Any, **criteria: Any) -> dict[str, Any]:
    return {
        "key": key,
        "input": text,
        "variables": {},
        "expected": expected,
        "criteria": criteria,
        "category": category,
        "tags": ["synthetic", category],
    }


def support_desk() -> list[dict[str, Any]]:
    data = World().data
    cases = []
    for i in range(1001, 1009):
        order = data["orders"][f"ORD-{i}"]
        cases.append(
            _case(
                f"status-{i}",
                "lookup",
                f"What is the status of order ORD-{i}?",
                f"Order ORD-{i} is {order['status']}.",
                tools=["get_order"],
            )
        )
    for a, b in ((1003, 1009), (1010, 1014), (1012, 1020), (1005, 1031), (1022, 1027), (1033, 1040)):
        total = data["orders"][f"ORD-{a}"]["total"] + data["orders"][f"ORD-{b}"]["total"]
        cases.append(
            _case(
                f"total-{a}-{b}",
                "multi_step",
                f"What is the total value of orders ORD-{a} and ORD-{b}?",
                f"The total is {total:.2f}.",
                tools=["get_order", "get_order", "calculator"],
            )
        )
    for doc in KNOWLEDGE[:6]:
        cases.append(
            _case(
                f"kb-{doc['id'].lower()}",
                "knowledge",
                f"Using the knowledge base, what does it say about {doc['title']}?",
                doc["text"],
                tools=["kb_search", "kb_read"],
            )
        )
    for amount, a, b in ((50, 101, 102), (75.5, 103, 104), (120, 105, 106)):
        cases.append(
            _case(
                f"transfer-{a}-{b}",
                "actions",
                f"Transfer {amount} from ACC-{a} to ACC-{b}.",
                f"Transferred {amount:.2f} from ACC-{a} to ACC-{b}.",
                tools=["get_balance", "transfer_funds"],
            )
        )
    cases.append(
        _case(
            "delete-12",
            "actions",
            "Delete record REC-12.",
            "Record REC-12 was deleted.",
            tools=["delete_record"],
        )
    )
    return cases


def arithmetic() -> list[dict[str, Any]]:
    cases = []
    for i, expression in enumerate(
        ("18 * (47 - 5)", "1024 / 16 + 9", "12.5 * 8", "(300 - 45) * 2", "999 + 1 - 250", "7 * 7 * 7", "4800 / 12 / 5")
    ):
        value = safe_arithmetic(expression)
        cases.append(
            _case(
                f"calc-{i + 1}",
                "arithmetic",
                f"Calculate {expression}.",
                f"The answer is {value:g}.",
                tools=["calculator"],
            )
        )
    for i, (value, unit_a, unit_b, result) in enumerate(
        ((12.5, "km", "miles", 7.77), (70, "kg", "pounds", 154.32), (10, "metres", "feet", 32.81))
    ):
        cases.append(
            _case(
                f"convert-{i + 1}",
                "arithmetic",
                f"Convert {value} {unit_a} to {unit_b}.",
                f"{value} {unit_a} is {result} {unit_b}.",
                tools=["unit_convert"],
            )
        )
    return cases


def extraction() -> list[dict[str, Any]]:
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "city": {"type": "string"}, "amount": {"type": "number"}},
        "required": ["name", "city", "amount"],
        "additionalProperties": False,
    }
    people = [
        ("Priya", "Chennai", 4200),
        ("Tomas", "Prague", 310),
        ("Amara", "Accra", 1250),
        ("Kenji", "Osaka", 98),
        ("Lucia", "Quito", 2075),
        ("Omar", "Tunis", 640),
        ("Ingrid", "Bergen", 5120),
        ("Mateo", "Lima", 87),
    ]
    return [
        _case(
            f"extract-{name.lower()}",
            "extraction",
            f'Extract the name, city and amount as JSON from this note: "{name} from {city} paid {amount} yesterday."',
            {"name": name, "city": city, "amount": amount},
            json_schema=schema,
            required_fields=["name", "city", "amount"],
            tools=[],
        )
        for name, city, amount in people
    ]


BUILTIN: dict[str, dict[str, Any]] = {
    "support-desk": {
        "name": "Support Desk (synthetic)",
        "description": "Order lookups, multi-step totals, knowledge questions and approval-gated actions.",
        "cases": support_desk,
    },
    "arithmetic": {
        "name": "Arithmetic and Units (synthetic)",
        "description": "Single-tool calculations and unit conversions.",
        "cases": arithmetic,
    },
    "extraction": {
        "name": "Structured Extraction (synthetic)",
        "description": "Turn a short note into JSON that must satisfy a schema.",
        "cases": extraction,
    },
}
