# Product requirements

## Problem

Agents are not deterministic. One successful demo says little about the next hundred runs. Someone who builds an agent needs to know how often it fails, where, why, at what cost, and whether a change helped.

## Who it is for

| Person | Needs |
|---|---|
| Developer of an agent | Find the step that failed. Compare two versions fairly. |
| Student or researcher | Repeatable experiments, honest statistics, exportable data |
| Reviewer | Approve risky actions, check a judge's scores |
| Owner of a small team | Roles, costs, history of changes |

## Requirements and where they are met

State: **V** implemented and verified by tests, **N** implemented but not verified in real use, **P** partial.

| # | Requirement | State | Where |
|---|---|---|---|
| A1 | Run an agent with model, prompt, tools, limits and retries | V | `engine/runtime.py` |
| A2 | Call an agent over HTTP, or report from a Python process | V | `runtime.py`, `sdk/python` |
| A3 | Real model providers | N | `adapters/`, tested with stand-in servers |
| B1 | Traces with nested steps, tokens, errors and redaction | V | `engine/tracing.py`, `redaction.py` |
| B2 | OpenTelemetry input | V | `ingest.py`, tested with the official Python exporter |
| C1 | Objective evaluators, judges, custom code | V | `evaluation/`. A real judge model: N |
| C2 | Human review and agreement with evaluators | V | `evaluation/validation.py` |
| D1 | Paired benchmarks with repeated trials and intervals | V | `engine/benchmarks.py` |
| D2 | Quality gate on screen and in a build pipeline | V | `engine/gate.py`, `agentops_sdk` command |
| D3 | Two runs side by side, and a run as a test case | V | `engine/align.py`, `api/quality.py` |
| E1 | Failure types with evidence | V | `reliability.py` |
| E2 | Measured accuracy of the automatic checks | V on public data and known formats | `scripts/measure_accuracy.py` |
| F1 | Security tests with severity and remediation | V | `security_suite.py` |
| G1 | Cost from versioned prices, unknown stays unknown | V | `pricing.py` |
| H1 | Dataset versions, import, export, validation | V | `datasets.py` |
| I1 | Approval bound to an exact payload | V | `api/governance.py`, `runtime.py` |
| J1 | Experiments with reports | V | `reports.py` |
| K1 | Model Intelligence Lab | V with the simulator, N with real models | `lab/` |
| L1 | Works without any API key | V | simulator |
| L2 | Accessible and usable from phone to desktop | P | automatic checks on every screen; no test with a screen reader user |

## Not goals

A hosted service, billing, training models, a leaderboard, and a single score for "intelligence".
