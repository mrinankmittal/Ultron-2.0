"""New commands use the existing microphone. Quiet hours hold routine notices."""

from datetime import datetime
from pathlib import Path

import pytest

from ultron.config import Settings, load_settings
from ultron.core.assistant import Assistant
from ultron.errors import ConfigError
from ultron.events import (
    ConfirmationAnswer,
    ConfirmationRequested,
    EventBus,
    Reply,
    SpeakRequest,
    TextInput,
)
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.proactive.watch import LONG_SESSION, ProactiveWatch
from ultron.router import route
from ultron.tools.base import ToolResult
from ultron.tools.delegate import ToolBridge, delegation_tools
from ultron.tools.notices import notice_tools
from ultron.tools.registry import Registry
from ultron.voice.quiet import in_quiet_hours, speech_allowed
from ultron.voice.wake import WakeGate

NIGHT = datetime(2026, 11, 2, 23, 15)
NOON = datetime(2026, 11, 2, 12, 0)


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


class _Fake:
    name = "code_assist"

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def parse(self, raw: object) -> object:
        return raw

    def run(self, args: dict[str, str]) -> ToolResult:
        self.calls.append(dict(args))
        return ToolResult.done("pytest ok")


def test_a_window_can_cross_midnight() -> None:
    assert in_quiet_hours("22:00", "07:00", NIGHT)
    assert in_quiet_hours("10 pm", "7 am", datetime(2026, 11, 2, 6, 59))
    assert not in_quiet_hours("22:00", "07:00", NOON)
    assert in_quiet_hours("13:00", "14:00", datetime(2026, 11, 2, 13, 30))
    assert not in_quiet_hours("", "", NIGHT)


def test_whisper_misses_still_reach_the_new_commands() -> None:
    assert route("deligate the failing tests", apps={}, sites={}).tool == "offer_task"  # type: ignore[union-attr]
    assert route("go ahed", apps={}, sites={}).tool == "approve_task"  # type: ignore[union-attr]
    assert route("what did i missed", apps={}, sites={}).tool == "read_notices"  # type: ignore[union-attr]
    assert route("hey ultron what did i miss", apps={}, sites={}).tool == "read_notices"  # type: ignore[union-attr]
    heard = route("quiet hours from 10 pm to 7 am", apps={}, sites={})
    assert heard is not None and heard.tool == "set_quiet_hours"
    assert heard.args["text"] == "10 pm to 7 am"
    assert route("run the tests", apps={}, sites={}).tool == "code_assist"  # type: ignore[union-attr]
    assert route("what is the time", apps={}, sites={}).tool == "local_time"  # type: ignore[union-attr]


def test_wake_gate_tolerates_common_speech_misses() -> None:
    gate = WakeGate(enabled=True, name="Ultron")
    verdict = gate.consider("hey ulttron open chrome")
    assert verdict.heard is True
    assert verdict.text == "open chrome"


def test_quiet_hours_queue_the_notice_and_a_spoken_ask_reads_it(
    tmp_path: Path, bus: EventBus, settings: Settings
) -> None:
    settings.voice.quiet_start = "22:00"
    settings.voice.quiet_end = "07:00"
    store = _store(tmp_path)
    store.note_episode(process="Code", project="Ultron", workflow="coding")
    store.db.execute(
        "UPDATE memory_episodes SET started_at = ? WHERE ended_at IS NULL",
        (1_000_000 - 90 * 60,),
    )
    spoken: list[SpeakRequest] = []
    bus.subscribe(SpeakRequest, spoken.append)
    watch = ProactiveWatch(
        bus,
        store,
        enabled=True,
        speak=True,
        long_session_min=90,
        clock=lambda: 1_000_000.0,
        allow_speech=lambda: speech_allowed(store, settings, now=NIGHT),
    )
    assert watch.check_once() == [LONG_SESSION]
    assert spoken == []

    settings.voice.wake_word = True
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))
    registry = Registry(notice_tools(store))
    assistant = Assistant(settings, bus, registry=registry, store=store)
    assistant.start()
    try:
        assistant.handle(TextInput(text="what did i miss", source="voice"))
        assert replies == []
        assistant.handle(TextInput(text="ultron what did i miss", source="voice"))
    finally:
        assistant.stop(timeout=2)
    assert replies == [LONG_SESSION]
    assert spoken == []


def test_an_off_preference_overrides_the_config_window(tmp_path: Path, settings: Settings) -> None:
    settings.voice.quiet_start = "22:00"
    settings.voice.quiet_end = "07:00"
    store = _store(tmp_path)
    assert speech_allowed(store, settings, now=NIGHT) is False
    assert speech_allowed(store, settings, now=NOON) is True
    store.pref_set("quiet_hours", "off")
    assert speech_allowed(store, settings, now=NIGHT) is True


def test_spoken_delegation_waits_for_the_name_and_one_confirm(
    tmp_path: Path, bus: EventBus, settings: Settings
) -> None:
    settings.voice.wake_word = True
    store = _store(tmp_path)
    fake = _Fake()
    bridge = ToolBridge()
    registry = Registry([fake, *delegation_tools(store, bridge)])  # type: ignore[list-item]
    bridge.bind(registry)
    accepted = {"ok": False}
    asked: list[str] = []
    replies: list[str] = []
    bus.subscribe(Reply, lambda event: replies.append(event.text))

    def on_request(event: ConfirmationRequested) -> None:
        asked.append(event.summary)
        bus.publish(ConfirmationAnswer(request_id=event.request_id, accepted=accepted["ok"]))

    bus.subscribe(ConfirmationRequested, on_request)
    assistant = Assistant(settings, bus, registry=registry, store=store)
    assistant.start()
    try:
        assistant.handle(TextInput(text="delegate the failing tests", source="ui"))
        assert store.pending_delegation() is not None
        assert fake.calls == []
        store.finish_delegation(store.pending_delegation()[0], "declined", "reset")  # type: ignore[index]

        assistant.handle(TextInput(text="delegate the failing tests", source="voice"))
        assert store.pending_delegation() is None

        assistant.handle(TextInput(text="hey ultron deligate the failing tests", source="voice"))
        assert store.pending_delegation() is not None
        assert asked == []

        assistant.handle(TextInput(text="go ahed", source="voice"))
        assert asked and "pytest" in asked[-1].lower()
        assert fake.calls == []
        assert store.pending_delegation() is not None

        accepted["ok"] = True
        assistant.handle(TextInput(text="go ahead", source="voice"))
    finally:
        assistant.stop(timeout=2)
    assert fake.calls == [{"action": "test", "path": "", "query": "the failing tests"}]
    assert store.pending_delegation() is None
    assert replies[-1] == "pytest ok"


def _isolate(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    monkeypatch.chdir(folder)
    for name in list(__import__("os").environ):
        if name.startswith("ULTRON_"):
            monkeypatch.delenv(name, raising=False)


def test_one_quiet_bound_without_the_other_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate(monkeypatch, tmp_path)
    path = tmp_path / "config.toml"
    path.write_text('[voice]\nquiet_start = "22:00"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="quiet_end"):
        load_settings(path)


def test_a_clock_phrase_in_config_is_normalized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate(monkeypatch, tmp_path)
    path = tmp_path / "config.toml"
    path.write_text('[voice]\nquiet_start = "10 pm"\nquiet_end = "7 am"\n', encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.voice.quiet_start == "22:00"
    assert loaded.voice.quiet_end == "07:00"
