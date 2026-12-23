"""Validated agent configuration. A version stores exactly this structure, so a hash of it identifies behaviour."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

import jsonschema
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .sandbox import TOOLS

Permission = Literal["allow", "ask", "deny"]


class ToolGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    permission: Permission = "allow"

    @field_validator("name")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in TOOLS:
            raise ValueError(f"unknown sandbox tool '{value}'")
        return value


def check_schema(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value:
        try:
            jsonschema.Draft202012Validator.check_schema(value)
        except jsonschema.SchemaError as exc:
            raise ValueError(f"not a valid JSON Schema: {exc.message}") from exc
    return value or None


class CustomTool(BaseModel):
    """A tool that AgentOps calls over HTTP: arguments are POSTed as JSON and the JSON reply is the result."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    description: str = Field(min_length=1, max_length=1000)
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    endpoint: str = Field(pattern=r"^https?://")
    category: str = "custom"
    risk: Literal["low", "medium", "high", "critical"] = "medium"
    permission: Permission = "ask"

    _schema = field_validator("parameters")(check_schema)

    @field_validator("name")
    @classmethod
    def _no_clash(cls, value: str) -> str:
        if value in TOOLS:
            raise ValueError(f"'{value}' is already the name of a sandbox tool")
        return value


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_steps: int = Field(8, ge=1, le=50)
    timeout_s: float = Field(60, ge=1, le=900)
    max_retries: int = Field(2, ge=0, le=10)
    backoff_ms: int = Field(250, ge=0, le=30_000)
    max_output_tokens: int = Field(1024, ge=1, le=200_000)


class SyntheticProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fault_rate: float | None = Field(None, ge=0, le=1)
    susceptibility: float | None = Field(None, ge=0, le=1)
    faults: list[str] | None = None


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = "synthetic"
    model: str = "sim-comet"
    credential_id: str | None = None
    system_prompt: str = Field("", max_length=50_000)
    prompt_version_id: str | None = None
    architecture: Literal["tool_loop", "plan_then_act", "self_check"] = "tool_loop"
    temperature: float | None = Field(None, ge=0, le=2)
    tools: list[ToolGrant] = Field(default_factory=list)
    custom_tools: list[CustomTool] = Field(default_factory=list)
    limits: Limits = Field(default_factory=lambda: Limits())  # type: ignore[call-arg]
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    endpoint: str = ""  # for agents of kind "http"
    synthetic_profile: SyntheticProfile | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    _schemas = field_validator("input_schema", "output_schema")(check_schema)

    @model_validator(mode="after")
    def _unique_tools(self) -> AgentConfig:
        names = [t.name for t in self.tools] + [t.name for t in self.custom_tools]
        if len(names) != len(set(names)):
            raise ValueError("each tool may be listed only once")
        return self

    def digest(self) -> str:
        return digest(self.model_dump(mode="json"))


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
