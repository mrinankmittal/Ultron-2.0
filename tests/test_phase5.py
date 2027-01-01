"""Phase 5 acceptance: persist turns, voice reminder path, UI history delete."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from ultron.config import Settings
from ultron.core.assistant import Assistant
from ultron.events import EventBus, Reply, SpeakRequest, TextInput
from ultron.memory.audit import AuditLog
from ultron.memory.db import Database
from ultron.memory.scheduler import Scheduler
from ultron.memory.store import Store
from ultron.tools.notes import memory_tools
from ultron.tools.registry import Registry
from ultron.ui.server import UIServer


def _run_turn(assistant: Assistant, text: str) -> None:
    assistant.start()
    try:
        assistant.handle(TextInput(text=text))
    finally:
        assistant.stop(timeout=2)


def test_turns_and_notes_are_written_to_the_store(settings: Settings, bus: EventBus) -> None:
    store = Store(Database(settings.paths.db_path))
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(memory_tools(store)),
        audit=AuditLog(store.db),
        store=store,
    )
    _run_turn(assistant, "remember that the gate code is 1234")
    assert replies and "Noted" in replies[0]
    assert store.list_notes()[0].body == "the gate code is 1234"
    messages = store.recent_messages()
    assert any(m.role == "user" and "gate code" in m.text for m in messages)
    assert any(m.role == "assistant" and "Noted" in m.text for m in messages)


def test_reminder_phrase_writes_a_row(settings: Settings, bus: EventBus) -> None:
    store = Store(Database(settings.paths.db_path))
    frozen = datetime(2026, 10, 24, 9, 0, 0)
    replies: list[str] = []
    bus.subscribe(Reply, lambda e: replies.append(e.text))
    assistant = Assistant(
        settings,
        bus,
        registry=Registry(memory_tools(store, clock=lambda: frozen)),
        store=store,
    )
    _run_turn(assistant, "remind me to stretch in 8 seconds")
    assert replies and "stretch" in replies[0]
    pending = store.pending_reminders(frozen.timestamp())
    assert len(pending) == 1 and pending[0].text == "stretch"
    assert abs(pending[0].fire_at - (frozen.timestamp() + 8)) < 0.01


def test_deleting_history_from_the_ui_empties_the_table(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    store.add_turn("hello", "hi")
    store.add_note("keep me")
    server = UIServer(settings, bus, store=store)
    data = server.get_data()
    assert data["summary"]["history"] == 2
    assert data["notes"][0]["title"] == "keep me"
    result = server.clear_data("history")
    assert result["ok"] is True
    assert result["summary"]["history"] == 0
    assert store.summary()["history"] == 0
    assert store.db.fetchall("SELECT * FROM messages") == []
    assert store.list_notes()[0].title == "keep me"
    bad = server.clear_data("contacts")
    assert bad["ok"] is False


def test_due_reminder_fires_after_a_new_scheduler_starts(tmp_path: Path, bus: EventBus) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    now = 1_700_000_000.0
    store.add_reminder("stretch", now + 8)
    clock = {"t": now}
    first = Scheduler(store, bus, clock=lambda: clock["t"], notifier=lambda *_: True)
    first.start()
    first.stop(1.0)
    assert store.pending_reminders(now)[0].text == "stretch"

    spoken: list[str] = []
    fired = threading.Event()
    bus.subscribe(SpeakRequest, lambda e: spoken.append(e.text) or fired.set())
    clock["t"] = now + 9
    second = Scheduler(store, bus, clock=lambda: clock["t"], notifier=lambda *_: True)
    second.start()
    try:
        assert fired.wait(2.0), "reminder did not fire after restart"
        assert spoken and "stretch" in spoken[0]
        assert store.due_reminders(clock["t"]) == []
    finally:
        second.stop(1.0)
