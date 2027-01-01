"""Proactive notices come from episode timing, not from a mood model."""

from pathlib import Path

from ultron.events import EventBus, SpeakRequest
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.proactive.watch import LONG_SESSION, SWITCHING, ProactiveWatch
from ultron.router import route
from ultron.tools.notices import ReadNotices


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


def _watch(bus: EventBus, store: Store, **kwargs: object) -> ProactiveWatch:
    settings = {
        "enabled": True,
        "speak": True,
        "long_session_min": 90,
        "switch_window_min": 10,
        "switch_count": 4,
        "clock": lambda: 1_000_000.0,
    }
    settings.update(kwargs)
    return ProactiveWatch(bus, store, **settings)  # type: ignore[arg-type]


def test_a_long_coding_stretch_is_queued_once(tmp_path: Path, bus: EventBus) -> None:
    store = _store(tmp_path)
    store.note_episode(process="Code", project="Ultron", workflow="coding")
    store.db.execute(
        "UPDATE memory_episodes SET started_at = ? WHERE ended_at IS NULL",
        (1_000_000 - 90 * 60,),
    )
    spoken: list[SpeakRequest] = []
    bus.subscribe(SpeakRequest, spoken.append)
    watch = _watch(bus, store)
    assert watch.check_once() == [LONG_SESSION]
    assert watch.check_once() == []
    assert spoken[0].text == LONG_SESSION
    assert "possible" in LONG_SESSION.lower()
    assert "depress" not in LONG_SESSION.lower()


def test_task_switching_is_queued(tmp_path: Path, bus: EventBus) -> None:
    store = _store(tmp_path)
    for name in ("One", "Two", "Three", "Four"):
        store.note_episode(process="Code", project=name, workflow="coding")
    watch = _watch(bus, store, speak=False)
    assert watch.check_once() == [SWITCHING]


def test_focus_mode_holds_speech(tmp_path: Path, bus: EventBus) -> None:
    store = _store(tmp_path)
    store.pref_set("proactive_focus", "on")
    store.note_episode(process="Code", project="Ultron", workflow="coding")
    store.db.execute("UPDATE memory_episodes SET started_at = ?", (1_000_000 - 90 * 60,))
    spoken: list[SpeakRequest] = []
    bus.subscribe(SpeakRequest, spoken.append)
    watch = _watch(bus, store)
    assert watch.check_once() == [LONG_SESSION]
    assert spoken == []
    heard = ReadNotices(store).run(ReadNotices.Args())
    assert "break" in heard.message
    again = ReadNotices(store).run(ReadNotices.Args())
    assert again.message == "Nothing is waiting."


def test_disabled_watch_is_silent(tmp_path: Path, bus: EventBus) -> None:
    store = _store(tmp_path)
    store.note_episode(process="Code", project="Ultron", workflow="coding")
    watch = _watch(bus, store, enabled=False)
    assert watch.check_once() == []
    watch.start()
    watch.stop(1.0)


def test_notice_phrases() -> None:
    assert route("what did i miss", apps={}, sites={}).tool == "read_notices"  # type: ignore[union-attr]
    assert route("focus mode", apps={}, sites={}).tool == "set_focus"  # type: ignore[union-attr]
    assert route("what is the time", apps={}, sites={}).tool == "local_time"  # type: ignore[union-attr]
