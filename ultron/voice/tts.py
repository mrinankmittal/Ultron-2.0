"""Text-to-speech: provider interface, edge-tts (online) and Windows SAPI (offline),
and the `Speaker` service that plays replies with a loudness envelope for the orb."""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from ultron.config import Settings
from ultron.errors import ProviderError
from ultron.events import Activity, EventBus, SpeechLevel
from ultron.integrations.network import is_online
from ultron.voice.audio_io import AudioPlayer

log = logging.getLogger(__name__)


class TTSProvider(Protocol):
    name: str

    def synthesize(self, text: str, timeout: float) -> bytes:
        """Return encoded audio (MP3 or WAV) for `text`."""
        ...


class EdgeTTS:
    """Microsoft Edge neural voices. Needs internet; good quality."""

    name = "edge"

    def __init__(self, voice: str, rate: str) -> None:
        self.voice = voice
        self.rate = rate

    def synthesize(self, text: str, timeout: float) -> bytes:
        import edge_tts

        async def run() -> bytes:
            communicate = edge_tts.Communicate(text, self.voice, rate=self.rate)
            chunks = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    chunks.extend(chunk["data"])
            return bytes(chunks)

        try:
            data = asyncio.run(asyncio.wait_for(run(), timeout))
        except Exception as exc:  # noqa: BLE001
            raise ProviderError(f"edge-tts failed: {type(exc).__name__}: {exc}") from exc
        if not data:
            raise ProviderError("edge-tts returned no audio")
        return data


class SapiTTS:
    """Windows built-in voices through pyttsx3. Works offline."""

    name = "sapi"

    def __init__(self, voice_fragment: str = "") -> None:
        self._voice_fragment = voice_fragment
        self._lock = threading.Lock()

    def synthesize(self, text: str, timeout: float) -> bytes:
        import pyttsx3

        handle, path = tempfile.mkstemp(prefix="ultron_tts_", suffix=".wav")
        os.close(handle)
        try:
            with self._lock:  # pyttsx3 engines are not re-entrant
                engine = pyttsx3.init()
                if self._voice_fragment:
                    for voice in engine.getProperty("voices"):
                        if self._voice_fragment.lower() in voice.name.lower():
                            engine.setProperty("voice", voice.id)
                            break
                engine.save_to_file(text, path)
                engine.runAndWait()
                try:
                    engine.stop()
                except Exception:  # noqa: BLE001
                    pass
            data = Path(path).read_bytes()
        except Exception as exc:  # noqa: BLE001
            raise ProviderError(f"sapi failed: {type(exc).__name__}: {exc}") from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        if len(data) < 100:
            raise ProviderError("sapi produced no audio")
        return data


def build_tts(settings: Settings) -> list[TTSProvider]:
    """Ordered list of providers to try. Empty when speech output is disabled."""
    tts = settings.tts
    if tts.provider == "none":
        return []
    edge = EdgeTTS(tts.voice, tts.rate)
    sapi = SapiTTS(tts.sapi_voice)
    if tts.provider == "edge":
        return [edge]
    if tts.provider == "sapi":
        return [sapi]
    return [edge, sapi]


class Speaker:
    """Speaks text through the first provider that works; publishes `SpeechLevel`."""

    name = "speaker"

    def __init__(self, settings: Settings, bus: EventBus, providers: list[TTSProvider]) -> None:
        self._settings = settings
        self._bus = bus
        self._providers = providers
        self._player = AudioPlayer(settings.tts.output_device)
        self._lock = threading.Lock()
        self._cancelled = threading.Event()
        self.synth_timeout = 12.0

    @property
    def enabled(self) -> bool:
        return bool(self._providers)

    @property
    def speaking(self) -> bool:
        return self._player.playing

    def start(self) -> None:
        if not self._providers:
            self._bus.publish(
                Activity(kind="tts", message="speech output disabled", status="skipped")
            )
            return
        self._bus.publish(
            Activity(kind="tts", message="voices: " + ", ".join(p.name for p in self._providers))
        )

    def stop(self, timeout: float) -> None:
        self.cancel()

    def cancel(self) -> None:
        self._cancelled.set()
        self._player.cancel()

    def speak(self, text: str, on_level: Callable[[float], None] | None = None) -> bool:
        """Blocking. Returns True if the whole utterance played."""
        text = " ".join(text.split())
        if not text or not self._providers:
            return False
        with self._lock:
            self._cancelled.clear()
            data = self._synthesize(text)
            if data is None or self._cancelled.is_set():
                return False

            def level(value: float) -> None:
                self._bus.publish(SpeechLevel(level=value))
                if on_level:
                    on_level(value)

            try:
                return self._player.play(data, level)
            except Exception as exc:  # noqa: BLE001
                log.exception("playback failed")
                self._bus.publish(
                    Activity(kind="tts", message=f"playback failed: {exc}", status="failed")
                )
                return False
            finally:
                # The orb must always settle, whatever the player did.
                self._bus.publish(SpeechLevel(level=0.0))

    def _synthesize(self, text: str) -> bytes | None:
        providers = list(self._providers)
        # Skip the online voice straight away when there is no network.
        if len(providers) > 1 and providers[0].name == "edge" and not is_online(timeout=0.8):
            providers = providers[1:]
        for provider in providers:
            began = time.perf_counter()
            try:
                data = provider.synthesize(text, self.synth_timeout)
            except ProviderError as exc:
                log.warning("%s", exc)
                self._bus.publish(Activity(kind="tts", message=str(exc), status="failed"))
                continue
            log.debug(
                "%s synthesized %d bytes in %.2fs",
                provider.name,
                len(data),
                time.perf_counter() - began,
            )
            return data
        self._bus.publish(Activity(kind="tts", message="no voice could speak", status="failed"))
        return None
