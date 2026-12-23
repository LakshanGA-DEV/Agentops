# Model providers

| Provider | API | Images | Token probabilities | Streaming | Checked against |
|---|---|---|---|---|---|
| Built-in simulator | none | no | no | no | itself |
| OpenAI | Chat Completions | yes | yes | yes | a local stand-in server |
| Anthropic Claude | Messages | yes | no | no | a local stand-in server |
| Google Gemini | generateContent | yes | no | no | a local stand-in server |
| Open-weight model server (Ollama, vLLM, LM Studio, llama.cpp) | OpenAI-style | yes | if the server has it | yes | a local stand-in server |
| Custom HTTP provider | below | no | no | no | a local stand-in server |

**No real provider was called.** The request formats follow the official documentation as read in December 2026. Use **Test connection** first, and one short run before a benchmark.

Provider details that affect results:

- Anthropic's API version `2026-10-21` has no `temperature`, `top_p` or `top_k`. The adapter leaves them out.
- A seed is a request. Some providers ignore it, and none guarantees identical answers.
- Costs use the prices that you enter. A model without a price shows "n/a", never zero.

## Custom HTTP provider

AgentOps sends a POST request with `Authorization: Bearer <key>` if you set one:

```json
{"model": "m", "system": "...", "messages": [{"role": "user", "content": "..."}], "tools": [], "temperature": null, "max_tokens": 1024, "seed": 1}
```

Reply with text, tool calls, or both. `usage` and `model` are optional:

```json
{"text": "The answer", "tool_calls": [{"id": "1", "name": "search", "arguments": {"q": "x"}}], "usage": {"input_tokens": 10, "output_tokens": 5}, "model": "m-2026-12"}
```

## Your own agent behind an endpoint

An agent of the kind "Call my endpoint" receives `{"run_id", "input", "trial", "seed"}` and answers:

```json
{"output": "Final answer", "usage": {"input_tokens": 100, "output_tokens": 20}, "steps": [{"kind": "tool", "name": "search", "input": {}, "output": {}, "error": null}]}
```

Reported steps appear in the trace, marked as reported by the agent.

## The simulator

`sim-atlas`, `sim-comet` and `sim-ember` are fictional. For agent runs, the simulator follows fixed rules for a few kinds of task (such as `Calculate 7 * 6.` or `What is the status of order ORD-1001?`) and injects faults with chosen rates. For model evaluations it picks a right or wrong answer by chance. It understands nothing. Its use is to test AgentOps and to learn how to read results.
