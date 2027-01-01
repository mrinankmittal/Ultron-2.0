"""SQLite store, clock phrases, and secret redaction on write."""

from __future__ import annotations

import io
import logging
from datetime import datetime
from pathlib import Path

from ultron.logging_setup import SecretFilter
from ultron.memory.audit import AuditLog, redact_text
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.memory.when import parse_clock, resolve_fire_at, spoken_when
from ultron.tools.notes import (
    CompleteTask,
    CreateNote,
    CreateReminder,
    CreateTask,
    ListNotes,
    ListReminders,
    ListTasks,
)


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


def test_notes_tasks_and_reminders_round_trip(tmp_path: Path) -> None:
    store = _store(tmp_path)
    note = store.add_note("buy milk")
    store.add_task("call mom")
    reminder = store.add_reminder("stretch", 1_700_000_000.0)
    assert note.title == "buy milk"
    assert store.list_notes()[0].body == "buy milk"
    assert store.list_tasks()[0].title == "call mom"
    done = store.complete_task("mom")
    assert done is not None and done.title == "call mom"
    assert store.list_tasks() == []
    assert store.pending_reminders(1_699_999_000.0)[0].id == reminder.id
    assert store.due_reminders(1_700_000_001.0)[0].id == reminder.id
    assert store.mark_fired(reminder.id, 1_700_000_001.0) is True
    assert store.mark_fired(reminder.id, 1_700_000_002.0) is False
    assert store.due_reminders(1_700_000_010.0) == []


def test_conversation_turns_and_clear_history(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.add_turn("hello", "hi there")
    store.add_turn("note buy milk", "Noted: buy milk")
    assert store.summary()["history"] == 4
    assert {m.role for m in store.recent_messages()} == {"user", "assistant"}
    deleted = store.clear("history")
    assert deleted >= 4
    assert store.summary()["history"] == 0
    assert store.db.fetchall("SELECT id FROM conversations") == []
    store.add_turn("again", "ok")
    assert store.summary()["history"] == 2


def test_preferences_survive_rewrite(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.pref_set("voice", "eric")
    store.pref_set("voice", "aria")
    assert store.pref_get("voice") == "aria"
    assert store.summary()["preferences"] == 1


def test_migrations_are_applied_once(tmp_path: Path) -> None:
    path = tmp_path / "ultron.db"
    first = Database(path)
    second = Database(path)
    rows = first.fetchall("SELECT id FROM schema_migrations")
    assert rows == second.fetchall("SELECT id FROM schema_migrations")
    assert [row[0] for row in rows] == [1, 2, 3, 4, 5, 6, 7, 8, 9]


def test_parse_clock_and_relative_offsets() -> None:
    assert parse_clock("7:30 am") == (7, 30)
    assert parse_clock("7 pm") == (19, 0)
    assert parse_clock("19:30") == (19, 30)
    assert parse_clock("7:60") is None
    assert parse_clock("10.06 am") == (10, 6)
    assert parse_clock("10.13 am") == (10, 13)
    assert parse_clock("10.6") == (10, 6)
    assert parse_clock("6.00") == (6, 0)
    now = datetime(2026, 10, 24, 9, 0, 0)
    assert resolve_fire_at(now, seconds=8) == datetime(2026, 10, 24, 9, 0, 8)
    assert resolve_fire_at(now, minutes=2) == datetime(2026, 10, 24, 9, 2, 0)
    later = resolve_fire_at(now, when="7:30 am")
    assert later == datetime(2026, 10, 25, 7, 30, 0)
    same_day = resolve_fire_at(now, when="11:00 am")
    assert same_day == datetime(2026, 10, 24, 11, 0, 0)
    assert spoken_when(now.replace(second=8), now) == "in 8 seconds"


def test_memory_tools_speak_the_result(tmp_path: Path) -> None:
    store = _store(tmp_path)
    now = datetime(2026, 10, 24, 9, 0, 0)
    note = CreateNote(store).run(CreateNote.Args(text="buy milk"))
    assert note.ok and "buy milk" in note.message
    listed = ListNotes(store).run(ListNotes.Args())
    assert "buy milk" in listed.message
    CreateTask(store).run(CreateTask.Args(title="call mom"))
    assert "call mom" in ListTasks(store).run(ListTasks.Args()).message
    done = CompleteTask(store).run(CompleteTask.Args(title="call"))
    assert done.ok
    reminder = CreateReminder(store, clock=lambda: now).run(
        CreateReminder.Args(text="stretch", seconds=8)
    )
    assert reminder.ok and "stretch" in reminder.message and "seconds" in reminder.message
    pending = ListReminders(store, clock=lambda: now.timestamp()).run(ListReminders.Args())
    assert "stretch" in pending.message


def test_facts_episodes_and_recall(tmp_path: Path) -> None:
    from ultron.router import route
    from ultron.tools.recall import ForgetMemory, RecallMemory, SaveFact, SaveProcedure

    store = _store(tmp_path)
    assert store.note_episode(process="Code", project="Ultron 2.0", workflow="coding") == "opened"
    assert "Ultron 2.0" in store.session_speech()
    assert store.note_episode(process="Code", project="Ultron 2.0", workflow="coding") == "same"
    assert store.note_episode(process="WINWORD", project="Report", workflow="reading") == "opened"
    assert "Report" in store.session_speech()
    assert store.add_fact("the project uses SQLite") == "the project uses SQLite"
    assert store.add_fact("api key sk-live-SECRETVALUE1") is None
    assert store.add_fact("my bank password is open") is None
    saved = store.add_procedure("backup", "copy the database")
    assert saved is not None and saved[0] == "backup"
    spoken = store.recall_speech("sqlite")
    assert "SQLite" in spoken
    heard = route("keep in mind the desk is by the window", apps={}, sites={})
    assert heard is not None and heard.tool == "save_fact"
    assert route("remember that buy milk", apps={}, sites={}).tool == "create_note"  # type: ignore[union-attr]
    fact = SaveFact(store).run(SaveFact.Args(text="the desk is by the window"))
    assert fact.ok
    procedure = SaveProcedure(store).run(SaveProcedure.Args(text="backup: copy the database"))
    assert procedure.ok
    recalled = RecallMemory(store).run(RecallMemory.Args(text="desk"))
    assert "desk" in recalled.message
    forgotten = ForgetMemory(store).run(ForgetMemory.Args(text="desk"))
    assert forgotten.ok
    assert "nothing stored" in store.recall_speech("desk")


def test_api_key_never_reaches_the_database_or_logs(tmp_path: Path) -> None:
    key = "sk-live-TESTKEY99"
    path = tmp_path / "ultron.db"
    store = Store(Database(path))
    store.add_note(f"token is {key}")
    store.add_turn(f"my key is {key}", f"saved {key}")
    store.add_reminder(f"renew {key}", 1_700_000_000.0)
    AuditLog(store.db).record(
        tool="create_note",
        args={"api_key": key, "text": key},
        status="ok",
        duration_ms=1,
        message=key,
    )
    blob = path.read_bytes()
    assert key.encode("ascii") not in blob
    assert b"sk-live" not in blob
    assert redact_text(f"token is {key}") == "token is ***"

    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.addFilter(SecretFilter())
    logger = logging.getLogger("ultron.test.secrets")
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    logger.error("user said %s", key)
    logger.removeHandler(handler)
    text = buffer.getvalue()
    assert key not in text
    assert "[REDACTED]" in text
