import threading
import time

import numpy as np

from tests.conftest import Recorder
from ultron.errors import ProviderError
from ultron.events import Activity, AudioSegment, ErrorEvent, EventBus, TextInput, Transcript
from ultron.voice.stt import SpeechRecognitionSTT, Transcriber, TranscriptResult


class FakeSTT:
    name = "fake"

    def __init__(
        self, text: str = "open chrome", fail_load: bool = False, confidence: float = 0.9
    ) -> None:
        self.text = text
        self.fail_load = fail_load
        self.confidence = confidence
        self.loaded = False
        self.calls: list[int] = []

    def load(self) -> None:
        if self.fail_load:
            raise ProviderError("no model")
        self.loaded = True

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> TranscriptResult:
        self.calls.append(len(samples))
        return TranscriptResult(
            text=self.text, language="en", confidence=self.confidence, seconds=0.01
        )

    def describe(self) -> str:
        return "fake stt"


def test_speech_recognition_provider_builds_without_pyav(settings) -> None:
    settings.stt.provider = "speech_recognition"
    provider = SpeechRecognitionSTT(settings)
    provider.load()
    assert provider.describe().startswith("Google speech recognition")


def segment(seconds: float = 1.0) -> AudioSegment:
    return AudioSegment(
        samples=np.zeros(int(16000 * seconds), np.float32), sample_rate=16000, duration_s=seconds
    )


def test_segment_becomes_transcript_and_text_input(bus: EventBus, recorder: Recorder) -> None:
    provider = FakeSTT()
    transcriber = Transcriber(bus, provider)
    got = threading.Event()
    bus.subscribe(TextInput, lambda e: got.set())

    transcriber.start()
    try:
        assert transcriber.ready.wait(2.0)
        bus.publish(segment())
        assert got.wait(2.0)
    finally:
        transcriber.stop(timeout=2.0)

    assert provider.loaded and provider.calls == [16000]
    transcript = recorder.of(Transcript)[0]
    assert transcript.text == "open chrome" and transcript.language == "en"  # type: ignore[attr-defined]
    text_input = recorder.of(TextInput)[0]
    assert text_input.source == "voice"  # type: ignore[attr-defined]
    assert any(a.kind == "stt" and a.message.startswith("ready") for a in recorder.of(Activity))  # type: ignore[attr-defined]


def test_transcriber_keeps_only_the_latest_utterance(bus: EventBus, recorder: Recorder) -> None:
    started = threading.Event()
    release = threading.Event()

    class SlowSTT(FakeSTT):
        def transcribe(self, samples: np.ndarray, sample_rate: int) -> TranscriptResult:
            started.set()
            release.wait(1.0)
            return super().transcribe(samples, sample_rate)

    provider = SlowSTT(text="latest")
    transcriber = Transcriber(bus, provider)
    got = threading.Event()
    bus.subscribe(TextInput, lambda e: got.set())
    transcriber.start()
    try:
        assert transcriber.ready.wait(2.0)
        bus.publish(segment(0.2))
        assert started.wait(2.0)
        bus.publish(segment(0.3))
        bus.publish(segment(0.4))
        release.set()
        assert got.wait(2.0)
    finally:
        transcriber.stop(timeout=2.0)
    assert provider.calls == [3200, 6400]


def test_empty_transcript_is_dropped(bus: EventBus, recorder: Recorder) -> None:
    provider = FakeSTT(text="   ")
    transcriber = Transcriber(bus, provider)
    transcriber.start()
    try:
        assert transcriber.ready.wait(2.0)
        bus.publish(segment())
        deadline = time.monotonic() + 2.0
        while not provider.calls and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        transcriber.stop(timeout=2.0)  # drains the inbox before the worker exits
    assert provider.calls == [16000]
    assert recorder.of(TextInput) == []


def test_low_confidence_transcript_is_ignored(bus: EventBus, recorder: Recorder) -> None:
    provider = FakeSTT(text="you", confidence=0.3)
    transcriber = Transcriber(bus, provider, min_confidence=0.4)
    skipped = threading.Event()
    bus.subscribe(Activity, lambda e: skipped.set() if e.status == "skipped" else None)
    transcriber.start()
    try:
        assert transcriber.ready.wait(2.0)
        bus.publish(segment())
        assert skipped.wait(2.0)
    finally:
        transcriber.stop(timeout=2.0)
    assert recorder.of(TextInput) == []
    assert any("unsure" in a.message for a in recorder.of(Activity))  # type: ignore[attr-defined]


def test_load_failure_is_reported_and_stop_still_works(bus: EventBus, recorder: Recorder) -> None:
    transcriber = Transcriber(bus, FakeSTT(fail_load=True))
    transcriber.start()
    try:
        deadline = threading.Event()
        bus.subscribe(ErrorEvent, lambda e: deadline.set())
        assert deadline.wait(2.0) or transcriber.failed
    finally:
        transcriber.stop(timeout=2.0)
    assert "no model" in transcriber.failed
    assert any(a.status == "failed" for a in recorder.of(Activity))  # type: ignore[attr-defined]


def test_save_segments_writes_a_wav(bus: EventBus, tmp_path) -> None:
    import wave

    provider = FakeSTT()
    transcriber = Transcriber(bus, provider, debug_dir=tmp_path / "debug_audio")
    got = threading.Event()
    bus.subscribe(TextInput, lambda e: got.set())
    transcriber.start()
    try:
        assert transcriber.ready.wait(2.0)
        bus.publish(segment(0.5))
        assert got.wait(2.0)
    finally:
        transcriber.stop(timeout=2.0)
    files = list((tmp_path / "debug_audio").glob("*.wav"))
    assert len(files) == 1
    with wave.open(str(files[0])) as w:
        assert w.getframerate() == 16000 and w.getnframes() == 8000


def test_disabled_provider_is_a_noop(bus: EventBus, recorder: Recorder) -> None:
    transcriber = Transcriber(bus, None)
    transcriber.start()
    transcriber.stop(timeout=1.0)
    assert recorder.of(Activity)[0].status == "skipped"  # type: ignore[attr-defined]
