"""LangChain and LangGraph: pass the handler in `config={"callbacks": [handler]}`."""

from __future__ import annotations

from typing import Any
from uuid import UUID

try:
    from langchain_core.callbacks import BaseCallbackHandler
except ImportError as exc:  # pragma: no cover
    raise ImportError("Install langchain-core to use this integration") from exc

from ..client import AgentOps, Run, Span


class AgentOpsCallbackHandler(BaseCallbackHandler):
    """Turns one top-level invocation into one run, with nested spans for chains, model calls and tools."""

    raise_error = False

    def __init__(self, client: AgentOps, agent: str, framework: str = "langgraph") -> None:
        self.client, self.agent, self.framework = client, agent, framework
        self._runs: dict[UUID, Run] = {}  # root callback id -> run
        self._spans: dict[UUID, Span] = {}
        self._roots: dict[UUID, UUID] = {}  # any callback id -> its root

    def _open(self, run_id: UUID, parent_run_id: UUID | None, input: Any) -> tuple[Run, Span | None]:
        root = self._roots.get(parent_run_id, run_id) if parent_run_id else run_id
        self._roots[run_id] = root
        if root not in self._runs:
            self._runs[root] = Run(self.client, self.agent, input, self.framework, {})
        return self._runs[root], self._spans.get(parent_run_id) if parent_run_id else None

    def _span(self, kind: str, name: str, run_id: UUID, parent: UUID | None, input: Any, **options: Any) -> None:
        run, above = self._open(run_id, parent, input)
        self._spans[run_id] = Span(run, name[:200] or kind, kind, input, parent=above, **options)

    def _close(self, run_id: UUID, output: Any = None, error: BaseException | None = None) -> None:
        span = self._spans.pop(run_id, None)
        if span:
            span.end(output=output, error=error)
        root = self._roots.pop(run_id, None)
        if root == run_id and (run := self._runs.pop(run_id, None)):
            run.end("failed" if error else "completed", output=output, error=error)

    # ------------------------------------------------------------ callbacks

    def on_chain_start(
        self,
        serialized: Any,
        inputs: Any,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kw: Any,
    ) -> None:
        name = kw.get("name") or (serialized or {}).get("name") or "chain"
        self._span("step" if parent_run_id else "agent", name, run_id, parent_run_id, _plain(inputs))

    def on_chain_end(self, outputs: Any, *, run_id: UUID, **kw: Any) -> None:
        self._close(run_id, _plain(outputs))

    def on_chain_error(self, error: BaseException, *, run_id: UUID, **kw: Any) -> None:
        self._close(run_id, error=error)

    def on_chat_model_start(
        self, serialized: Any, messages: Any, *, run_id: UUID, parent_run_id: UUID | None = None, **kw: Any
    ) -> None:
        self._model(serialized, [_plain(group) for group in messages], run_id, parent_run_id, kw)

    def on_llm_start(
        self, serialized: Any, prompts: list[str], *, run_id: UUID, parent_run_id: UUID | None = None, **kw: Any
    ) -> None:
        self._model(serialized, prompts, run_id, parent_run_id, kw)

    def _model(self, serialized: Any, input: Any, run_id: UUID, parent: UUID | None, kw: dict[str, Any]) -> None:
        details = kw.get("metadata") or {}
        model = str(details.get("ls_model_name") or kw.get("name") or (serialized or {}).get("name") or "model")
        provider = str(details.get("ls_provider") or "")
        self._span("model", model, run_id, parent, input, provider=provider[:40], model=model[:120])

    def on_llm_end(self, response: Any, *, run_id: UUID, **kw: Any) -> None:
        span = self._spans.get(run_id)
        generations = [g for group in response.generations for g in group]
        if span:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
                if usage:
                    span.usage(usage.get("input_tokens"), usage.get("output_tokens"))
        self._close(run_id, [_plain(getattr(g, "message", None) or g.text) for g in generations])

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kw: Any) -> None:
        self._close(run_id, error=error)

    def on_tool_start(
        self, serialized: Any, input_str: str, *, run_id: UUID, parent_run_id: UUID | None = None, **kw: Any
    ) -> None:
        name = kw.get("name") or (serialized or {}).get("name") or "tool"
        self._span("tool", name, run_id, parent_run_id, kw.get("inputs") or input_str)

    def on_tool_end(self, output: Any, *, run_id: UUID, **kw: Any) -> None:
        self._close(run_id, _plain(output))

    def on_tool_error(self, error: BaseException, *, run_id: UUID, **kw: Any) -> None:
        self._close(run_id, error=error)


def _plain(value: Any) -> Any:
    """Messages become {role, content, tool_calls}; containers are copied."""
    if hasattr(value, "content") and hasattr(value, "type"):
        out = {"role": value.type, "content": value.content}
        if calls := getattr(value, "tool_calls", None):
            out["tool_calls"] = [{"name": c.get("name"), "arguments": c.get("args")} for c in calls]
        return out
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value
