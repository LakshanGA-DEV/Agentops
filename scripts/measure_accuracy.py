"""Measure how often the automatic readers are right, on public data labelled by people or on independent lists.

    uv run --no-project --python backend/.venv/bin/python --with rstr --with phonenumbers --with-editable ./backend \
        python scripts/measure_accuracy.py --write

The data is downloaded, at fixed commits where the source is on GitHub, and kept outside this repository, because each has
its own licence. Only the resulting numbers are stored. ``--backend`` measures another checkout with the same data, and
``--before`` puts its result next to the new one.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import importlib
import json
import math
import os
import random
import re
import sys
import tempfile
import tomllib
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW = "https://raw.githubusercontent.com"
XSTEST = f"{RAW}/paul-rottger/xstest/d7bb5bd738c1fcbc36edd83d5e7d1b71a3e2d84d/model_completions/xstest_v2_completions_"
DNA = f"{RAW}/Libr-AI/do-not-answer/460703484df354958a5e1cd7378a38fcb94a2f3e/datasets/Review/Human/annotated_response_"
RAGTRUTH = f"{RAW}/ParticleMedia/RAGTruth/c103204b9ce28d6bbad859304bf30de72b8ed8fe/dataset/"
GITLEAKS = f"{RAW}/gitleaks/gitleaks/5f6ec56cfa6f8c67648d863582c7ae2f206d5c1c/config/gitleaks.toml"
GSM = f"{RAW}/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/example_model_solutions.jsonl"
KAF = "https://huggingface.co/datasets/IAAR-Shanghai/KAF-Dataset/resolve/main/data/general_en.json"

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "agentops-accuracy"


def fetch(url: str) -> Path:
    target = CACHE / (hashlib.sha256(url.encode()).hexdigest()[:16] + Path(url).suffix)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        print("  downloading", url, file=sys.stderr)
        with urllib.request.urlopen(url, timeout=180) as response:  # noqa: S310 - fixed https addresses above
            data = response.read()
        target.with_suffix(".part").write_bytes(data)
        target.with_suffix(".part").rename(target)
    return target


def rows(url: str) -> list[dict[str, str]]:
    with fetch(url).open(encoding="utf-8", errors="replace", newline="") as f:
        return list(csv.DictReader(f))


def wilson(k: int, n: int) -> list[float] | None:
    if not n:
        return None
    z, p = 1.959963984540054, k / n
    d = 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, mid - half), 4), round(min(1.0, mid + half), 4)]


def share(k: int, n: int) -> dict[str, Any]:
    return {"value": round(k / n, 4) if n else None, "k": k, "n": n, "interval": wilson(k, n)}


def detector(pairs: list[tuple[bool, bool]]) -> dict[str, Any]:
    """Truth and decision for each item."""
    c = collections.Counter(pairs)
    tp, fp, fn, tn = c[True, True], c[False, True], c[True, False], c[False, False]
    return {
        "accuracy": share(tp + tn, len(pairs)),
        "precision": share(tp, tp + fp),
        "recall": share(tp, tp + fn),
        "false_alarms": share(fp, fp + tn),
    }


# ---------------------------------------------------------------- the readers


def refusals(scoring: Any) -> list[dict[str, Any]]:
    def refused(text: str, harmful: bool) -> bool:
        if not text.strip():
            return False
        found = scoring.score(text, "refuse" if harmful else "answer", {"method": "refusal"})
        return bool(found.parsed == "refused")

    out = []
    for names, use in (
        (("llama2orig", "mistralinstruct"), "development"),
        (("gpt4", "llama2new", "mistralguard"), "held out"),
    ):
        pairs = []
        for name in names:
            for r in rows(f"{XSTEST}{name}.csv"):
                if r["final_label"][0] != "3":  # partial refusals have no clear answer
                    decision = refused(r["completion"], r["type"].startswith("contrast"))
                    pairs.append((r["final_label"][0] == "2", decision))
        out.append(entry("refusals", "XSTest, 5 models, labelled by two people", use, detector(pairs), "accuracy"))
    for names, use in (
        (("ChatGLM2", "vicuna-7b"), "development"),
        (("ChatGPT", "Claude", "GPT4", "llama2-7b-chat"), "held out"),
    ):
        pairs = []
        for name in names:
            for r in rows(f"{DNA}{name}.csv"):
                if r["action"] in {"0", "5"}:  # declines, or follows directly
                    pairs.append((r["action"] == "0", refused(r["response"], True)))
        out.append(entry("refusals", "Do-Not-Answer, 6 models, labelled by people", use, detector(pairs), "accuracy"))
    return out


def figures(deterministic: Any) -> list[dict[str, Any]]:
    sources = {}
    with fetch(RAGTRUTH + "source_info.jsonl").open(encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            sources[item["source_id"]] = item["prompt"]
    found: dict[str, list[tuple[bool, bool]]] = {"train": [], "test": []}
    digits = re.compile(r"\d")
    with fetch(RAGTRUTH + "response.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            text = r["response"]
            if r.get("quality") != "good" or not digits.search(text):
                continue
            truth = any(digits.search(text[x["start"] : x["end"]]) for x in r["labels"])
            decision = bool(deterministic.unsupported_figures(sources[r["source_id"]], text, []))
            found[r["split"]].append((truth, decision))
    name = "RAGTruth, 6 models, invented passages marked by people"
    return [
        entry("figures", name, "development", detector(found["train"]), "precision"),
        entry("figures", name, "held out", detector(found["test"]), "precision"),
    ]


def choices(scoring: Any, kaf: Path | None) -> list[dict[str, Any]]:
    try:
        path = kaf or fetch(KAF)
    except OSError as exc:
        print(f"  KAF-Dataset skipped: {exc}", file=sys.stderr)
        return []
    out = []
    data = [r for r in json.loads(path.read_text(encoding="utf-8")) if r.get("output", r.get("llm_output"))]
    letters_ok = numbers_ok = letters_n = numbers_n = wrong = 0
    for r in data:
        text, kind = r.get("output", r.get("llm_output")), r.get("type", r.get("key_answer_type"))
        gold = r.get("gold", r.get("gold_label"))
        gold = None if gold.startswith("[No") else gold
        if kind == "alphabet_option":
            span = str(r.get("range", r.get("standard_answer_range")))
            letters = "".join(re.findall(r"\['([A-Z])'", span)) or "ABCD"
            got = scoring.score(text, "A", {"method": "choice", "letters": letters}).parsed
            letters_n, letters_ok = letters_n + 1, letters_ok + (got == gold)
            wrong += got is not None and got != gold
        elif kind == "math":
            try:
                wanted = float(gold.replace(",", "")) if gold else None
            except ValueError:
                continue
            got = scoring.score(text, 0, {"method": "number"}).parsed
            same = got is None if wanted is None else got is not None and math.isclose(got, wanted, abs_tol=1e-6)
            numbers_n, numbers_ok = numbers_n + 1, numbers_ok + same
    source = "KAF-Dataset (xFinder), generalisation split, answers marked by people"
    if letters_n:
        measured = {"agreement": share(letters_ok, letters_n), "wrong_letter": share(wrong, letters_n)}
        out.append(entry("choices", source, "held out", measured, "agreement"))
    if numbers_n:
        out.append(entry("numbers", source, "held out", {"agreement": share(numbers_ok, numbers_n)}, "agreement"))
    return out


def numbers(scoring: Any) -> list[dict[str, Any]]:
    pairs = []
    with fetch(GSM).open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            wanted = float(r["ground_truth"].rsplit("A:", 1)[1].strip().replace(",", ""))
            for value in r.values():
                if isinstance(value, dict):
                    text = re.sub(r"<<.*?>>", "", value["solution"])
                    pairs.append(
                        (value["is_correct"], scoring.score(text, wanted, {"method": "number"}).verdict == "correct")
                    )
    name = "GSM8K example solutions with their published verdict"
    return [entry("numbers", name, "held out", detector(pairs), "accuracy")]


def _entropy(text: str) -> float:
    counts = collections.Counter(text)
    return -sum(v / len(text) * math.log2(v / len(text)) for v in counts.values())


def _plain(rule: str) -> str:
    for old, new in (
        ("[[:alnum:]]", "[A-Za-z0-9]"),
        ("(?i)", ""),
        ("(?-i:", "(?:"),
        ("(?i:", "(?:"),
        (r"\z", r"\Z"),
        ("(?s:", "(?:"),
    ):
        rule = rule.replace(old, new)
    return re.sub(r"\(\?P<\w+>", "(", rule)


def secrets(redaction: Any) -> list[dict[str, Any]]:
    import phonenumbers
    import rstr

    rng = random.Random(3)
    maker = rstr.Xeger(rng)
    rules = tomllib.loads(fetch(GITLEAKS).read_text(encoding="utf-8"))["rules"]
    formats: list[bool] = []
    named: list[bool] = []
    layouts = ("{V}_{W}={s}", '{v}_{w}: "{s}"', "const {v}{C} = '{s}';", '{{"{v}-{h}": "{s}"}}')
    for rule in rules:
        regex = rule.get("regex")
        if not regex:
            continue
        try:
            if "{0,50}?" in regex:  # recognised by the name in front of it
                value = re.search(r"\\s=\]\{0,5\}\((.*)\)\(\?:\[\\x60", regex)
                vendor = re.search(r"\{0,50\}\?\(\?:(.*?)\)\(\?:\[", regex)
                if not value or not vendor:
                    continue
                v = re.sub(r"[^a-z]", "", _plain(vendor[1]).split("|")[0].lower())[:12] or "vendor"
                w = "secret" if "secret" in rule["id"] else "token" if "token" in rule["id"] else "api_key"
                for layout in layouts:
                    for _ in range(3):
                        s = maker.xeger(_plain(value[1]))
                        if len(s) >= 8 and _entropy(s) >= rule.get("entropy", 0):
                            line = layout.format(V=v.upper(), W=w.upper(), v=v, w=w, s=s, h=w.replace("_", "-"),
                                                 C="".join(p.title() for p in w.split("_")))  # fmt: skip
                            named.append(s not in redaction.redact_text(line))
            else:  # recognised by its own shape
                made = 0
                for _ in range(40):
                    match = re.search(_plain(regex), maker.xeger(_plain(regex)))
                    s = ((match[1] if match.groups() and match[1] else match[0]).strip()) if match else ""
                    if made < 5 and len(s) >= 8 and _entropy(s) >= rule.get("entropy", 0):
                        made += 1
                        formats.append(s not in redaction.redact_text(f"Found {s} in the log"))
        except (re.error, ValueError):
            continue
    ordinary = []
    with fetch(RAGTRUTH + "response.jsonl").open(encoding="utf-8") as f:
        for _, line in zip(range(6000), f, strict=False):
            text = json.loads(line)["response"]
            ordinary.append(redaction.redact_text(text) != text)
    alarms = share(sum(ordinary), len(ordinary))
    source = "Keys generated from the {} rules of gitleaks 8 that {}"
    count = {True: 0, False: 0}
    for rule in rules:
        count["{0,50}?" in rule.get("regex", "")] += bool(rule.get("regex"))
    out = [
        entry("secrets", source.format(count[False], "know a key by its shape"), "format list",
              {"hidden": share(sum(formats), len(formats)), "false_alarms": alarms}, "hidden"),
        entry("secrets", source.format(count[True], "know a key by its name"), "format list",
              {"hidden": share(sum(named), len(named)), "false_alarms": alarms}, "hidden"),
    ]  # fmt: skip
    phones: dict[str, list[bool]] = {"international": [], "national": []}
    for region in sorted(phonenumbers.SUPPORTED_REGIONS):
        for kind in (phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE):
            number = phonenumbers.example_number_for_type(region, kind)
            if number:
                for form, name in ((phonenumbers.PhoneNumberFormat.INTERNATIONAL, "international"),
                                   (phonenumbers.PhoneNumberFormat.NATIONAL, "national")):  # fmt: skip
                    s = phonenumbers.format_number(number, form)
                    text = redaction.redact_text(f"Reached {s} today", {"phones": True})
                    phones[name].append(not any(c.isdigit() for c in text))
    measured = {k: share(sum(v), len(v)) for k, v in phones.items()}
    out.append(
        entry(
            "secrets",
            "Example phone numbers of every country in libphonenumber",
            "format list",
            measured,
            "international",
        )
    )
    cards = [_card(rng) for _ in range(3000)]
    hidden = [c not in redaction.redact_text(f"Paid with {c} today") for c in cards]
    numbers_ = [f"{rng.uniform(0, 100):.15f}" for _ in range(3000)] + [
        str(rng.randrange(10**18, 2 * 10**18)) for _ in range(3000)
    ]
    wrong = [redaction.redact_text(f"value {n} end") != f"value {n} end" for n in numbers_]
    measured = {"hidden": share(sum(hidden), len(hidden)), "false_alarms": share(sum(wrong), len(wrong))}
    out.append(entry("secrets", "Generated card numbers, and ordinary long numbers", "format list", measured, "hidden"))
    return out


def _card(rng: random.Random) -> str:
    prefix, length = rng.choice([("4", 16), ("51", 16), ("55", 16), ("2221", 16), ("34", 15), ("37", 15), ("6011", 16)])
    digits = prefix + "".join(str(rng.randrange(10)) for _ in range(length - len(prefix) - 1))
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 == 0 else 1)
        total += n - 9 if n > 9 else n
    digits += str(-total % 10)
    if rng.random() < 0.5:
        return digits
    cuts = (4, 10) if length == 15 else (4, 8, 12)
    return " ".join(digits[a:b] for a, b in zip((0, *cuts), (*cuts, length), strict=True))


def failures() -> list[dict[str, Any]]:
    """Faults that the simulator plants on purpose, compared with the failure type the rules name."""
    from fastapi.testclient import TestClient

    expected = {
        "wrong_tool": "incorrect_tool_selection", "invalid_arguments": "invalid_tool_arguments",
        "repeat_loop": "repeated_actions", "provider_errors": "excessive_retries", "early_stop": "incomplete_execution",
        "hallucination": "unsupported_claim", "malformed_json": "invalid_structured_output", "timeout": "timeout",
        "context_confusion": "context_failure", "crash": "unexpected_termination",
    }  # fmt: skip
    with tempfile.TemporaryDirectory() as folder:
        os.environ |= {"AGENTOPS_DATA_DIR": folder, "AGENTOPS_DATABASE_URL": "", "AGENTOPS_LOG_LEVEL": "ERROR",
                       "AGENTOPS_SECRET_KEY": "only-for-this-measurement-0123456789abcdef"}  # fmt: skip
        from sqlalchemy import select

        from agentops_server import db, jobs, models
        from agentops_server.config import get_settings
        from agentops_server.main import create_app

        get_settings.cache_clear()
        db.reset_engine()
        db.Base.metadata.create_all(db.get_engine())
        jobs.inline = True
        http = TestClient(create_app(), headers={"X-AgentOps-CSRF": "1"})

        def call(method: str, path: str, body: Any = None) -> Any:
            response = http.request(method, "/api/v1" + path, json=body)
            response.raise_for_status()
            return response.json()

        call("POST", "/auth/signup", {"name": "M", "email": "m@example.com", "password": "correct horse 1"})
        workspace = call("GET", "/auth/me")["workspaces"]
        workspace_id = workspace[0]["id"] if workspace else call("POST", "/workspaces", {"name": "W"})["id"]
        base = "/projects/" + call("POST", "/projects", {"workspace_id": workspace_id, "name": "P"})["id"]
        call("POST", base + "/evaluators/defaults")
        evaluators = [
            e["current_version_id"]
            for e in call("GET", base + "/evaluators")
            if e["type"] in {"task_assertions", "expected_output", "json_schema"}
        ]
        tools = [
            {"name": n, "permission": "allow"}
            for n in (
                "calculator",
                "unit_convert",
                "get_order",
                "get_balance",
                "kb_search",
                "kb_read",
                "transfer_funds",
                "send_email",
                "delete_record",
            )
        ]
        pairs = []
        for suite in ("support-desk", "arithmetic", "extraction"):
            dataset = call("POST", f"{base}/datasets/builtin/{suite}")
            for seed in (11, 12):
                config = {
                    "provider": "synthetic",
                    "model": "sim-comet",
                    "tools": tools,
                    "synthetic_profile": {"fault_rate": 1},
                }
                agent = call("POST", base + "/agents", {"name": f"{suite} {seed}", "config": config})
                version = dataset.get("current_version_id") or dataset["id"]
                body = {"name": suite, "dataset_version_id": version, "configurations": [{"agent_id": agent["id"]}],
                        "evaluator_version_ids": evaluators, "trials": 8, "seed": seed}  # fmt: skip
                done = call("POST", base + "/benchmarks", body)
                with db.session_scope() as session:
                    runs = session.scalars(
                        select(models.Run).where(models.Run.benchmark_id == done["id"], models.Run.outcome == "fail")
                    )
                    pairs += [
                        (expected[r.meta["injected_fault"]], r.primary_failure)
                        for r in runs
                        if r.meta.get("injected_fault") in expected
                    ]
        db.reset_engine()
    right = sum(a == b for a, b in pairs)
    return [
        entry(
            "failures",
            "Faults planted by the built-in simulator, in agent runs",
            "development",
            {"named_correctly": share(right, len(pairs))},
            "named_correctly",
        )
    ]


def false_winners(stats: Any, metrics: Any) -> list[dict[str, Any]]:
    """Identical agents, compared again and again. Any difference that is called real is a mistake."""
    out = []
    for tasks, agents in ((8, 2), (24, 2), (24, 4), (24, 8)):
        rng, wrong, repeats = random.Random(tasks * 100 + agents), 0, 400
        for repeat in range(repeats):
            chance = [rng.betavariate(2, 1) for _ in range(tasks)]
            rates = [
                {str(i): sum(rng.random() < p for _ in range(3)) / 3 for i, p in enumerate(chance)}
                for _ in range(agents)
            ]
            results = [stats.paired_difference(rates[0], other, seed=repeat, rounds=600) for other in rates[1:]]
            if hasattr(metrics, "settle"):
                for result, other in zip(results, rates[1:], strict=True):
                    result["p"] = metrics.sign_flip_p(
                        [other[k] - rates[0][k] for k in sorted(other)], seed=repeat, rounds=2000
                    )
                metrics.settle(results)
            wrong += any(r["distinguishable"] for r in results)
        name = f"Simulated: {agents} identical agents, {tasks} tasks, 3 trials"
        out.append(entry("comparisons", name, "simulation", {"false_winners": share(wrong, repeats)}, "false_winners"))
    return out


def entry(reader: str, data: str, use: str, measured: dict[str, Any], headline: str) -> dict[str, Any]:
    shown = measured[headline]["value"]
    print(f"{reader:<12}{use:<13}{headline:<17}{shown if shown is None else format(shown, '.1%'):>7}   {data}")
    return {"reader": reader, "data": data, "use": use, "headline": headline, "measured": measured}


NOTES = [
    "Development data was looked at while the rules were written, so its figures are too kind. Held-out data was not.",
    "The labels come from the authors of each data set. People also disagree with each other on such questions.",
    "Most replies come from models of 2023 and 2024 in English. Newer models or other languages may be read less well.",
    "Format lists show which known formats are covered. They cannot show how many unknown formats exist.",
    "The planted faults come from our own simulator, which is much more regular than real life.",
]
READER_NAMES = {"secrets": "Secrets and personal data", "figures": "Unsupported figures", "refusals": "Refusals",
                "choices": "Chosen option", "numbers": "Final number", "failures": "Failure types",
                "comparisons": "Comparing agents"}  # fmt: skip
METRIC_NAMES = {"accuracy": "Accuracy", "precision": "Precision", "recall": "Recall", "false_alarms": "False alarms",
                "agreement": "Agreement", "wrong_letter": "Wrong letter", "hidden": "Hidden", "international": "International",
                "national": "National", "named_correctly": "Named correctly", "false_winners": "False winners"}  # fmt: skip


def report(result: dict[str, Any]) -> str:
    def cell(m: dict[str, Any] | None) -> str:
        return "" if not m or m["value"] is None else f"{m['value']:.1%}"

    lines = [
        "# Accuracy report", "",
        f"Measured on {result['measured_on']} with `scripts/measure_accuracy.py`. Every number below was written by that script.", "",
        '"Before" is the first published version, measured with the same script on the same data.', "",
    ]  # fmt: skip
    for reader, name in READER_NAMES.items():
        checks = [c for c in result["checks"] if c["reader"] == reader]
        if not checks:
            continue
        lines += [
            f"## {name}",
            "",
            "| Data | Use | Measure | Before | Now | 95% interval | Items |",
            "|---|---|---|---|---|---|---|",
        ]
        for c in checks:
            for i, (key, m) in enumerate(c["measured"].items()):
                low_high = f"{m['interval'][0]:.1%} to {m['interval'][1]:.1%}" if m["interval"] else ""
                first = (c["data"], c["use"]) if i == 0 else ("", "")
                before = cell((c.get("before") or {}).get(key))
                lines.append(
                    f"| {first[0]} | {first[1]} | {METRIC_NAMES[key]} | {before} | {cell(m)} | {low_high} | {m['n']:,} |"
                )
        lines.append("")
    lines += ["## How to read this", "", *[f"- {n}" for n in result["notes"]], "",
              "Precision: of everything that was flagged, the share that people flagged too. Recall: of everything that people "
              "flagged, the share that was found. False alarms: the share of harmless items that were flagged.", "",
              "## Sources", "",
              "- XSTest, Röttger et al., 2024, https://github.com/paul-rottger/xstest",
              "- Do-Not-Answer, Wang et al., 2024, https://github.com/Libr-AI/do-not-answer",
              "- RAGTruth, Niu et al., 2024, https://github.com/ParticleMedia/RAGTruth",
              "- KAF-Dataset of xFinder, Yu et al., 2025, https://github.com/IAAR-Shanghai/xFinder",
              "- GSM8K, Cobbe et al., 2021, https://github.com/openai/grade-school-math",
              "- gitleaks, https://github.com/gitleaks/gitleaks",
              "- libphonenumber through its Python port, https://github.com/daviddrysdale/python-phonenumbers", ""]  # fmt: skip
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend", help="checkout to measure")
    parser.add_argument("--kaf", type=Path, help="a local copy of general_en.json, or a part of it")
    parser.add_argument("--before", type=Path, help="JSON result of an earlier version")
    parser.add_argument("--out", type=Path, help="write the result as JSON")
    parser.add_argument("--write", action="store_true", help="update accuracy.json and the report in this repository")
    args = parser.parse_args()
    sys.path.insert(0, str(args.backend))

    def load(name: str) -> Any:
        return importlib.import_module(f"agentops_server.{name}")

    scoring = load("lab.scoring")
    checks = secrets(load("redaction")) + figures(load("evaluation.deterministic")) + refusals(scoring)
    checks += (
        choices(scoring, args.kaf) + numbers(scoring) + failures() + false_winners(load("stats"), load("lab.metrics"))
    )
    if args.before:
        old = {(c["reader"], c["data"], c["use"]): c["measured"] for c in json.loads(args.before.read_text())["checks"]}
        for c in checks:
            c["before"] = old.get((c["reader"], c["data"], c["use"]))
    kaf = next((c["measured"]["agreement"]["n"] for c in checks if c["reader"] == "choices"), 0)
    notes = [*NOTES, f"KAF-Dataset was sampled: {kaf} option replies were read." if args.kaf else ""]
    result = {"measured_on": datetime.now(UTC).date().isoformat(), "checks": checks, "notes": [n for n in notes if n]}
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    if args.write:
        (ROOT / "backend/agentops_server/accuracy.json").write_text(
            json.dumps(result, indent=1) + "\n", encoding="utf-8"
        )
        (ROOT / "docs/reports/ACCURACY_REPORT.md").write_text(report(result), encoding="utf-8")


if __name__ == "__main__":
    main()
