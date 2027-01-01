"""`Microphone` against a fake `sounddevice` module: no real audio hardware is touched."""

from __future__ import annotations

import sys
import threading
import time
import types

import numpy as np
import pytest

from tests.conftest import Recorder
from ultron.config import Settings
from ultron.events import (
    Activity,
    AudioSegment,
    ErrorEvent,
    EventBus,
    ListeningChanged,
    StateChanged,
)
from ultron.voice.audio_io import Microphone

RATE = 16000
FRAME = int(RATE * 0.03)


class FakeStream:
    """Stands in for `sounddevice.InputStream`. Tests drive its callbacks by hand."""

    instances: list[FakeStream] = []

    def __init__(self, **kwargs) -> None:  # type: ignore[no-untyped-def]
        self.kwargs = kwargs
        self.callback = kwargs["callback"]
        self.finished_callback = kwargs.get("finished_callback")
        self.started = False
        self.closed = False
        FakeStream.instances.append(self)

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def close(self) -> None:
        self.closed = True

    # --- test helpers ---
    def feed(self, frame: np.ndarray) -> None:
        self.callback(frame.reshape(-1, 1), len(frame), None, None)

    def die(self) -> None:
        """What PortAudio does when the device disappears: go inactive, call finished."""
        self.started = False
        if self.finished_callback:
            self.finished_callback()


@pytest.fixture
def fake_sd(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    module = types.ModuleType("sounddevice")
    devices = [
        {
            "name": "Fake Array",
            "max_input_channels": 2,
            "default_samplerate": 48000.0,
            "hostapi": 0,
        },
        {"name": "Speakers", "max_input_channels": 0, "default_samplerate": 48000.0, "hostapi": 0},
    ]

    def query_devices(device=None, kind=None):  # type: ignore[no-untyped-def]
        # Real sounddevice: no args -> list; (None, "input") -> the default input device.
        if device is None and kind is None:
            return devices
        return devices[0 if device is None else device]

    module.query_devices = query_devices  # type: ignore[attr-defined]
    module.query_hostapis = lambda index: {"name": "Fake API"}  # type: ignore[attr-defined]
    module.check_input_settings = lambda **kwargs: None  # type: ignore[attr-defined]
    module.InputStream = FakeStream  # type: ignore[attr-defined]
    FakeStream.instances.clear()
    monkeypatch.setitem(sys.modules, "sounddevice", module)
    return module


def tone(ms: int, amplitude: float = 0.3) -> np.ndarray:
    t = np.arange(int(RATE * ms / 1000)) / RATE
    return (np.sin(2 * np.pi * 220 * t) * amplitude).astype(np.float32)


def frames(signal: np.ndarray):
    for start in range(0, len(signal) - FRAME + 1, FRAME):
        yield signal[start : start + FRAME]


def with_voice(settings: Settings, **voice) -> Settings:  # type: ignore[no-untyped-def]
    return settings.model_copy(update={"voice": settings.voice.model_copy(update=voice)})


def wait_until(predicate, timeout: float = 2.0) -> bool:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_listening_on_and_off(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_sd
) -> None:
    mic = Microphone(with_voice(settings, input_device="Fake", vad_threshold=0.05), bus)
    mic.start()
    assert mic.set_listening(True, reason="test") is True
    stream = FakeStream.instances[-1]
    assert stream.started and stream.kwargs["device"] == 0
    assert mic.set_listening(False, reason="test") is False
    assert stream.closed
    mic.stop(timeout=1.0)

    flags = [(e.on, e.reason) for e in recorder.of(ListeningChanged)]  # type: ignore[attr-defined]
    assert flags == [(True, "test"), (False, "test")]
    assert any(a.kind == "mic" and "Fake Array" in a.message for a in recorder.of(Activity))  # type: ignore[attr-defined]


def test_speech_becomes_an_audio_segment(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_sd
) -> None:
    mic = Microphone(
        with_voice(settings, vad_threshold=0.05, silence_ms=300, min_speech_ms=100), bus
    )
    mic.start()
    mic.set_listening(True)
    stream = FakeStream.instances[-1]
    for frame in frames(tone(600)):
        stream.feed(frame)
    for frame in frames(np.zeros(RATE // 2, np.float32)):
        stream.feed(frame)
    mic.stop(timeout=1.0)

    segments = recorder.of(AudioSegment)
    assert len(segments) == 1
    assert 0.8 <= segments[0].duration_s <= 1.2  # type: ignore[attr-defined]


def test_muted_while_speaking(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_sd
) -> None:
    mic = Microphone(
        with_voice(settings, vad_threshold=0.05, silence_ms=300, min_speech_ms=100), bus
    )
    mic.start()
    mic.set_listening(True)
    stream = FakeStream.instances[-1]
    bus.publish(StateChanged(state="speaking"))
    for frame in frames(np.concatenate([tone(600), np.zeros(RATE // 2, np.float32)])):
        stream.feed(frame)
    assert recorder.of(AudioSegment) == []  # our own voice is never transcribed
    bus.publish(StateChanged(state="listening"))
    for frame in frames(np.concatenate([tone(600), np.zeros(RATE // 2, np.float32)])):
        stream.feed(frame)
    assert len(recorder.of(AudioSegment)) == 1
    mic.stop(timeout=1.0)


def test_device_loss_turns_listening_off_with_an_error(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_sd
) -> None:
    mic = Microphone(with_voice(settings, vad_threshold=0.05), bus)
    mic.start()
    mic.set_listening(True)
    FakeStream.instances[-1].die()
    assert wait_until(lambda: not mic.listening)
    errors = recorder.of(ErrorEvent)
    assert errors and "unplugged" in errors[0].message  # type: ignore[attr-defined]
    assert any(a.status == "failed" and "lost" in a.message for a in recorder.of(Activity))  # type: ignore[attr-defined]
    assert [e.on for e in recorder.of(ListeningChanged)] == [True, False]
    # and it can be turned back on afterwards
    assert mic.set_listening(True) is True
    mic.stop(timeout=1.0)


def test_intentional_close_is_not_reported_as_loss(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_sd
) -> None:
    mic = Microphone(with_voice(settings, vad_threshold=0.05), bus)
    mic.start()
    mic.set_listening(True)
    stream = FakeStream.instances[-1]
    mic.set_listening(False)
    stream.die()  # PortAudio fires finished_callback after a normal stop() too
    time.sleep(0.1)
    assert recorder.of(ErrorEvent) == []
    mic.stop(timeout=1.0)


def test_listen_timeout_turns_the_mic_off(
    settings: Settings, bus: EventBus, recorder: Recorder, fake_sd
) -> None:
    mic = Microphone(with_voice(settings, vad_threshold=0.05, listen_timeout_s=0.2), bus)
    mic.start()
    mic.set_listening(True)
    stream = FakeStream.instances[-1]
    time.sleep(0.3)
    stream.feed(np.zeros(FRAME, np.float32))  # a quiet frame after the deadline
    assert wait_until(lambda: not mic.listening)
    assert [(e.on, e.reason) for e in recorder.of(ListeningChanged)] == [
        (True, ""),
        (False, "timeout"),
    ]  # type: ignore[attr-defined]
    mic.stop(timeout=1.0)


def test_auto_listen_starts_the_stream(settings: Settings, bus: EventBus, fake_sd) -> None:
    from ultron.events import ListenRequested

    mic = Microphone(with_voice(settings, auto_listen=True, vad_threshold=0.05), bus)
    mic.start()
    assert mic.listening is False
    bus.publish(ListenRequested(on=True, reason="auto_listen"))
    assert mic.listening and FakeStream.instances[-1].started
    mic.stop(timeout=1.0)
    assert not mic.listening and FakeStream.instances[-1].closed


def test_stop_while_a_callback_is_running_does_not_deadlock(
    settings: Settings, bus: EventBus, fake_sd
) -> None:
    mic = Microphone(with_voice(settings, vad_threshold=0.05), bus)
    mic.start()
    mic.set_listening(True)
    stream = FakeStream.instances[-1]
    done = threading.Event()

    def pump() -> None:
        for _ in range(50):
            stream.feed(np.zeros(FRAME, np.float32))
        done.set()

    threading.Thread(target=pump, daemon=True).start()
    mic.stop(timeout=1.0)
    assert done.wait(2.0)
