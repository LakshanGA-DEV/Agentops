"""What happens after a run ends: evaluation, outcome, failure classification and alerts."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..evaluation import REGISTRY, EvalContext
from ..jobs import emit, notify
from ..models import (
    Agent,
    Evaluation,
    Evaluator,
    EvaluatorVersion,
    Failure,
    PriceVersion,
    Project,
    Run,
    Span,
    TestCase,
)
from ..pricing import current_prices, estimate_cost, find_price
from ..redaction import sanitize_payload
from ..reliability import TAXONOMY, classify
from .runtime import resolve_adapter


def allocate_numbers(db: Session, project_id: str, count: int) -> int:
    """Reserve `count` consecutive run numbers and return the first. Atomic on SQLite and PostgreSQL."""
    last = db.execute(
        update(Project)
        .where(Project.id == project_id)
        .values(run_counter=Project.run_counter + count)
        .returning(Project.run_counter)
        .execution_options(synchronize_session=False)
    ).scalar_one()
    return last - count + 1


def eval_context(db: Session, run: Run, case: TestCase | None, repeat: int = 0) -> EvalContext:
    spans = db.scalars(select(Span).where(Span.run_id == run.id, Span.kind == "tool").order_by(Span.sequence))
    return EvalContext(
        run_id=run.id,
        input=run.input,
        output=run.output,
        expected=case.expected if case else run.meta.get("expected"),
        criteria=case.criteria if case else run.meta.get("criteria", {}),
        tool_calls=[
            {"name": s.name, "arguments": s.input, "status": s.status, "output": s.output, "span_id": s.span_id}
            for s in spans
        ],
        status=run.status,
        error_type=run.error_type,
        duration_ms=run.duration_ms,
        cost_usd=run.cost_usd,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        retries=run.retries,
        repeat=repeat,
        seed=run.seed or 0,
        resolve_adapter=lambda provider, credential: resolve_adapter(db, run.project_id, provider, credential),
    )


def evaluate_run(
    db: Session, run: Run, version: EvaluatorVersion, repeat: int = 0, case: TestCase | None = None
) -> Evaluation:
    evaluator = db.get(Evaluator, version.evaluator_id)
    assert evaluator is not None
    implementation = REGISTRY.get(evaluator.type)
    record = Evaluation(
        run_id=run.id,
        evaluator_version_id=version.id,
        evaluator_name=evaluator.name,
        repeat=repeat,
        nature=implementation.nature if implementation else "objective",
    )
    if implementation is None:
        record.status, record.explanation = "error", f"The evaluator plugin '{evaluator.type}' is not installed"
        db.add(record)
        return record
    if case is None and run.test_case_id:
        case = db.get(TestCase, run.test_case_id)
    result = implementation.evaluate(
        eval_context(db, run, case, repeat), implementation.config_model.model_validate(version.config)
    )
    record.status, record.score = result.status, result.score
    record.passed = None if result.score is None else result.score >= version.threshold
    project = db.get(Project, run.project_id)
    settings = project.settings if project else {}
    record.criteria, record.explanation = result.criteria, str(sanitize_payload(result.explanation, settings))
    record.evidence = sanitize_payload(result.evidence, settings)
    if result.judge_model:
        record.self_judged = (result.judge_provider, version.config.get("model")) == (run.provider, run.model)
        record.judge_provider, record.judge_model = result.judge_provider, result.judge_model
        prices: PriceVersion | None = current_prices(db, run.project_id)
        record.cost_usd = estimate_cost(
            find_price(prices, result.judge_provider, result.judge_model), *result.judge_tokens
        )
    db.add(record)
    return record


def set_outcome(db: Session, run: Run) -> None:
    """Only objective evaluators and execution errors decide the outcome. A judge's opinion never does."""
    if run.status not in {"completed", "failed"}:
        return
    if run.status == "failed":
        run.outcome = "fail"
        return
    db.flush()
    rows = db.scalars(select(Evaluation).where(Evaluation.run_id == run.id, Evaluation.nature == "objective"))
    latest: dict[str, Evaluation] = {}
    for row in rows:
        if row.status == "scored":
            current = latest.get(row.evaluator_version_id)
            if current is None or row.created_at >= current.created_at:
                latest[row.evaluator_version_id] = row
    if latest:
        run.outcome = "pass" if all(e.passed for e in latest.values()) else "fail"
    else:
        run.outcome = "unscored"


def record_failures(db: Session, run: Run) -> None:
    db.execute(delete(Failure).where(Failure.run_id == run.id))
    spans = list(db.scalars(select(Span).where(Span.run_id == run.id).order_by(Span.sequence)))
    evaluations = list(db.scalars(select(Evaluation).where(Evaluation.run_id == run.id)))
    case = db.get(TestCase, run.test_case_id) if run.test_case_id else None
    criteria: dict[str, Any] = case.criteria if case else run.meta.get("criteria", {})
    findings = classify(run, spans, evaluations, criteria)
    run.primary_failure = findings[0].category if findings and not findings[0].recovered else ""
    for index, f in enumerate(findings):
        db.add(
            Failure(
                project_id=run.project_id,
                run_id=run.id,
                category=f.category,
                basis=f.basis,
                is_primary=index == 0 and not f.recovered,
                recovered=f.recovered,
                span_id=f.span_id,
                tool=f.tool,
                evidence=f.evidence[:1000],
            )
        )


def finalize_run(db: Session, run: Run, evaluator_version_ids: list[str], *, alert: bool = True) -> None:
    db.flush()
    if run.status == "completed":
        for version_id in evaluator_version_ids:
            version = db.get(EvaluatorVersion, version_id)
            if version is not None:
                evaluate_run(db, run, version)
    set_outcome(db, run)
    record_failures(db, run)
    if alert and run.status == "failed":
        project, agent = db.get(Project, run.project_id), db.get(Agent, run.agent_id)
        assert project is not None and agent is not None
        label = TAXONOMY.get(run.primary_failure, {}).get("name", "Failed")
        notify(db, project, "run_failed", f"{agent.name} run #{run.number}: {label}", f"/traces/{run.id}")
        emit(
            db,
            project.id,
            "run.failed",
            {"run_id": run.id, "number": run.number, "agent": agent.name, "failure": run.primary_failure},
        )
