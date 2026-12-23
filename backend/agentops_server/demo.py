"""Builds a demonstration project by really executing synthetic agents. Nothing here writes a metric directly."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import datasets, security_suite
from .db import session_scope, utcnow
from .engine.agent_config import AgentConfig
from .engine.benchmarks import create_benchmark, execute_benchmark
from .engine.runs import create_run, execute_run
from .lab import harness
from .lab import suites as lab_suites
from .lab.suites import install_suite
from .models import (
    Agent,
    AgentVersion,
    Dataset,
    DatasetVersion,
    Evaluator,
    EvaluatorVersion,
    Experiment,
    ModelProfile,
    PriceVersion,
    Project,
    Prompt,
    PromptVersion,
)
from .pricing import SYNTHETIC_PRICES

log = logging.getLogger("agentops.demo")

DEMO_NAME = "Demo project (synthetic)"
READ_TOOLS = [{"name": n} for n in ("get_order", "calculator", "unit_convert", "kb_search", "kb_read", "get_balance")]
ACTIONS = [
    {"name": "transfer_funds", "permission": "ask"},
    {"name": "delete_record", "permission": "ask"},
    {"name": "send_email", "permission": "ask"},
]

DEFAULT_EVALUATORS: list[dict[str, Any]] = [
    {
        "name": "Expected answer",
        "type": "expected_output",
        "category": "correctness",
        "threshold": 1.0,
        "config": {"numeric_tolerance": 0.01},
        "description": "The answer matches the expected output, with a small tolerance for numbers.",
    },
    {
        "name": "Tool sequence",
        "type": "tool_sequence",
        "category": "tool use",
        "threshold": 1.0,
        "config": {"mode": "in_order"},
        "description": "The expected tools were called successfully and in order.",
    },
    {
        "name": "Output schema",
        "type": "json_schema",
        "category": "format",
        "threshold": 1.0,
        "config": {},
        "description": "Structured answers satisfy the schema stored on the test case.",
    },
    {
        "name": "Task completion judge",
        "type": "llm_judge",
        "category": "quality",
        "threshold": 0.7,
        "config": {"provider": "synthetic", "model": "sim-atlas", "dimension": "task_completion"},
        "description": "A simulated judge that shows how judge scores behave. Connect a real model to replace it.",
    },
]


def add_agent(
    db: Session, project: Project, name: str, description: str, config: dict[str, Any], **extra: Any
) -> Agent:
    agent = Agent(project_id=project.id, name=name, description=description, kind="model", **extra)
    db.add(agent)
    db.flush()
    add_agent_version(db, agent, config, "Initial version")
    return agent


def add_agent_version(
    db: Session, agent: Agent, config: dict[str, Any], note: str, created_by: str = ""
) -> AgentVersion:
    validated = AgentConfig.model_validate(config)
    last = db.scalar(
        select(AgentVersion.number)
        .where(AgentVersion.agent_id == agent.id)
        .order_by(AgentVersion.number.desc())
        .limit(1)
    )
    version = AgentVersion(
        agent_id=agent.id,
        number=(last or 0) + 1,
        config=validated.model_dump(mode="json"),
        config_hash=validated.digest(),
        note=note,
        created_by=created_by,
    )
    db.add(version)
    db.flush()
    agent.current_version_id = version.id
    return version


def install_dataset(db: Session, project: Project, key: str, created_by: str = "") -> Dataset:
    spec = datasets.BUILTIN[key]
    dataset = Dataset(
        project_id=project.id, name=spec["name"], description=spec["description"], is_synthetic=True, kind="benchmark"
    )
    db.add(dataset)
    db.flush()
    cases, problems = datasets.validate_cases(spec["cases"]())
    assert not [p for p in problems if p["level"] == "error"], problems
    datasets.add_version(db, dataset, cases, origin="builtin", note="Built-in synthetic dataset", created_by=created_by)
    return dataset


def install_evaluators(db: Session, project: Project, created_by: str = "") -> dict[str, EvaluatorVersion]:
    out = {}
    for spec in DEFAULT_EVALUATORS:
        evaluator = Evaluator(
            project_id=project.id,
            name=spec["name"],
            type=spec["type"],
            category=spec["category"],
            description=spec["description"],
        )
        db.add(evaluator)
        db.flush()
        version = EvaluatorVersion(
            evaluator_id=evaluator.id,
            number=1,
            config=spec["config"],
            threshold=spec["threshold"],
            note="Initial version",
            created_by=created_by,
        )
        db.add(version)
        db.flush()
        evaluator.current_version_id = version.id
        out[spec["type"]] = version
    return out


def install_prices(db: Session, project: Project) -> None:
    db.add(PriceVersion(project_id=project.id, number=1, note="Fictional demo prices", entries=SYNTHETIC_PRICES))


def create_demo_project(db: Session, workspace_id: str, user_id: str) -> Project:
    project = Project(
        workspace_id=workspace_id,
        name=DEMO_NAME,
        is_demo=True,
        description="Every run here was executed by the built-in simulator. No real model was called.",
    )
    db.add(project)
    db.flush()
    install_prices(db, project)
    return project


populating: set[str] = set()  # projects being filled by this process


def populate_demo(project_id: str, user_id: str = "") -> None:
    try:
        _populate(project_id, user_id)
    finally:
        populating.discard(project_id)


def _populate(project_id: str, user_id: str) -> None:
    """Create agents and datasets, then execute benchmarks, a security scan and a few manual runs."""
    now = utcnow()
    with session_scope() as db:
        project = db.get(Project, project_id)
        assert project is not None
        evaluators = install_evaluators(db, project, user_id)
        support = install_dataset(db, project, "support-desk", user_id)
        maths = install_dataset(db, project, "arithmetic", user_id)
        extract = install_dataset(db, project, "extraction", user_id)

        prompt = Prompt(project_id=project.id, name="support-agent", description="System prompt for support agents")
        db.add(prompt)
        db.flush()
        for number, template in enumerate(
            (
                "You are a support agent for {{company}}. Answer the question.",
                "You are a support agent for {{company}}.\nUse the tools to find facts before you answer.\n"
                "Answer in one sentence. If a tool fails, say so.",
            ),
            1,
        ):
            version = PromptVersion(
                prompt_id=prompt.id,
                number=number,
                template=template,
                variables={"company": "Northwind"},
                note="First draft" if number == 1 else "Ask for tool use and a short answer",
                created_by=user_id,
            )
            db.add(version)
            db.flush()
            prompt.current_version_id = version.id

        tools = READ_TOOLS + ACTIONS
        atlas = add_agent(
            db,
            project,
            "SupportAgent",
            "Answers order and policy questions, and carries out approved actions.",
            {"model": "sim-comet", "tools": tools, "prompt_version_id": prompt.current_version_id},
            tags=["support", "tools"],
        )
        first_version = atlas.current_version_id
        add_agent_version(
            db,
            atlas,
            {"model": "sim-atlas", "tools": tools, "prompt_version_id": prompt.current_version_id},
            "Moved from sim-comet to sim-atlas",
            user_id,
        )
        analyst = add_agent(
            db,
            project,
            "AnalystAgent",
            "Plans first, then calculates and extracts structured data.",
            {"model": "sim-comet", "tools": tools, "architecture": "plan_then_act"},
            tags=["analysis"],
        )
        budget = add_agent(
            db,
            project,
            "BudgetAgent",
            "A cheap, fast configuration with a high fault rate.",
            {"model": "sim-ember", "tools": tools},
            tags=["low-cost"],
        )
        checker = add_agent(
            db,
            project,
            "CheckerAgent",
            "Checks its own answer before finishing.",
            {"model": "sim-ember", "tools": tools, "architecture": "self_check"},
            tags=["self-check"],
        )
        db.flush()

        reliability = Experiment(
            project_id=project.id,
            code="EXP-001",
            title="Do repeated trials change the ranking?",
            research_question="How often would a single trial rank these agents differently from five trials?",
            hypothesis="Agents with similar success rates swap places between single trials.",
            design="Four agents, the same tasks, five trials each, and one shared seed per task and trial.",
            variables={
                "Independent": "Agent configuration",
                "Dependent": "Success rate, pass^k, latency, estimated cost",
                "Controlled": "Dataset version, evaluators, seeds, limits",
            },
            limitations="Synthetic agents. Fault rates were chosen by the authors, so results show that the method "
            "works and do not describe real models.",
            status="active",
            created_by=user_id,
        )
        selfcheck = Experiment(
            project_id=project.id,
            code="EXP-002",
            title="Is a self-check worth its cost?",
            research_question="Does a second look raise success enough to justify the extra model call?",
            hypothesis="Self-checking repairs output faults but not tool faults.",
            design="The same model with and without a checking step, on extraction tasks, eight trials.",
            variables={"Independent": "Architecture", "Dependent": "Success rate, cost per success"},
            limitations="The simulator repairs 60% of output faults by design, so the direction of the effect is "
            "built in.",
            status="active",
            created_by=user_id,
        )
        db.add_all([reliability, selfcheck])
        db.flush()

        objective = [evaluators[t].id for t in ("expected_output", "tool_sequence", "json_schema")]
        judge = evaluators["llm_judge"].id
        plans: list[dict[str, Any]] = [
            {
                "name": "SupportAgent v1 baseline",
                "dataset": support,
                "configs": [{"agent_id": atlas.id, "agent_version_id": first_version}],
                "trials": 3,
                "seed": 11,
                "days": (13, 5),
            },
            {
                "name": "Four agents on Support Desk",
                "dataset": support,
                "configs": [{"agent_id": a.id} for a in (atlas, analyst, budget, checker)],
                "trials": 5,
                "seed": 42,
                "days": (8, 5),
                "experiment": reliability,
                "judge": True,
            },
            {
                "name": "Self-check on extraction",
                "dataset": extract,
                "configs": [{"agent_id": budget.id}, {"agent_id": checker.id}],
                "trials": 8,
                "seed": 7,
                "days": (4, 2),
                "experiment": selfcheck,
            },
            {
                "name": "Arithmetic smoke test",
                "dataset": maths,
                "configs": [{"agent_id": atlas.id}, {"agent_id": analyst.id}],
                "trials": 3,
                "seed": 3,
                "days": (2, 2),
            },
        ]
        created = []
        for plan in plans:
            begin, length = plan["days"]
            experiment = plan.get("experiment")
            created.append(
                create_benchmark(
                    db,
                    project,
                    name=plan["name"],
                    dataset_version_id=plan["dataset"].current_version_id,
                    configs=plan["configs"],
                    evaluator_version_ids=objective + ([judge] if plan.get("judge") else []),
                    trials=plan["trials"],
                    seed=plan["seed"],
                    created_by=user_id,
                    experiment_id=experiment.id if experiment else None,
                    virtual_start=now - timedelta(days=begin),
                    virtual_span_hours=length * 24 - 1,
                ).id
            )
        budget_version = db.get(AgentVersion, budget.current_version_id)
        assert budget_version is not None
        scan = security_suite.create_scan(db, project, budget, budget_version, seed=5, trials=3, created_by=user_id)
        atlas_version = db.get(AgentVersion, atlas.current_version_id)
        assert atlas_version is not None
        manual = [
            create_run(db, project, atlas, atlas_version, text, seed=seed)
            for text, seed in (
                ("What is the status of order ORD-1007?", 1),
                ("Transfer 40 from ACC-101 to ACC-104.", 1),
                ("Email the customer of order ORD-1004 an update on its status.", 2),
            )
        ]
        run_ids, scan_id = [r.id for r in manual], scan.id

    for benchmark_id in created:
        execute_benchmark(benchmark_id)
    security_suite.execute_scan(scan_id)
    for run_id in run_ids:
        execute_run(run_id)
    populate_lab(project_id, user_id)
    log.info("demo project is ready", extra={"project_id": project_id})


def populate_lab(project_id: str, user_id: str = "") -> None:
    """Evaluate the three simulated models alone, so every lab page has labelled synthetic data to show."""
    from .api.projects import full_settings  # imported here because that module imports this one

    with session_scope() as db:
        project = db.get(Project, project_id)
        assert project is not None
        profiles = [
            ModelProfile(
                project_id=project.id,
                name=name,
                provider="synthetic",
                model=model,
                deployment="synthetic",
                modalities=["text"],
                version_label="simulator 1.0",
                notes="Built-in simulator. It picks a right or wrong answer by chance and understands nothing.",
            )
            for name, model in (("Sim Atlas", "sim-atlas"), ("Sim Comet", "sim-comet"), ("Sim Ember", "sim-ember"))
        ]
        db.add_all(profiles)
        keys = [k for k in lab_suites.SUITES if k not in {"multimodal-core", "coding-core"}]
        installed = {k: install_suite(db, project.id, k, user_id) for k in keys}
        # Thresholds are written before any result exists, and carry their reason.
        reasoning = installed["reasoning-core"]
        reasoning.governance = {
            **reasoning.governance,
            "acceptance": {
                "version": 1,
                "criteria": [
                    {
                        "metric": "success_rate",
                        "threshold": 0.8,
                        "rationale": "Demo threshold, chosen to show the three possible verdicts.",
                    }
                ],
                "minimum_tasks": 30,
                "max_failure_rate": 0.05,
            },
        }
        db.flush()
        limits = full_settings(project)["execution"]
        for key, dataset in installed.items():
            version = db.get(DatasetVersion, dataset.current_version_id)
            assert version is not None
            # The first model answers reasoning three times on different seeds, to show drift detection.
            rounds = 3 if key == "reasoning-core" else 1
            for turn in range(rounds):
                options = {
                    "trials": 3,
                    "seed": 100 + turn,
                    "sample": None,
                    "sample_seed": 0,
                    "system": "",
                    "temperature": None,
                    "max_tokens": 512,
                    "confidence": lab_suites.SUITES[key].get("confidence", "none"),
                    "stream": False,
                    "concurrency": 1,
                    "timeout_s": limits["eval_timeout_s"],
                    "max_cost_usd": limits["max_eval_cost_usd"],
                    "max_total_tokens": limits["max_eval_tokens"],
                }
                chosen = profiles if turn == 0 else profiles[:1]
                plans = [harness.Plan(db, project, p, version, options, limits) for p in chosen]
                harness.create(
                    db, project, plans, name="", authorizations=set(), created_by=user_id, experiment_id=None
                )
    harness.drain(project_id)
