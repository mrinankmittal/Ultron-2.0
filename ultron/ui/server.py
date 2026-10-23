"""Eel server that renders assistant state and forwards user actions.

Threading model: bus events arrive on arbitrary threads and are queued; one gevent
greenlet (`_pump`) drains the queue and pushes to the page, because Eel's websocket
layer must only be touched from gevent's loop.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ultron import __version__
from ultron.config import Settings
from ultron.errors import ServiceError
from ultron.events import (
    Activity,
    ErrorEvent,
    EventBus,
    ListeningChanged,
    MicLevel,
    Reply,
    ShutdownRequested,
    SpeechLevel,
    StateChanged,
    TextInput,
    Transcript,
)

if TYPE_CHECKING:
    from ultron.voice.audio_io import Microphone

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).with_name("web")
_MODE_FALLBACKS: dict[str, tuple[str | None, ...]] = {
    "chrome": ("chrome", "edge", None),
    "edge": ("edge", "chrome", None),
    "none": (None,),
}


class UIServer:
    name = "ui"

    def __init__(
        self, settings: Settings, bus: EventBus, microphone: Microphone | None = None
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._microphone = microphone
        self.listening = False
        self._outbox: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._unsubscribes: list = []
        self._lock = threading.Lock()
        self._shutting_down = False
        self.last_state: dict[str, str] = {"state": "idle", "detail": ""}
        self.recent_activity: deque[dict[str, Any]] = deque(maxlen=50)
        self.recent_replies: deque[str] = deque(maxlen=20)
        self.url = f"http://{settings.ui.host}:{settings.ui.port}/index.html"

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        self._unsubscribes = [
            self._bus.subscribe(StateChanged, self._on_state),
            self._bus.subscribe(Transcript, self._on_transcript),
            self._bus.subscribe(Reply, self._on_reply),
            self._bus.subscribe(Activity, self._on_activity),
            self._bus.subscribe(SpeechLevel, self._on_level),
            self._bus.subscribe(MicLevel, self._on_mic_level),
            self._bus.subscribe(ListeningChanged, self._on_listening),
            self._bus.subscribe(ErrorEvent, self._on_error),
            self._bus.subscribe(ShutdownRequested, self._on_shutdown),
        ]

    def stop(self, timeout: float) -> None:
        for unsubscribe in self._unsubscribes:
            unsubscribe()
        self._unsubscribes.clear()

    # ----- Blocking server -----------------------------------------------------------

    def serve_forever(self) -> None:
        """Run Eel on the calling thread until the window closes or Stop is pressed."""
        import eel

        eel.init(str(WEB_DIR), allowed_extensions=[".js", ".html"])
        self._expose(eel)
        eel.spawn(self._pump, eel)

        ui = self._settings.ui
        last_error: Exception | None = None
        for mode in _MODE_FALLBACKS[ui.mode]:
            try:
                if mode is None:
                    log.info("panel served at %s (no window requested)", self.url)
                else:
                    log.info("opening panel in %s at %s", mode, self.url)
                eel.start(
                    "index.html",
                    mode=mode,
                    host=ui.host,
                    port=ui.port,
                    size=(ui.width, ui.height),
                    block=True,
                    close_callback=self._on_close,
                    cmdline_args=["--disable-http-cache", "--disable-features=Translate"],
                )
                return
            except SystemExit:
                return
            except OSError as exc:
                if exc.errno is not None:  # a real socket error, e.g. port already in use
                    raise ServiceError(f"UI could not bind {ui.host}:{ui.port}: {exc}") from exc
                # Eel raises a bare EnvironmentError when the browser executable is missing.
                last_error = exc
                log.warning("could not launch %s (%s); trying the next option", mode, exc)
        raise ServiceError(f"no browser could be launched: {last_error}")

    # ----- Eel glue -------------------------------------------------------------------

    def _expose(self, eel: Any) -> None:
        bus = self._bus
        server = self

        def submit_text(text: str) -> bool:
            text = (text or "").strip()
            if not text:
                return False
            bus.publish(TextInput(text=text, source="ui"))
            return True

        def request_stop() -> None:
            bus.publish(ShutdownRequested(reason="stop button"))

        def get_snapshot() -> dict[str, Any]:
            return server.snapshot()

        def set_listening(on: bool) -> bool:
            if server._microphone is None:
                return False
            return server._microphone.set_listening(bool(on), reason="panel")

        for function in (submit_text, request_stop, get_snapshot, set_listening):
            if function.__name__ not in eel._exposed_functions:
                eel.expose(function)

    def _pump(self, eel: Any) -> None:
        while True:
            try:
                while True:
                    name, payload = self._outbox.get_nowait()
                    # Before a page connects, Eel would queue the call and replay it later;
                    # the page already gets that history from get_snapshot(), so drop it.
                    if eel._websockets:
                        getattr(eel, name)(payload)
            except queue.Empty:
                pass
            eel.sleep(0.04)

    def _push(self, name: str, payload: Any) -> None:
        self._outbox.put((name, payload))

    def snapshot(self) -> dict[str, Any]:
        settings = self._settings
        return {
            "name": settings.assistant.name,
            "version": __version__,
            "state": dict(self.last_state),
            "listening": self.listening,
            "mic_available": self._microphone is not None,
            "activity": list(self.recent_activity),
            "replies": list(self.recent_replies),
            "system": {
                "ui_mode": settings.ui.mode,
                "data_dir": str(settings.paths.data_dir),
                "languages": ", ".join(settings.assistant.languages),
                "speech_to_text": f"{settings.stt.provider} {settings.stt.model}".strip(),
                "text_to_speech": settings.tts.provider,
                "config": str(settings.source_file or "defaults"),
            },
        }

    # ----- Bus handlers (any thread) -------------------------------------------------

    def _on_state(self, event: StateChanged) -> None:
        with self._lock:
            self.last_state = {"state": event.state, "detail": event.detail}
        self._push("on_state", dict(self.last_state))

    def _on_transcript(self, event: Transcript) -> None:
        self._push("on_transcript", {"text": event.text, "language": event.language})

    def _on_reply(self, event: Reply) -> None:
        with self._lock:
            self.recent_replies.append(event.text)
        self._push("on_reply", {"text": event.text})

    def _on_activity(self, event: Activity) -> None:
        item = {
            "kind": event.kind,
            "message": event.message,
            "status": event.status,
            "at": event.at,
        }
        with self._lock:
            self.recent_activity.append(item)
        self._push("on_activity", item)

    def _on_level(self, event: SpeechLevel) -> None:
        self._push("on_level", max(0.0, min(1.0, event.level)))

    def _on_mic_level(self, event: MicLevel) -> None:
        self._push("on_mic_level", max(0.0, min(1.0, event.level)))

    def _on_listening(self, event: ListeningChanged) -> None:
        self.listening = event.on
        self._push("on_listening", {"on": event.on, "reason": event.reason})

    def _on_error(self, event: ErrorEvent) -> None:
        self._push("on_error", {"message": event.message, "source": event.source})

    def _on_shutdown(self, event: ShutdownRequested) -> None:
        with self._lock:
            if self._shutting_down:
                return
            self._shutting_down = True
        self._push("on_state", {"state": "stopping", "detail": event.reason})
        try:
            import eel

            eel.spawn(self._exit_soon, eel)
        except ImportError:  # pragma: no cover - only without the UI dependency
            pass

    def _exit_soon(self, eel: Any) -> None:
        eel.sleep(0.5)  # let the "stopping" state reach the page so it can close itself
        raise SystemExit(0)

    def _on_close(self, page: str, sockets: list) -> None:
        if sockets or self._shutting_down:
            return
        import eel

        eel.spawn(self._close_check, eel)

    def _close_check(self, eel: Any) -> None:
        # A page refresh also drops to zero sockets for a moment; only a window that stays
        # closed should stop the assistant.
        eel.sleep(1.0)
        if eel._websockets or self._shutting_down:
            return
        log.info("panel window closed")
        self._bus.publish(ShutdownRequested(reason="window closed"))
