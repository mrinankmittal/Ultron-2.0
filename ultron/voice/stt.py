"""Speech-to-text: a provider interface, the faster-whisper implementation, and the
`Transcriber` service that turns `AudioSegment` events into `Transcript` + `TextInput`."""

from __future__ import annotations

import logging
import math
import os
import queue
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from ultron.config import Settings
from ultron.errors import ProviderError, ServiceError
from ultron.events import Activity, AudioSegment, ErrorEvent, EventBus, TextInput, Transcript

log = logging.getLogger(__name__)

_STOP = object()


@dataclass(slots=True)
class TranscriptResult:
    text: str
    language: str = ""
    confidence: float | None = None
    seconds: float = 0.0


class STTProvider(Protocol):
    name: str

    def load(self) -> None: ...

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> TranscriptResult: ...

    def describe(self) -> str: ...


class FasterWhisperSTT:
    """Local Whisper via CTranslate2. GPU when requested/available, CPU otherwise."""

    name = "faster_whisper"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model: Any = None
        self.device = "cpu"
        self.compute_type = "int8"
        self._download_root = settings.paths.models_dir

    def _plan(self) -> list[tuple[str, str]]:
        stt = self._settings.stt
        plan: list[tuple[str, str]] = []
        want_gpu = stt.device in ("auto", "cuda")
        if want_gpu:
            plan.append(("cuda", stt.compute_type if stt.compute_type != "auto" else "float16"))
        if stt.device in ("auto", "cpu"):
            plan.append(("cpu", stt.compute_type if stt.compute_type != "auto" else "int8"))
        return plan

    def load(self) -> None:
        from faster_whisper import WhisperModel

        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        self._download_root.mkdir(parents=True, exist_ok=True)
        errors: list[str] = []
        for device, compute_type in self._plan():
            try:
                began = time.perf_counter()
                self._model = WhisperModel(
                    self._settings.stt.model,
                    device=device,
                    compute_type=compute_type,
                    download_root=str(self._download_root),
                )
                self.device, self.compute_type = device, compute_type
                log.info(
                    "whisper %s loaded on %s/%s in %.1fs",
                    self._settings.stt.model,
                    device,
                    compute_type,
                    time.perf_counter() - began,
                )
                return
            except Exception as exc:  # noqa: BLE001 - try the next device
                errors.append(f"{device}/{compute_type}: {type(exc).__name__}: {exc}")
                log.warning("whisper could not load on %s/%s: %s", device, compute_type, exc)
        raise ProviderError("speech recognition model could not load: " + "; ".join(errors))

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> TranscriptResult:
        if self._model is None:
            raise ProviderError("speech model is not loaded")
        if sample_rate != 16000:
            from ultron.voice.audio_io import resample

            samples = resample(samples, sample_rate, 16000)
        began = time.perf_counter()
        stt = self._settings.stt
        language = stt.language or self._pick_language(samples)
        segments, info = self._model.transcribe(
            samples,
            beam_size=stt.beam_size,
            language=language,
            # Silero VAD (bundled, CPU, milliseconds) trims non-speech inside the
            # utterance so Whisper is not asked to "hear" words in keyboard noise.
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            condition_on_previous_text=False,
            # Bias decoding towards the assistant's name so "Ultron" is not "all tron".
            hotwords=self._settings.assistant.name,
            initial_prompt=(
                f"{self._settings.assistant.name} search youtube google amazon "
                "flipkart chrome wikipedia weather news"
            ),
        )
        kept: list[str] = []
        scores: list[float] = []
        for segment in segments:
            text = segment.text.strip()
            no_speech = getattr(segment, "no_speech_prob", 0.0) or 0.0
            logprob = getattr(segment, "avg_logprob", 0.0) or 0.0
            if not text or no_speech > stt.max_no_speech_prob:
                log.debug("dropped %r (no_speech=%.2f, logprob=%.2f)", text, no_speech, logprob)
                continue
            kept.append(text)
            scores.append(math.exp(min(0.0, logprob)))
        confidence = sum(scores) / len(scores) if scores else 0.0
        return TranscriptResult(
            text=" ".join(kept),
            language=getattr(info, "language", "") or "",
            confidence=confidence,
            seconds=time.perf_counter() - began,
        )

    def transcribe_long(
        self, samples: np.ndarray, sample_rate: int, *, language: str = "en"
    ) -> TranscriptResult:
        """Faster file path: no language detect, beam 1, no command prompt."""
        if self._model is None:
            raise ProviderError("speech model is not loaded")
        if sample_rate != 16000:
            from ultron.voice.audio_io import resample

            samples = resample(samples, sample_rate, 16000)
        began = time.perf_counter()
        kwargs = {
            "beam_size": 1,
            "language": language or "en",
            "vad_filter": True,
            "vad_parameters": {"min_silence_duration_ms": 500},
            "condition_on_previous_text": False,
        }
        try:
            segments, info = self._model.transcribe(samples, without_timestamps=True, **kwargs)
        except TypeError:
            segments, info = self._model.transcribe(samples, **kwargs)
        kept = [segment.text.strip() for segment in segments if segment.text.strip()]
        return TranscriptResult(
            text=" ".join(kept),
            language=getattr(info, "language", "") or language,
            seconds=time.perf_counter() - began,
        )

    def _pick_language(self, samples: np.ndarray) -> str | None:
        """Most likely of the *configured* languages (`assistant.languages`).

        Whisper's free detection happily returns Portuguese or Welsh for a cough; the user
        told us which languages to expect, so only those are candidates. Returns None
        (free detection) when no language is configured.
        """
        allowed = [code.lower() for code in self._settings.assistant.languages]
        if not allowed:
            return None
        if len(allowed) == 1:
            return allowed[0]
        try:
            _, _, all_probs = self._model.detect_language(audio=samples)
        except Exception as exc:  # noqa: BLE001 - detection is an optimisation, not a gate
            log.debug("language detection failed, using %s: %s", allowed[0], exc)
            return allowed[0]
        probs = dict(all_probs)
        best = max(allowed, key=lambda code: probs.get(code, 0.0))
        log.debug(
            "language: %s (%s)",
            best,
            ", ".join(f"{code}={probs.get(code, 0.0):.2f}" for code in allowed),
        )
        return best

    def warm_up(self) -> float:
        """Run one silent second through the model so the first real utterance is not
        paying for CUDA kernel compilation. Returns the seconds it took."""
        began = time.perf_counter()
        self.transcribe(np.zeros(16000, np.float32), 16000)
        return time.perf_counter() - began

    def describe(self) -> str:
        return f"faster-whisper {self._settings.stt.model} on {self.device}/{self.compute_type}"


class SpeechRecognitionSTT:
    """Google-backed fallback that does not require PyAV or a local Whisper model."""

    name = "speech_recognition"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._recognizer: Any = None

    def load(self) -> None:
        import speech_recognition as sr

        self._recognizer = sr.Recognizer()
        self._recognizer.dynamic_energy_threshold = True

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> TranscriptResult:
        import speech_recognition as sr

        if self._recognizer is None:
            raise ProviderError("speech recognizer is not loaded")
        began = time.perf_counter()
        mono = np.asarray(samples, dtype=np.float32).reshape(-1)
        pcm = np.clip(mono, -1.0, 1.0)
        pcm = (pcm * 32767).astype("<i2")
        audio = sr.AudioData(pcm.tobytes(), sample_rate, 2)
        language = self._settings.stt.language or (
            "en-IN" if "hi" in self._settings.assistant.languages else "en-US"
        )
        try:
            text = self._recognizer.recognize_google(audio, language=language)
        except sr.UnknownValueError as exc:
            raise ProviderError("speech recognition could not understand the audio") from exc
        except sr.RequestError as exc:
            raise ProviderError(f"speech recognition service failed: {exc}") from exc
        return TranscriptResult(
            text=text.strip(),
            language=language,
            seconds=time.perf_counter() - began,
        )

    def describe(self) -> str:
        return "Google speech recognition (online fallback)"


def build_stt(settings: Settings) -> STTProvider | None:
    if settings.stt.provider == "none":
        return None
    if settings.stt.provider == "speech_recognition":
        return SpeechRecognitionSTT(settings)
    return FasterWhisperSTT(settings)


class Transcriber:
    """Runs the STT provider on its own thread; the model loads in the background."""

    name = "transcriber"

    def __init__(
        self,
        bus: EventBus,
        provider: STTProvider | None,
        min_confidence: float = 0.0,
        debug_dir: Path | None = None,
    ) -> None:
        self._bus = bus
        self._provider = provider
        self._min_confidence = min_confidence
        self._debug_dir = debug_dir
        self._inbox: queue.Queue[AudioSegment | object] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self.ready = threading.Event()
        self.failed = ""

    def start(self) -> None:
        if self._provider is None:
            self._bus.publish(
                Activity(kind="stt", message="speech recognition disabled", status="skipped")
            )
            return
        self._unsubscribe = self._bus.subscribe(AudioSegment, self._inbox.put)
        self._thread = threading.Thread(target=self._run, name="transcriber", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        self._inbox.put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise ServiceError("transcriber did not stop in time")

    def _run(self) -> None:
        assert self._provider is not None
        self._bus.publish(Activity(kind="stt", message="loading speech model…", status="running"))
        try:
            self._provider.load()
        except Exception as exc:  # noqa: BLE001
            self.failed = str(exc)
            log.exception("speech model failed to load")
            self._bus.publish(ErrorEvent(message=str(exc), source="stt"))
            self._bus.publish(
                Activity(kind="stt", message="speech model unavailable", status="failed")
            )
            self._drain_until_stop()
            return
        warm_up = getattr(self._provider, "warm_up", None)
        if callable(warm_up):
            try:
                log.info("speech model warmed up in %.2fs", warm_up())
            except Exception:  # noqa: BLE001 - a failed warm-up only costs latency later
                log.exception("speech model warm-up failed")
        self.ready.set()
        self._bus.publish(Activity(kind="stt", message=f"ready: {self._provider.describe()}"))

        while True:
            item = self._take()
            if item is _STOP:
                return
            assert isinstance(item, AudioSegment)
            self._handle(item)

    def _take(self) -> AudioSegment | object:
        """Next utterance, skipping ones that piled up while Whisper was busy."""
        item = self._inbox.get()
        if item is _STOP:
            return _STOP
        skipped = 0
        while True:
            try:
                nxt = self._inbox.get_nowait()
            except queue.Empty:
                break
            if nxt is _STOP:
                return _STOP
            item = nxt
            skipped += 1
        if skipped:
            log.info("dropped %d older utterance(s); transcribing the latest", skipped)
        return item

    def _drain_until_stop(self) -> None:
        while self._inbox.get() is not _STOP:
            pass

    def _handle(self, segment: AudioSegment) -> None:
        assert self._provider is not None
        saved = self._save(segment)
        try:
            result = self._provider.transcribe(segment.samples, segment.sample_rate)
        except Exception as exc:  # noqa: BLE001
            log.exception("transcription failed")
            self._bus.publish(ErrorEvent(message=f"transcription failed: {exc}", source="stt"))
            return
        log.info(
            "heard %r (%s, %.0f%% , %.2fs audio in %.2fs)%s",
            result.text,
            result.language,
            (result.confidence or 0) * 100,
            segment.duration_s,
            result.seconds,
            f" [{saved.name}]" if saved else "",
        )
        text = result.text.strip()
        if not text:
            return
        minimum = self._min_confidence
        if result.confidence is not None and result.confidence < minimum:
            log.info("ignored %r: confidence %.2f < %.2f", text, result.confidence, minimum)
            self._bus.publish(
                Activity(kind="stt", message=f"unsure, ignored: {text!r}", status="skipped")
            )
            return
        self._bus.publish(
            Transcript(text=text, language=result.language, confidence=result.confidence)
        )
        self._bus.publish(TextInput(text=text, source="voice"))

    def _save(self, segment: AudioSegment) -> Path | None:
        """Write the utterance as 16-bit WAV when `voice.save_segments` is on."""
        if self._debug_dir is None:
            return None
        try:
            self._debug_dir.mkdir(parents=True, exist_ok=True)
            path = self._debug_dir / time.strftime("%Y%m%d-%H%M%S.wav")
            pcm = (np.clip(segment.samples, -1.0, 1.0) * 32767).astype(np.int16)
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(segment.sample_rate)
                w.writeframes(pcm.tobytes())
            return path
        except OSError:
            log.exception("could not save debug audio")
            return None
