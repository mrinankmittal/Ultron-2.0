"""Read the notice queue, and turn focus mode on or off."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ultron.memory.store import Store
from ultron.proactive.watch import FOCUS_KEY
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.voice.quiet import QUIET_KEY, parse_quiet_span


class EmptyArgs(ToolArgs):
    pass


class FocusArgs(ToolArgs):
    mode: Literal["on", "off"] = "on"


class ReadNotices(Tool[EmptyArgs]):
    """Speak queued notices and mark them delivered."""

    name = "read_notices"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: EmptyArgs) -> ToolResult:
        pending = self._store.deliver_notices()
        if not pending:
            return ToolResult.done("Nothing is waiting.")
        if len(pending) == 1:
            return ToolResult.done(pending[0])
        lines = [f"{index}. {text}" for index, text in enumerate(pending, 1)]
        return ToolResult.done(" ".join(lines))


class SetFocus(Tool[FocusArgs]):
    """Hold or resume proactive speech. Queued notices stay until you ask for them."""

    name = "set_focus"
    risk = Risk.LOCAL_ACTION
    Args = FocusArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: FocusArgs) -> ToolResult:
        self._store.pref_set(FOCUS_KEY, args.mode)
        if args.mode == "on":
            return ToolResult.done("Focus mode is on. I will hold routine notices until you ask.")
        return ToolResult.done("Focus mode is off.")


class QuietArgs(ToolArgs):
    text: str = Field(default="", max_length=80)


class SetQuietHours(Tool[QuietArgs]):
    """Hold routine spoken notices between two times. Asking still gets an answer."""

    name = "set_quiet_hours"
    risk = Risk.LOCAL_ACTION
    Args = QuietArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: QuietArgs) -> ToolResult:
        if args.text.lower() in {"", "off", "end"}:
            self._store.pref_set(QUIET_KEY, "off")
            return ToolResult.done("Quiet hours are off. Routine notices can be spoken again.")
        span = parse_quiet_span(args.text)
        if span is None:
            return ToolResult.failed("Say quiet hours from 10 pm to 7 am.")
        self._store.pref_set(QUIET_KEY, f"{span[0]}-{span[1]}")
        return ToolResult.done(
            f"Quiet hours are {span[0]} to {span[1]}. "
            "I will queue routine notices then, and still answer when you ask."
        )


def notice_tools(store: Store) -> list[Tool[Any]]:
    return [ReadNotices(store), SetFocus(store), SetQuietHours(store)]
