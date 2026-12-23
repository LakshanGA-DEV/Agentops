"""Experiment reports. Measurements, derived statistics, estimates and interpretation are kept apart."""

from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .engine.benchmarks import benchmark_results
from .models import Benchmark, BenchmarkConfig, Experiment, ModelEvaluation, ModelProfile, Run


def experiment_data(db: Session, experiment: Experiment) -> dict[str, Any]:
    benchmarks = list(
        db.scalars(select(Benchmark).where(Benchmark.experiment_id == experiment.id).order_by(Benchmark.created_at))
    )
    return {
        "experiment": {
            "code": experiment.code,
            "title": experiment.title,
            "status": experiment.status,
            "research_question": experiment.research_question,
            "hypothesis": experiment.hypothesis,
            "design": experiment.design,
            "variables": experiment.variables,
            "limitations": experiment.limitations,
            "interpretation": experiment.interpretation,
            "created_at": experiment.created_at.isoformat(),
        },
        "benchmarks": [
            {
                "id": b.id,
                "name": b.name,
                "status": b.status,
                "trials": b.trials,
                "seed": b.seed,
                "runs": b.total,
                "reproducibility": b.snapshot,
                "results": benchmark_results(db, b),
            }
            for b in benchmarks
        ],
        "model_evaluations": [
            {
                "id": e.id,
                "name": e.name,
                "model_name": name,
                "model": e.model_snapshot,
                "status": e.status,
                "trials": e.trials,
                "seed": e.seed,
                "created_at": e.created_at.isoformat(),
                "protocol": e.protocol,
                "synthetic": e.synthetic,
                "summary": e.summary,
            }
            for e, name in db.execute(
                select(ModelEvaluation, ModelProfile.name)
                .join(ModelProfile, ModelProfile.id == ModelEvaluation.profile_id)
                .where(ModelEvaluation.experiment_id == experiment.id)
                .order_by(ModelEvaluation.created_at)
            )
        ],
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _num(value: float | None, unit: str = "", digits: int = 0) -> str:
    return "n/a" if value is None else f"{value:,.{digits}f}{unit}"


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows])


def markdown_report(data: dict[str, Any]) -> str:
    e = data["experiment"]
    out = [f"# {e['code']}: {e['title']}", ""]
    for title, key in (
        ("Research question", "research_question"),
        ("Hypothesis", "hypothesis"),
        ("Experimental design", "design"),
    ):
        out += [f"## {title}", "", e[key] or "_Not recorded._", ""]
    if e["variables"]:
        out += ["## Variables", ""] + [f"- **{k}:** {v}" for k, v in e["variables"].items()] + [""]
    if not data["benchmarks"] and not data["model_evaluations"]:
        out += ["_No benchmark has been linked to this experiment, so there are no results._", ""]
    for b in data["benchmarks"]:
        snapshot, configs = b["reproducibility"], b["results"]["configurations"]
        out += [f"## Results: {b['name']}", ""]
        if b["status"] != "completed":
            out += [f"> This benchmark is **{b['status']}**. The figures below are partial.", ""]
        if configs and all(c["metrics"]["synthetic"] for c in configs):
            out += [
                "> **Synthetic data.** These runs used the built-in simulator. Latency, tokens and prices are "
                "simulated, and the results say nothing about any real model.",
                "",
            ]
        measured = [
            [
                c["label"],
                c["metrics"]["scored"],
                _pct(c["metrics"]["measured"]["success_rate"]),
                _pct(c["metrics"]["measured"]["error_rate"]),
                _num(c["metrics"]["measured"]["latency_p50_ms"], " ms"),
                _num(c["metrics"]["measured"]["latency_p95_ms"], " ms"),
                _num(
                    (c["metrics"]["measured"]["input_tokens"] or 0) + (c["metrics"]["measured"]["output_tokens"] or 0)
                    if c["metrics"]["measured"]["input_tokens"] is not None
                    else None
                ),
                _pct(c["metrics"]["measured"]["tool_success_rate"]),
            ]
            for c in configs
        ]
        header = [
            "Configuration",
            "Scored runs",
            "Success",
            "Errors",
            "Median latency",
            "P95 latency",
            "Tokens",
            "Tool success",
        ]
        out += ["### Measured", "", _table(header, measured), ""]
        derived = []
        for c in configs:
            d = c["metrics"]["derived"]
            interval = d["success_interval"]
            hat = d["pass_hat_k"]
            last = list(hat)[-1] if hat else None
            derived.append(
                [
                    c["label"],
                    f"{_pct(interval[0])} to {_pct(interval[1])}" if interval else "n/a",
                    f"{_pct(hat[last])} (k={last})" if last else "n/a",
                    _pct(d["output_consistency"]),
                    _pct(d["trial_spread"]),
                ]
            )
        header = [
            "Configuration",
            "Success, 95% interval",
            "All k trials pass",
            "Output consistency",
            "Trial spread (SD)",
        ]
        out += ["### Derived statistics", "", _table(header, derived), ""]
        if b["results"]["comparisons"]:
            rows = [
                [
                    f"{x['candidate']} vs {x['baseline']}",
                    x["tasks"],
                    f"{x['difference'] * 100:+.1f} pp",
                    f"{x['low'] * 100:+.1f} to {x['high'] * 100:+.1f} pp",
                    "Yes" if x["distinguishable"] else "No",
                ]
                for x in b["results"]["comparisons"]
            ]
            header = ["Comparison", "Tasks", "Difference", "95% interval", "Interval excludes zero"]
            out += [_table(header, rows), ""]
        estimated = [
            [
                c["label"],
                _num(c["metrics"]["estimated"]["cost_usd"], " USD", 4),
                _num(c["metrics"]["estimated"]["cost_per_success_usd"], " USD", 6),
                "Complete"
                if c["metrics"]["estimated"]["cost_complete"]
                else "Partial: some calls had no usage or price",
            ]
            for c in configs
        ]
        out += [
            f"### Estimates (price table version {snapshot.get('price_version') or 'none'})",
            "",
            _table(["Configuration", "Cost", "Cost per success", "Coverage"], estimated),
            "",
        ]
        judged = [
            [c["label"], name, f"{s['mean']:.3f}", s["count"]]
            for c in configs
            for name, s in c["scores"].items()
            if s["nature"] == "subjective"
        ]
        if judged:
            header = ["Configuration", "Judge", "Mean score", "Scores"]
            out += ["### Judge opinions (subjective, not ground truth)", "", _table(header, judged), ""]
        dataset = snapshot.get("dataset", {})
        out += [
            "### Reproducibility",
            "",
            f"- Dataset: {dataset.get('name')} version {dataset.get('version')}, "
            f"SHA-256 `{dataset.get('content_hash')}`",
            f"- Trials: {b['trials']}, seed: {b['seed']}, runs: {b['runs']}",
            f"- Software: {snapshot.get('software')}",
        ]
        out += [
            f"- {c['label']}: {c['agent']} v{c['agent_version']}, configuration `{c['config_hash'][:16]}`"
            for c in snapshot.get("configurations", [])
        ]
        out += ["", *[f"- {n}" for n in b["results"]["notes"]], ""]
    out += ["## Interpretation", "", "_Written by the researcher. Not computed from the data._", ""]
    out += [
        e["interpretation"] or "_Not recorded._",
        "",
        "## Limitations",
        "",
        e["limitations"] or "_Not recorded._",
        "",
    ]
    if data["model_evaluations"]:
        out += ["## Model evaluations", ""]
        if any(m["synthetic"] for m in data["model_evaluations"]):
            out += ["> **Synthetic data.** Some of these were answered by the built-in simulator.", ""]
        out += [
            _table(
                ["Model", "Dataset", "Version", "Tasks", "Trials", "Success", "95% interval", "Status"],
                [
                    [m["model_name"], m["protocol"]["dataset"], m["protocol"]["dataset_version"], m["protocol"]["cases"],
                     m["trials"], _pct(((m["summary"] or {}).get("success") or {}).get("rate")),
                     _interval(((m["summary"] or {}).get("success") or {}).get("interval")), m["status"]]
                    for m in data["model_evaluations"]
                ],
            ),
            "",
            "Model evaluations measure the model alone. Benchmarks above measure whole agents. Do not compare the two.",
            "",
        ]  # fmt: skip
    return "\n".join(out)


RUN_FIELDS = [
    "benchmark",
    "configuration",
    "case_key",
    "category",
    "trial",
    "seed",
    "synthetic",
    "status",
    "outcome",
    "primary_failure",
    "duration_ms",
    "input_tokens",
    "output_tokens",
    "cost_usd_estimate",
    "model_calls",
    "tool_calls",
    "tool_errors",
    "retries",
    "error_type",
    "run_id",
]


def runs_csv(db: Session, benchmarks: list[Benchmark]) -> str:
    """One row per run, so the analysis can be repeated elsewhere."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(RUN_FIELDS)
    for benchmark in benchmarks:
        labels = {
            c.id: c.label
            for c in db.scalars(select(BenchmarkConfig).where(BenchmarkConfig.benchmark_id == benchmark.id))
        }
        for r in db.scalars(select(Run).where(Run.benchmark_id == benchmark.id).order_by(Run.number)):
            writer.writerow(
                csv_safe(v)
                for v in (
                    benchmark.name,
                    labels.get(r.benchmark_config_id or ""),
                    r.case_key,
                    r.category,
                    r.trial,
                    r.seed,
                    r.synthetic,
                    r.status,
                    r.outcome,
                    r.primary_failure,
                    r.duration_ms,
                    r.input_tokens,
                    r.output_tokens,
                    r.cost_usd,
                    r.model_calls,
                    r.tool_calls,
                    r.tool_errors,
                    r.retries,
                    r.error_type,
                    r.id,
                )
            )
    return buffer.getvalue()


def csv_safe(value: Any) -> Any:
    """Stop spreadsheet programs from running text that starts like a formula."""
    if isinstance(value, str) and (
        value[:1] in ("\t", "\r", "\n") or value.lstrip()[:1] in tuple("=+-@\uff1d\uff0b\uff0d\uff20")
    ):
        return "'" + value
    return value


# ---------------------------------------------------------------- model evaluations


def _interval(interval: dict[str, Any] | None) -> str:
    if not interval or interval.get("low") is None:
        return "unavailable"
    return f"{interval['low'] * 100:.1f}% to {interval['high'] * 100:.1f}% ({interval['method']})"


def markdown_model_report(e: ModelEvaluation, name: str, governance: dict[str, Any]) -> str:
    """One evaluation as a document: what was asked, what was measured, how sure it is, and what it cannot show."""
    s, p, m = e.summary or {}, e.protocol, e.model_snapshot
    counts, success, speed, cost = (s.get(k) or {} for k in ("counts", "success", "latency", "cost"))
    out = [f"# {e.name}", ""]
    if e.synthetic:
        out += ["> **Synthetic data.** The built-in simulator answered. This says nothing about any real model.", ""]
    if e.status != "completed":
        out += [f"> This evaluation is **{e.status}**, so its figures are partial. {e.error}", ""]
    observed = ", ".join(s.get("observed_models") or {}) or "not reported"
    setup = [
        ["Model", f"{name} ({m['provider']}, {m['model']})"],
        ["Version recorded by the owner", m.get("version_label") or "none"],
        ["Model name returned by the provider", observed],
        ["Date", e.created_at.strftime("%Y-%m-%d %H:%M UTC")],
        ["Dataset", f"{p['dataset']}, version {p['dataset_version']}, hash {p['dataset_hash'][:12]}"],
        ["Tasks and trials", f"{p['cases']} tasks, {e.trials} trials each, seed {e.seed}"],
        ["Temperature", "provider default" if p["temperature"] is None else p["temperature"]],
        ["Output limit", f"{p['max_tokens']} tokens"],
        ["Confidence source", p["confidence"]],
        ["Rules", f"scoring {p['scoring_version']}, metrics {p['metrics_version']}, prompts {p['content_version']}"],
        ["Protocol hash", e.protocol_hash[:16]],
        ["Software", f"AgentOps {m.get('software_version', '')}"],
    ]
    out += ["## Setup", "", _table(["Setting", "Value"], setup), ""]
    if p.get("system"):
        out += ["System prompt:", "", "```text", p["system"].replace("```", "` ` `"), "```", ""]
    out += [
        "## Result",
        "",
        _table(
            ["Measure", "Value"],
            [
                ["Success rate, all requests counted", _pct(success.get("rate"))],
                ["95% interval", _interval(success.get("interval"))],
                ["Success rate, usable replies only", _pct(success.get("valid_only"))],
                ["Success rate in each trial", ", ".join(_pct(t) for t in success.get("trial_rates") or []) or "n/a"],
                *[[k.capitalize(), counts.get(k, 0)] for k in ("correct", "partial", "incorrect", "unsupported",
                  "abstained", "invalid", "missing", "failed", "unverifiable")],
            ],
        ),
        "",
        "## By category",
        "",
        _table(
            ["Category", "Tasks", "Success", "95% interval"],
            [[c["name"], c["tasks"], _pct(c["rate"]), _interval(c["interval"])] for c in s.get("categories") or []],
        ),
        "",
    ]  # fmt: skip
    judged = (s.get("acceptance") or {}).get("criteria") or []
    if judged:
        out += [
            f"## Expected and actual (thresholds version {s['acceptance']['version']}, fixed before the run)",
            "",
            _table(
                ["Metric", "Threshold", "Actual", "95% interval", "Verdict", "Why", "Reason for the threshold"],
                [
                    [c["metric"], f"{'at least' if c['direction'] == 'min' else 'at most'} {c['threshold']:g}",
                     "n/a" if c["actual"] is None else f"{c['actual']:.4g}",
                     "n/a" if c["low"] is None else f"{c['low']:.4g} to {c['high']:.4g}",
                     "insufficient evidence" if c["verdict"] == "insufficient" else c["verdict"], c["note"], c["rationale"]]
                    for c in judged
                ],
            ),
            "",
        ]  # fmt: skip
    if calibration := s.get("calibration"):
        out += ["## Calibration", "", calibration["source_note"], ""]
        if calibration["available"]:
            values = [["Answers with a confidence", calibration["n"]], ["Without one", calibration["missing"]],
                      ["Brier score", f"{calibration['brier']:.4f}"], ["Expected calibration error", f"{calibration['ece']:.4f}"],
                      ["Mean confidence", _pct(calibration["mean_confidence"])], ["Accuracy", _pct(calibration["accuracy"])]]  # fmt: skip
            out += [_table(["Measure", "Value"], values), "", calibration["binning"], ""]
        else:
            out += ["No confidence was available, so calibration was not measured.", ""]
    where = "simulated" if e.synthetic else "measured from this server, network included"
    out += [
        "## Speed and cost",
        "",
        _table(
            ["Measure", "Value"],
            [
                [f"Median latency ({where})", _num(speed.get("median_ms"), " ms")],
                ["P95 latency", _num(speed.get("p95_ms"), " ms")],
                ["P99 latency", _num(speed.get("p99_ms"), " ms") if speed.get("p99_ms") else speed.get("p99_note", "n/a")],
                ["Median time to first token", _num((speed.get("ttft") or {}).get("median_ms"), " ms")],
                ["Requests per second", _num(speed.get("requests_per_second"), "", 2)],
                ["Requests at once", speed.get("concurrency")],
                ["Error rate", _pct(speed.get("error_rate"))],
                ["Tokens in and out", f"{cost.get('input_tokens', 0):,} and {cost.get('output_tokens', 0):,}"],
                ["Estimated cost", _num(cost.get("estimated_usd"), " USD", 4) if cost.get("price") else cost.get("unavailable")],
                ["Price source", (cost.get("price") or {}).get("source", "n/a")],
            ],
        ),
        "",
        "## Limits of this result",
        "",
    ]  # fmt: skip
    limits = [
        *(governance.get("limitations") or ["No limitations are recorded for this dataset."]),
        governance.get("contamination") or "Whether the model saw these tasks in training is unknown.",
        "The result covers these tasks and this protocol only.",
    ]
    return "\n".join(out + [f"- {t}" for t in limits] + [""])
