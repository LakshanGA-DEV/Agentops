"""Checks on the evaluators themselves: agreement with people, repeatability, independence and change between versions."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import stats
from ..lab.metrics import settle, sign_flip_p
from ..models import Evaluation, Evaluator, EvaluatorVersion, HumanReview, Run

ENOUGH_PAIRS = 30


def validate_evaluator(db: Session, evaluator: Evaluator) -> dict[str, Any]:
    versions = list(
        db.scalars(
            select(EvaluatorVersion)
            .where(EvaluatorVersion.evaluator_id == evaluator.id)
            .order_by(EvaluatorVersion.number)
        )
    )
    ids = [v.id for v in versions]
    by_version: dict[str, list[Evaluation]] = defaultdict(list)
    query = select(Evaluation).where(Evaluation.evaluator_version_id.in_(ids), Evaluation.status == "scored")
    for e in db.scalars(query.order_by(Evaluation.run_id, Evaluation.repeat)):
        by_version[e.evaluator_version_id].append(e)

    humans: dict[str, dict[str, bool]] = defaultdict(dict)  # run -> reviewer -> verdict
    reviews = (
        select(HumanReview)
        .join(Run, Run.id == HumanReview.run_id)
        .where(Run.project_id == evaluator.project_id, HumanReview.passed.is_not(None))
        .order_by(HumanReview.created_at)
    )
    for r in db.scalars(reviews):
        humans[r.run_id][r.reviewer_id] = bool(r.passed)

    # A run where people disagree has no reference until someone adjudicates, so it is not used against the evaluator.
    reference = {run: next(iter(v.values())) for run, v in humans.items() if len(set(v.values())) == 1}
    rows, scores = [], {}
    for v in versions:
        mine = by_version[v.id]
        independent = [e for e in mine if not e.self_judged]
        first: dict[str, Evaluation] = {}
        repeats: dict[str, list[Evaluation]] = defaultdict(list)
        for e in independent:
            first.setdefault(e.run_id, e)
            repeats[e.run_id].append(e)
        pairs = [
            (reference[run], bool(e.passed)) for run, e in first.items() if run in reference and e.passed is not None
        ]
        repeated = [g for g in repeats.values() if len(g) > 1]
        spreads = [stats.stdev([e.score or 0.0 for e in g]) or 0.0 for g in repeated]
        scores[v.id] = {run: e.score for run, e in first.items() if e.score is not None}
        rows.append(
            {
                "version": v.number,
                "scored": len(mine),
                "self_judged": len(mine) - len(independent),
                "human_pairs": len(pairs),
                "agreement": sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
                "agreement_interval": stats.wilson(sum(a == b for a, b in pairs), len(pairs)),
                "kappa": stats.cohen_kappa(pairs),
                "enough_evidence": len(pairs) >= ENOUGH_PAIRS,
                "repeated_runs": len(repeated),
                "same_verdict_on_repeat": stats.mean([float(len({e.passed for e in g}) == 1) for g in repeated]),
                "score_spread_on_repeat": stats.mean(spreads),
                "judge_models": sorted({e.judge_model for e in mine if e.judge_model}),
            }
        )
    changes = []
    for before, after in zip(versions, versions[1:], strict=False):
        result = stats.paired_difference(scores[before.id], scores[after.id])
        if result:
            shared_runs = sorted(scores[before.id].keys() & scores[after.id].keys())
            p = sign_flip_p([scores[after.id][k] - scores[before.id][k] for k in shared_runs])
            changes.append({"from": before.number, "to": after.number, **result, "p": p})
    settle(changes)

    raters = sorted({r for v in humans.values() for r in v})
    between = []
    for a, b in combinations(raters, 2):
        shared = [(v[a], v[b]) for v in humans.values() if a in v and b in v]
        if shared:
            between.append((len(shared), stats.cohen_kappa(shared), sum(x == y for x, y in shared)))
    total = sum(n for n, _, _ in between)
    kappas = [(n, k) for n, k, _ in between if k is not None]
    return {
        "evaluator_id": evaluator.id,
        "versions": rows,
        "version_changes": changes,
        "reviewers": {
            "count": len(raters),
            "shared_judgements": total,
            "agreement": sum(s for _, _, s in between) / total if total else None,
            "mean_kappa": sum(n * k for n, k in kappas) / sum(n for n, _ in kappas) if kappas else None,
        },
        "needs_adjudication": [run for run, v in humans.items() if len(set(v.values())) > 1][:50],
        "notes": [
            f"Agreement from fewer than {ENOUGH_PAIRS} reviewed runs is too uncertain to rely on.",
            "Scores that a model gave to its own output are counted but left out of every agreement figure.",
            "Agreement with people shows consistency with these reviewers. It does not prove that either is right.",
        ],
    }
