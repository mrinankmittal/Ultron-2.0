"""Provider contract and the plain data that crosses it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

Message = dict[str, Any]  # {"role": "system" | "user" | "assistant", "content": str}


@dataclass(frozen=True, slots=True)
class ToolCall:
    """What the model asked for, exactly as it said it. Validated later, never trusted."""

    name: str
    arguments: Any  # usually a dict; anything else is rejected by the orchestrator


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    model: str = ""
    seconds: float = 0.0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class HealthReport:
    ok: bool
    detail: str


class LLMProvider(Protocol):
    name: str
    model: str

    def chat(
        self, messages: Sequence[Message], tools: Sequence[dict[str, Any]], timeout: float
    ) -> LLMResponse:
        """One round trip. Raises ``ProviderError`` when the model cannot be reached or fails."""
        ...

    def health(self, timeout: float) -> HealthReport: ...


def tool_schema(name: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """The OpenAI-style function schema both Ollama and cloud endpoints accept."""
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": parameters},
    }
