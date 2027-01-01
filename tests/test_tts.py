import pytest

from tests.conftest import Recorder
from ultron.config import Settings
from ultron.errors import ProviderError
from ultron.events import Activity, EventBus, SpeechLevel
from ultron.voice import tts as tts_module
from ultron.voice.tts import Speaker, build_tts, synth_timeout_for


class FakeProvider:
    def __init__(self, name: str, fail: bool = False) -> None:
        self.name = name
        self.fail = fail
        self.calls: list[str] = []

    def synthesize(self, text: str, timeout: float) -> bytes:
        self.calls.append(text)
        if self.fail:
            raise ProviderError(f"{self.name} down")
        return f"audio:{text}".encode()


@pytest.fixture
def fake_player(monkeypatch: pytest.MonkeyPatch):
    played: list[bytes] = []

    def play(self, data: bytes, on_level=None) -> bool:
        played.append(data)
        if on_level:
            for level in (0.2, 0.9, 0.4):
                on_level(level)
        return True

    monkeypatch.setattr(tts_module.AudioPlayer, "play", play)
    monkeypatch.setattr(tts_module, "is_online", lambda timeout=0.8: True)
    return played


def test_speak_uses_first_provider_and_publishes_levels(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_player
) -> None:
    edge, sapi = FakeProvider("edge"), FakeProvider("sapi")
    speaker = Speaker(settings, bus, [edge, sapi])
    assert speaker.speak("hello   there") is True
    assert edge.calls == ["hello there"] and sapi.calls == []
    assert fake_player == [b"audio:hello there"]
    levels = [e.level for e in recorder.of(SpeechLevel)]  # type: ignore[attr-defined]
    assert levels == [0.2, 0.9, 0.4, 0.0]


def test_falls_back_when_first_provider_fails(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_player
) -> None:
    edge, sapi = FakeProvider("edge", fail=True), FakeProvider("sapi")
    speaker = Speaker(settings, bus, [edge, sapi])
    assert speaker.speak("hi") is True
    assert sapi.calls == ["hi"]
    assert any(a.status == "failed" and "edge down" in a.message for a in recorder.of(Activity))  # type: ignore[attr-defined]


def test_offline_skips_edge(settings: Settings, bus: EventBus, fake_player, monkeypatch) -> None:
    monkeypatch.setattr(tts_module, "is_online", lambda timeout=0.8: False)
    edge, sapi = FakeProvider("edge"), FakeProvider("sapi")
    Speaker(settings, bus, [edge, sapi]).speak("hi")
    assert edge.calls == [] and sapi.calls == ["hi"]


def test_all_providers_failing_returns_false(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_player
) -> None:
    speaker = Speaker(
        settings, bus, [FakeProvider("edge", fail=True), FakeProvider("sapi", fail=True)]
    )
    assert speaker.speak("hi") is False
    assert fake_player == []
    assert any("no voice could speak" in a.message for a in recorder.of(Activity))  # type: ignore[attr-defined]


def test_disabled_speaker(settings: Settings, bus: EventBus, recorder: Recorder) -> None:
    speaker = Speaker(settings, bus, [])
    assert not speaker.enabled
    assert speaker.speak("hi") is False
    speaker.start()
    assert recorder.of(Activity)[0].status == "skipped"  # type: ignore[attr-defined]


def test_build_tts_respects_provider_setting(settings: Settings) -> None:
    assert [p.name for p in build_tts(settings)] == ["edge", "sapi"]
    only_sapi = settings.model_copy(
        update={"tts": settings.tts.model_copy(update={"provider": "sapi"})}
    )
    assert [p.name for p in build_tts(only_sapi)] == ["sapi"]
    none = settings.model_copy(update={"tts": settings.tts.model_copy(update={"provider": "none"})})
    assert build_tts(none) == []


def test_synth_timeout_grows_with_long_text() -> None:
    assert synth_timeout_for("hi", base=12) == 12
    long = "word " * 80
    assert 12 < synth_timeout_for(long, base=12) <= 30


def test_skips_edge_after_a_timeout(settings: Settings, bus: EventBus, fake_player) -> None:
    edge, sapi = FakeProvider("edge", fail=True), FakeProvider("sapi")
    speaker = Speaker(settings, bus, [edge, sapi])
    assert speaker.speak("first") is True
    assert edge.calls == ["first"]
    assert speaker.speak("second") is True
    assert edge.calls == ["first"]
    assert sapi.calls == ["first", "second"]


def test_long_reply_uses_sapi_first(settings: Settings, bus: EventBus, fake_player) -> None:
    edge, sapi = FakeProvider("edge"), FakeProvider("sapi")
    speaker = Speaker(settings, bus, [edge, sapi])
    text = "x" * 400
    assert speaker.speak(text) is True
    assert edge.calls == []
    assert sapi.calls == [text]
