"""Evaluation engine."""

from . import code, deterministic, judge  # noqa: F401  (importing registers the built-in evaluators)
from .base import REGISTRY, EvalContext, EvalResult, Evaluator, load_plugins, register

load_plugins()

__all__ = ["REGISTRY", "EvalContext", "EvalResult", "Evaluator", "register"]
