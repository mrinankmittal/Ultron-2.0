"""Read and write the layered memory. Notes stay on create_note.

Facts and procedures reject passwords and secret-shaped text. Episodes come
from the workspace watcher, not from these tools.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ultron.memory.store import Store
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class TextArgs(ToolArgs):
    text: str = Field(min_length=1, max_length=500)


class RecallQuery(ToolArgs):
    text: str = ""


class RecallSession(Tool[RecallQuery]):
    """Say the current workspace, if one has been recorded."""

    name = "recall_session"
    risk = Risk.SAFE
    Args = RecallQuery

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: RecallQuery) -> ToolResult:
        return ToolResult.done(self._store.session_speech())


class SaveFact(Tool[TextArgs]):
    """Store one durable fact. Secrets are refused."""

    name = "save_fact"
    risk = Risk.LOCAL_ACTION
    Args = TextArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: TextArgs) -> ToolResult:
        fact = self._store.add_fact(args.text)
        if fact is None:
            return ToolResult.failed("I will not store that. It looks private or like a secret.")
        return ToolResult.done(f"I will keep that in mind: {fact}")


class SaveProcedure(Tool[TextArgs]):
    """Store a named way of doing something. Use a colon between the name and the steps."""

    name = "save_procedure"
    risk = Risk.LOCAL_ACTION
    Args = TextArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: TextArgs) -> ToolResult:
        name, steps = _split_procedure(args.text)
        saved = self._store.add_procedure(name, steps)
        if saved is None:
            return ToolResult.failed(
                "I will not store that procedure. It looks private or like a secret."
            )
        return ToolResult.done(f"Saved the way to {saved[0]}.")


class RecallMemory(Tool[TextArgs]):
    """Search facts, procedures, and recent work episodes."""

    name = "recall_memory"
    risk = Risk.SAFE
    Args = TextArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: TextArgs) -> ToolResult:
        return ToolResult.done(self._store.recall_speech(args.text))


class ForgetMemory(Tool[TextArgs]):
    """Delete facts and procedures that match the words. Episodes stay."""

    name = "forget_memory"
    risk = Risk.CONSEQUENTIAL
    Args = TextArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def summary(self, args: TextArgs) -> str:
        return f"Forget stored facts and procedures matching {args.text!r}?"

    def run(self, args: TextArgs) -> ToolResult:
        deleted = self._store.forget_memory(args.text)
        if deleted == 0:
            return ToolResult.failed(f"I have nothing stored matching {args.text}.")
        return ToolResult.done(f"Forgot {deleted} stored item{'s' if deleted != 1 else ''}.")


def recall_tools(store: Store) -> list[Tool[Any]]:
    return [
        RecallSession(store),
        SaveFact(store),
        SaveProcedure(store),
        RecallMemory(store),
        ForgetMemory(store),
    ]


def _split_procedure(text: str) -> tuple[str, str]:
    if ":" in text:
        name, steps = text.split(":", 1)
        return name.strip() or text.strip(), steps.strip() or text.strip()
    return text.strip()[:80], text.strip()
