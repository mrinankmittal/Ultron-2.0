"""Microphone capture with voice-activity segmentation, and audio playback.

`Segmenter` is pure (numpy in, utterances out) so it is unit-tested without hardware.
`Microphone` wraps a sounddevice input stream around it. `AudioPlayer` decodes MP3/WAV
with miniaudio and plays through sounddevice, reporting a loudness envelope and
supporting cancellation.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ultron.config import Settings
from ultron.errors import ProviderError
from ultron.events import (
    Activity,
    AudioSegment,
    ErrorEvent,
    EventBus,
    ListeningChanged,
    ListenRequested,
    MicLevel,
    StateChanged,
)

log = logging.getLogger(__name__)

_FRAME_MS = 30


def resample(samples: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Linear-interpolation resampler; adequate for speech going into Whisper."""
    if src_rate == dst_rate or len(samples) == 0:
        return samples.astype(np.float32, copy=False)
    positions = np.arange(0, len(samples), src_rate / dst_rate)
    return np.interp(positions, np.arange(len(samples)), samples).astype(np.float32)


def rms(samples: np.ndarray) -> float:
    if len(samples) == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def list_input_devices() -> list[dict]:
    """[{index, name, rate, hostapi}] for every device with an input channel."""
    import sounddevice as sd

    devices = []
    for index, device in enumerate(sd.query_devices()):
        if device.get("max_input_channels", 0) > 0:
            devices.append(
                {
                    "index": index,
                    "name": device["name"],
                    "rate": int(device["default_samplerate"]),
                    "hostapi": sd.query_hostapis(device["hostapi"])["name"],
                }
            )
    return devices


def resolve_input_device(selector: str) -> int | None:
    """Turn a config value (index or name fragment) into a sounddevice index."""
    if not selector:
        return None
    if selector.isdigit():
        return int(selector)
    wanted = selector.lower()
    for device in list_input_devices():
        if wanted in device["name"].lower():
            return device["index"]
    raise ProviderError(f"no input device matches {selector!r}")


@dataclass
class Segmenter:
    """Energy-based voice activity detection producing utterances.

    Feed frames with `push()`; it returns a finished utterance (float32 array) when the
    speaker has gone quiet for `silence_ms`, or when `max_utterance_s` is hit.
    """

    sample_rate: int = 16000
    threshold: float = 0.0  # 0 = calibrate from the first `calibration_frames`
    silence_ms: int = 700
    min_speech_ms: int = 300
    max_utterance_s: float = 15.0
    calibration_frames: int = 20
    noise_multiplier: float = 3.0
    floor: float = 0.006

    _noise: list[float] = field(default_factory=list)
    _buffer: list[np.ndarray] = field(default_factory=list)
    _speech_ms: int = 0
    _silence_ms_seen: int = 0
    _in_speech: bool = False
    _level: float = 0.0

    @property
    def active_threshold(self) -> float:
        if self.threshold > 0:
            return self.threshold
        if len(self._noise) < self.calibration_frames:
            return 1.0  # still calibrating: nothing counts as speech yet
        return max(self.floor, float(np.median(self._noise)) * self.noise_multiplier)

    @property
    def level(self) -> float:
        return self._level

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    @property
    def calibrating(self) -> bool:
        return self.threshold == 0 and len(self._noise) < self.calibration_frames

    def push(self, frame: np.ndarray) -> np.ndarray | None:
        energy = rms(frame)
        self._level = min(1.0, energy * 8)
        frame_ms = int(len(frame) * 1000 / self.sample_rate)

        if self.threshold == 0 and not self._in_speech and len(self._noise) < 200:
            self._noise.append(energy)
        if self.calibrating:
            return None

        loud = energy >= self.active_threshold
        # Frames from an audio callback are views into a buffer the driver reuses, so
        # anything we keep past this call must be copied.
        if not self._in_speech:
            if loud:
                self._in_speech = True
                self._buffer = [np.array(frame, dtype=np.float32, copy=True)]
                self._speech_ms = frame_ms
                self._silence_ms_seen = 0
            return None

        self._buffer.append(np.array(frame, dtype=np.float32, copy=True))
        if loud:
            self._speech_ms += frame_ms
            self._silence_ms_seen = 0
        else:
            self._silence_ms_seen += frame_ms

        total_ms = sum(len(f) for f in self._buffer) * 1000 / self.sample_rate
        if self._silence_ms_seen >= self.silence_ms or total_ms >= self.max_utterance_s * 1000:
            return self._finish()
        return None

    def _finish(self) -> np.ndarray | None:
        utterance = np.concatenate(self._buffer) if self._buffer else np.zeros(0, np.float32)
        speech_ms = self._speech_ms
        self._buffer = []
        self._in_speech = False
        self._speech_ms = 0
        self._silence_ms_seen = 0
        if speech_ms < self.min_speech_ms:
            return None
        return utterance.astype(np.float32, copy=False)

    def reset(self) -> None:
        self._buffer = []
        self._in_speech = False
        self._speech_ms = 0
        self._silence_ms_seen = 0


class Microphone:
    """Captures audio while listening is on, emits `AudioSegment` per utterance.

    Capture is muted while the assistant is speaking so it does not hear itself.
    """

    name = "microphone"

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self._settings = settings
        self._bus = bus
        self._stream = None
        self._lock = threading.Lock()
        self._listening = False
        self._muted = False
        self._device_rate = settings.voice.sample_rate
        self._last_speech_at = time.monotonic()
        self._unsubscribes: list[Callable[[], None]] = []
        self._level_tick = 0
        self._generation = 0  # bumped on every open/close so stale stream callbacks are ignored
        self.segmenter = Segmenter(
            sample_rate=settings.voice.sample_rate,
            threshold=settings.voice.vad_threshold,
            silence_ms=settings.voice.silence_ms,
            min_speech_ms=settings.voice.min_speech_ms,
            max_utterance_s=settings.voice.max_utterance_s,
        )

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        self._unsubscribes = [
            self._bus.subscribe(StateChanged, self._on_state),
            self._bus.subscribe(ListenRequested, self._on_listen_requested),
        ]

    def stop(self, timeout: float) -> None:
        for unsubscribe in self._unsubscribes:
            unsubscribe()
        self._unsubscribes.clear()
        self.set_listening(False, reason="shutdown")

    # ----- Control -------------------------------------------------------------------

    @property
    def listening(self) -> bool:
        return self._listening

    def set_listening(self, on: bool, reason: str = "") -> bool:
        with self._lock:
            if on == self._listening:
                return self._listening
            if on:
                try:
                    self._open_stream()
                except Exception as exc:  # noqa: BLE001 - report, keep the assistant alive
                    # Expected failures (no such device, device busy) get one line;
                    # anything else keeps its traceback.
                    log.error(
                        "microphone could not start: %s",
                        exc,
                        exc_info=not isinstance(exc, ProviderError),
                    )
                    self._bus.publish(ErrorEvent(message=f"microphone: {exc}", source="mic"))
                    self._bus.publish(
                        Activity(kind="mic", message=f"could not start: {exc}", status="failed")
                    )
                    return False
                self._listening = True
                self._last_speech_at = time.monotonic()
            else:
                self._close_stream()
                self._listening = False
        self._bus.publish(ListeningChanged(on=self._listening, reason=reason))
        return self._listening

    def toggle(self) -> bool:
        return self.set_listening(not self._listening, reason="toggle")

    def _on_listen_requested(self, event: ListenRequested) -> None:
        self.set_listening(event.on, reason=event.reason or "requested")

    # ----- Internals -----------------------------------------------------------------

    def _open_stream(self) -> None:
        import sounddevice as sd

        device = resolve_input_device(self._settings.voice.input_device)
        wanted = self._settings.voice.sample_rate
        info = sd.query_devices(device, "input")
        self._device_rate = wanted
        try:
            sd.check_input_settings(device=device, samplerate=wanted, channels=1)
        except Exception:  # noqa: BLE001 - fall back to the device's own rate and resample
            self._device_rate = int(info["default_samplerate"])
        self.segmenter.reset()
        self._generation += 1
        generation = self._generation
        stream = sd.InputStream(
            device=device,
            samplerate=self._device_rate,
            channels=1,
            dtype="float32",
            blocksize=int(self._device_rate * _FRAME_MS / 1000),
            callback=self._callback,
            finished_callback=lambda: self._on_stream_finished(generation),
        )
        stream.start()
        self._stream = stream
        log.info("microphone open: %s @ %d Hz", info["name"], self._device_rate)
        self._bus.publish(Activity(kind="mic", message=f"listening on {info['name']}"))

    def _on_stream_finished(self, generation: int) -> None:
        """PortAudio tells us the stream went inactive. If we did not close it ourselves,
        the device was unplugged or taken over: report it and turn listening off."""
        if generation != self._generation:
            return  # we closed it on purpose
        log.error("microphone stream ended unexpectedly (device unplugged or in use)")
        self._bus.publish(
            ErrorEvent(message="microphone stopped: device unplugged or in use", source="mic")
        )
        self._bus.publish(Activity(kind="mic", message="microphone lost", status="failed"))
        # Do not call stop()/close() from inside PortAudio's own callback thread.
        threading.Thread(
            target=self.set_listening, args=(False, "device lost"), daemon=True
        ).start()

    def _close_stream(self) -> None:
        self._generation += 1  # anything the old stream reports from now on is expected
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                log.exception("microphone close failed")
        self.segmenter.reset()
        self._bus.publish(MicLevel(level=0.0))

    def _callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        """PortAudio thread. Keep it short: segment, publish, return."""
        if status:
            log.debug("audio status: %s", status)
        if self._muted:
            return
        mono = indata[:, 0] if indata.ndim > 1 else indata
        frame = resample(mono, self._device_rate, self._settings.voice.sample_rate)
        utterance = self.segmenter.push(frame)

        self._level_tick += 1
        if self._level_tick % 3 == 0:  # ~11 updates per second is plenty for the orb
            self._bus.publish(MicLevel(level=self.segmenter.level))

        if self.segmenter.in_speech:
            self._last_speech_at = time.monotonic()
        if utterance is not None:
            rate = self._settings.voice.sample_rate
            log.debug(
                "utterance %.2fs rms=%.4f peak=%.3f threshold=%.4f",
                len(utterance) / rate,
                rms(utterance),
                float(np.abs(utterance).max()),
                self.segmenter.active_threshold,
            )
            self._bus.publish(
                AudioSegment(samples=utterance, sample_rate=rate, duration_s=len(utterance) / rate)
            )
            self._last_speech_at = time.monotonic()
        elif self._settings.voice.listen_timeout_s and not self.segmenter.in_speech:
            idle = time.monotonic() - self._last_speech_at
            if idle > self._settings.voice.listen_timeout_s:
                threading.Thread(
                    target=self.set_listening, args=(False, "timeout"), daemon=True
                ).start()

    def _on_state(self, event: StateChanged) -> None:
        # Half-duplex: do not transcribe our own voice.
        self._muted = event.state in ("speaking", "thinking", "stopping")
        if self._muted:
            self.segmenter.reset()


class AudioPlayer:
    """Decodes MP3/WAV bytes and plays them, reporting loudness; cancellable."""

    def __init__(self, output_device: str = "") -> None:
        self._output_device = output_device
        self._cancel = threading.Event()
        self._playing = threading.Event()

    @property
    def playing(self) -> bool:
        return self._playing.is_set()

    def cancel(self) -> None:
        self._cancel.set()

    PLAYBACK_RATE = 48000  # miniaudio resamples every input to this; matches Windows WASAPI default

    @classmethod
    def decode(cls, data: bytes) -> tuple[np.ndarray, int]:
        """MP3/WAV/FLAC/OGG bytes -> mono float32 at `PLAYBACK_RATE`."""
        import miniaudio

        decoded = miniaudio.decode(
            data,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=cls.PLAYBACK_RATE,
        )
        samples = np.frombuffer(bytes(decoded.samples), dtype=np.int16).astype(np.float32) / 32768
        return samples, decoded.sample_rate

    @staticmethod
    def envelope(samples: np.ndarray, sample_rate: int, frame_ms: int = 50) -> list[float]:
        """Normalised loudness per `frame_ms` frame, 0..1."""
        step = max(1, int(sample_rate * frame_ms / 1000))
        frames = [rms(samples[i : i + step]) for i in range(0, len(samples), step)]
        peak = max(frames) if frames else 0.0
        if peak <= 0:
            return [0.0 for _ in frames]
        return [min(1.0, value / peak) for value in frames]

    def play(self, data: bytes, on_level: Callable[[float], None] | None = None) -> bool:
        """Blocking playback. Returns False if cancelled before the end."""
        import sounddevice as sd

        samples, rate = self.decode(data)
        levels = self.envelope(samples, rate)
        frame_s = 0.05
        self._cancel.clear()
        self._playing.set()
        device = None
        if self._output_device:
            device = (
                int(self._output_device) if self._output_device.isdigit() else self._output_device
            )
        completed = False
        try:
            sd.play(samples, rate, device=device, blocking=False)
            started = time.monotonic()
            index = 0
            while sd.get_stream().active:
                if self._cancel.is_set():
                    sd.stop()
                    break
                elapsed = time.monotonic() - started
                index = min(len(levels) - 1, int(elapsed / frame_s)) if levels else 0
                if on_level and levels:
                    on_level(levels[index])
                time.sleep(0.03)
            else:
                completed = True
        finally:
            self._playing.clear()
            if on_level:
                on_level(0.0)
        return completed and not self._cancel.is_set()
