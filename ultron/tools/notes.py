"""Notes, tasks and reminders. All writes go through Store; nothing is executed as code."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from ultron.memory.store import Store
from ultron.memory.when import resolve_fire_at, spoken_when
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class NoteArgs(ToolArgs):
    text: str = Field(min_length=1, max_length=2000)


class EmptyArgs(ToolArgs):
    pass


class TaskArgs(ToolArgs):
    title: str = Field(min_length=1, max_length=200)


class ReminderArgs(ToolArgs):
    text: str = ""
    seconds: int | None = Field(default=None, ge=1, le=86400)
    minutes: int | None = Field(default=None, ge=1, le=24 * 60)
    hours: int | None = Field(default=None, ge=1, le=72)
    when: str = ""
    kind: Literal["reminder", "alarm"] = "reminder"


class CreateNote(Tool[NoteArgs]):
    """Save a short note."""

    name = "create_note"
    risk = Risk.LOCAL_ACTION
    Args = NoteArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: NoteArgs) -> ToolResult:
        note = self._store.add_note(args.text)
        return ToolResult.done(f"Noted: {note.title}")


class ListNotes(Tool[EmptyArgs]):
    """Read back saved notes."""

    name = "list_notes"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: EmptyArgs) -> ToolResult:
        notes = self._store.list_notes()
        if not notes:
            return ToolResult.done("You have no notes yet.")
        return ToolResult.done(_join("You have", len(notes), "notes", [n.title for n in notes]))


class CreateTask(Tool[TaskArgs]):
    """Add an open task."""

    name = "create_task"
    risk = Risk.LOCAL_ACTION
    Args = TaskArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: TaskArgs) -> ToolResult:
        task = self._store.add_task(args.title)
        return ToolResult.done(f"Task added: {task.title}")


class ListTasks(Tool[EmptyArgs]):
    """Read back open tasks."""

    name = "list_tasks"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: EmptyArgs) -> ToolResult:
        tasks = self._store.list_tasks(open_only=True)
        if not tasks:
            return ToolResult.done("You have no open tasks.")
        return ToolResult.done(
            _join("You have", len(tasks), "open tasks", [t.title for t in tasks])
        )


class CompleteTask(Tool[TaskArgs]):
    """Mark a matching open task done."""

    name = "complete_task"
    risk = Risk.LOCAL_ACTION
    Args = TaskArgs

    def __init__(self, store: Store) -> None:
        self._store = store

    def run(self, args: TaskArgs) -> ToolResult:
        task = self._store.complete_task(args.title)
        if task is None:
            return ToolResult.failed(f"I couldn't find an open task matching {args.title!r}.")
        return ToolResult.done(f"Marked done: {task.title}")


class CreateReminder(Tool[ReminderArgs]):
    """Schedule a reminder or alarm that survives a restart."""

    name = "create_reminder"
    risk = Risk.LOCAL_ACTION
    Args = ReminderArgs

    def __init__(
        self,
        store: Store,
        *,
        on_change: Callable[[], None] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._on_change = on_change
        self._clock = clock or datetime.now

    def run(self, args: ReminderArgs) -> ToolResult:
        now = self._clock()
        try:
            when = resolve_fire_at(
                now,
                seconds=args.seconds,
                minutes=args.minutes,
                hours=args.hours,
                when=args.when,
            )
        except ValueError as exc:
            return ToolResult.failed(str(exc))
        label = (args.text or args.kind).strip() or args.kind
        reminder = self._store.add_reminder(label, when.timestamp(), args.kind)
        if self._on_change is not None:
            self._on_change()
        phrase = spoken_when(when, now)
        if args.kind == "alarm":
            return ToolResult.done(f"Alarm set {phrase}.")
        return ToolResult.done(f"I'll remind you to {reminder.text} {phrase}.")


class ListReminders(Tool[EmptyArgs]):
    """Read back pending reminders."""

    name = "list_reminders"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, store: Store, *, clock: Callable[[], float] | None = None) -> None:
        self._store = store
        self._clock = clock or (lambda: datetime.now().timestamp())

    def run(self, args: EmptyArgs) -> ToolResult:
        pending = self._store.pending_reminders(self._clock())
        if not pending:
            return ToolResult.done("You have no pending reminders.")
        titles = [f"{item.text} at {_clock_label(item.fire_at)}" for item in pending]
        return ToolResult.done(_join("You have", len(pending), "pending reminders", titles))


class CancelReminder(Tool[EmptyArgs]):
    """Cancel the next pending reminder."""

    name = "cancel_reminder"
    risk = Risk.LOCAL_ACTION
    Args = EmptyArgs

    def __init__(self, store: Store, *, on_change: Callable[[], None] | None = None) -> None:
        self._store = store
        self._on_change = on_change

    def run(self, args: EmptyArgs) -> ToolResult:
        reminder = self._store.cancel_latest()
        if reminder is None:
            return ToolResult.failed("There is no pending reminder to cancel.")
        if self._on_change is not None:
            self._on_change()
        return ToolResult.done(f"Cancelled the reminder to {reminder.text}.")


def memory_tools(
    store: Store,
    *,
    on_reminder: Callable[[], None] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> list[Tool[Any]]:
    from ultron.tools.consult import consult_tools
    from ultron.tools.notices import notice_tools
    from ultron.tools.recall import recall_tools

    return [
        CreateNote(store),
        ListNotes(store),
        CreateTask(store),
        ListTasks(store),
        CompleteTask(store),
        CreateReminder(store, on_change=on_reminder, clock=clock),
        ListReminders(store),
        CancelReminder(store, on_change=on_reminder),
        *recall_tools(store),
        *consult_tools(store),
        *notice_tools(store),
    ]


def _clock_label(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%I:%M %p").lstrip("0")


def _join(prefix: str, count: int, noun: str, titles: list[str]) -> str:
    head = titles[:4]
    spoken = "; ".join(head)
    extra = f" and {count - len(head)} more" if count > len(head) else ""
    return f"{prefix} {count} {noun}. {spoken}{extra}."
