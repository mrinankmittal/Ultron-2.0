"""Start or stop the microphone from a spoken command."""

from __future__ import annotations

from collections.abc import Callable

from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class EmptyArgs(ToolArgs):
    pass


class StartListening(Tool[EmptyArgs]):
    """Turn the microphone on."""

    name = "start_listening"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, apply: Callable[[bool], None]) -> None:
        self._apply = apply

    def run(self, args: EmptyArgs) -> ToolResult:
        self._apply(True)
        return ToolResult.done("Listening.")


class StopListening(Tool[EmptyArgs]):
    """Turn the microphone off."""

    name = "stop_listening"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, apply: Callable[[bool], None]) -> None:
        self._apply = apply

    def run(self, args: EmptyArgs) -> ToolResult:
        self._apply(False)
        return ToolResult.done("Microphone off.")
