"""Ask the supervisor for one decision. It does not carry the action out."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ultron.agents.supervisor import consult
from ultron.memory.store import Store
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class ConsultArgs(ToolArgs):
    text: str = Field(min_length=1, max_length=500)


class Consult(Tool[ConsultArgs]):
    """Read context and memory, then recommend one next step."""

    name = "consult"
    risk = Risk.LOCAL_ACTION
    Args = ConsultArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: ConsultArgs) -> ToolResult:
        decision = consult(self._store, args.text)
        return ToolResult.done(decision.summary)


def consult_tools(store: Store) -> list[Tool[Any]]:
    return [Consult(store)]
