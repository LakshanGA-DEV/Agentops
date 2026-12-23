"""Evaluator contract and registry.

Third parties can add evaluators without touching this code: publish a class through the 'agentops.evaluators'
entry-point group, and it appears in the interface with a form generated from its config model.
"""

from __future__ import annotations

import builtins
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ..adapters import ProviderAdapter


@dataclass
class EvalContext:
    """What an evaluator may look at: observable behaviour only."""

    run_id: str
    input: Any
    output: Any
    expected: Any = None
    criteria: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # {name, arguments, status, output, span_id}
    status: str = "completed"
    error_type: str = ""
    duration_ms: float | None = None
    cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    retries: int = 0
    repeat: int = 0
    seed: int = 0
    resolve_adapter: Callable[[str, str | None], ProviderAdapter] | None = None


@dataclass
class EvalResult:
    score: float | None
    explanation: str
    criteria: str = ""
    evidence: Any = None
    status: str = "scored"  # scored | skipped | error
    judge_provider: str = ""
    judge_model: str = ""
    judge_tokens: tuple[int | None, int | None] = (None, None)

    @classmethod
    def skipped(cls, why: str) -> EvalResult:
        return cls(None, why, status="skipped")

    @classmethod
    def error(cls, why: str) -> EvalResult:
        return cls(None, why, status="error")


class StrictConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evaluator(ABC):
    type: ClassVar[str]
    title: ClassVar[str]
    description: ClassVar[str]
    nature: ClassVar[str] = "objective"  # objective | subjective
    default_threshold: ClassVar[float] = 1.0
    config_model: ClassVar[builtins.type[BaseModel]] = StrictConfig

    @abstractmethod
    def evaluate(self, ctx: EvalContext, config: Any) -> EvalResult: ...


REGISTRY: dict[str, Evaluator] = {}


def register(cls: type[Evaluator]) -> type[Evaluator]:
    if cls.type in REGISTRY:
        raise ValueError(f"An evaluator of type '{cls.type}' is already registered")
    REGISTRY[cls.type] = cls()
    return cls


def load_plugins() -> None:
    for entry in entry_points(group="agentops.evaluators"):
        cls = entry.load()
        if cls.type not in REGISTRY:
            register(cls)
