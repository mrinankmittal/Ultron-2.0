"""Reminders fire once, including after a new Scheduler is attached to the same file."""

from __future__ import annotations

import time
from pathlib import Path

from ultron.events import EventBus, SpeakRequest
from ultron.memory.db import Database
from ultron.memory.scheduler import Scheduler
from ultron.memory.store import Store


def _wait(items: list[object], timeout: float = 2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if items:
            return True
        time.sleep(0.04)
    return False


def test_due_reminder_fires_once(tmp_path: Path, bus: EventBus) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    store.add_reminder("tea", time.time() - 1)
    spoken: list[str] = []
    toasts: list[str] = []
    bus.subscribe(SpeakRequest, lambda e: spoken.append(e.text))
    scheduler = Scheduler(
        store, bus, notifier=lambda title, message: toasts.append(message) or True
    )
    scheduler.start()
    try:
        assert _wait(spoken)
        time.sleep(0.2)
    finally:
        scheduler.stop(timeout=1)
    assert spoken == ["Reminder: tea"]
    assert toasts == ["tea"]
    row = store.db.fetchone("SELECT fired_at FROM reminders WHERE text = ?", ("tea",))
    assert row is not None and row[0] is not None


def test_reminder_survives_restart(tmp_path: Path, bus: EventBus) -> None:
    path = tmp_path / "ultron.db"
    Store(Database(path)).add_reminder("stretch", time.time() + 0.4)
    store = Store(Database(path))
    spoken: list[str] = []
    bus.subscribe(SpeakRequest, lambda e: spoken.append(e.text))
    scheduler = Scheduler(store, bus, notifier=lambda title, message: True)
    scheduler.start()
    try:
        assert _wait(spoken, timeout=2.5)
    finally:
        scheduler.stop(timeout=1)
    assert spoken == ["Reminder: stretch"]
    assert store.db.fetchone("SELECT fired_at FROM reminders")[0] is not None  # type: ignore[index]


def test_fired_reminder_is_not_repeated_on_a_new_scheduler(tmp_path: Path) -> None:
    path = tmp_path / "ultron.db"
    store = Store(Database(path))
    store.add_reminder("once", time.time() - 1)
    first = EventBus()
    spoken: list[str] = []
    first.subscribe(SpeakRequest, lambda e: spoken.append(e.text))
    a = Scheduler(store, first, notifier=lambda title, message: True)
    a.start()
    assert _wait(spoken)
    a.stop(timeout=1)
    second = EventBus()
    again: list[str] = []
    second.subscribe(SpeakRequest, lambda e: again.append(e.text))
    b = Scheduler(Store(Database(path)), second, notifier=lambda title, message: True)
    b.start()
    time.sleep(0.25)
    b.stop(timeout=1)
    assert spoken == ["Reminder: once"]
    assert again == []


def test_kick_picks_up_a_new_row(tmp_path: Path, bus: EventBus) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    spoken: list[str] = []
    bus.subscribe(SpeakRequest, lambda e: spoken.append(e.text))
    scheduler = Scheduler(store, bus, notifier=lambda title, message: True)
    scheduler.start()
    try:
        store.add_reminder("now", time.time() - 0.1)
        scheduler.kick()
        assert _wait(spoken)
    finally:
        scheduler.stop(timeout=1)
    assert spoken == ["Reminder: now"]
