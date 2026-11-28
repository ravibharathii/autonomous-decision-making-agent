"""A Strands model that replays scripted turns, so the real agent loop runs with no provider."""

import json
from collections.abc import AsyncIterator
from typing import Any

from strands.models.model import Model


def tool_call(name: str, arguments: dict[str, Any], call_id: str) -> dict[str, Any]:
    """One scripted model turn that asks Strands to run a tool."""
    return {"tool": name, "input": arguments, "id": call_id}


class ScriptedModel(Model):
    """Each stream() call plays the next scripted turn (one or several tool calls) and records
    what the model was shown."""

    def __init__(self, turns: list[Any]) -> None:
        self.turns = list(turns)
        self.requests: list[dict[str, Any]] = []

    def update_config(self, **model_config: Any) -> None:
        """No configuration."""

    def get_config(self) -> Any:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise NotImplementedError("Strands uses a tool for structured output")

    async def stream(  # type: ignore[override]
        self,
        messages: Any,
        tool_specs: Any = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        self.requests.append(
            {
                "messages": json.loads(json.dumps(messages, default=str)),
                "tools": [spec["name"] for spec in tool_specs or []],
                "system_prompt": system_prompt,
            }
        )
        turn = self.turns.pop(0)
        calls = turn if isinstance(turn, list) else [turn]
        yield {"messageStart": {"role": "assistant"}}
        for call in calls:
            yield {
                "contentBlockStart": {
                    "start": {"toolUse": {"toolUseId": call["id"], "name": call["tool"]}}
                }
            }
            yield {
                "contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(call["input"])}}}
            }
            yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "tool_use"}}
        yield {
            "metadata": {
                "usage": {"inputTokens": 100, "outputTokens": 20, "totalTokens": 120},
                "metrics": {"latencyMs": 1},
            }
        }
