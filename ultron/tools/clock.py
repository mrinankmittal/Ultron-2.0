"""Spoken local time for greetings and workflows."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class EmptyArgs(ToolArgs):
    pass


class LocalTime(Tool[EmptyArgs]):
    """Say the current local time."""

    name = "local_time"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or datetime.now

    def run(self, args: EmptyArgs) -> ToolResult:
        now = self._clock()
        return ToolResult.done(f"It is {now:%A}, {now:%d %B}, {now:%I:%M %p}.")
