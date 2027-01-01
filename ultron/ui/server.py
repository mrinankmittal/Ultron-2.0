"""Eel server that renders assistant state and forwards user actions.

Threading model: bus events arrive on arbitrary threads and are queued; one gevent
greenlet (`_pump`) drains the queue and pushes to the page, because Eel's websocket
layer must only be touched from gevent's loop.
"""

from __future__ import annotations

import base64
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
    CameraChanged,
    CameraFrame,
    ConfirmationAnswer,
    ConfirmationClosed,
    ConfirmationRequested,
    ErrorEvent,
    EventBus,
    GestureSeen,
    ListeningChanged,
    MicLevel,
    PanelReport,
    Reply,
    ShutdownRequested,
    SpeakRequest,
    SpeechLevel,
    StateChanged,
    TextInput,
    Transcript,
)
from ultron.rag.ingest import indexed_message

if TYPE_CHECKING:
    from ultron.memory.store import Store
    from ultron.rag.index import DocumentIndex
    from ultron.vision.camera import CameraService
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
        self,
        settings: Settings,
        bus: EventBus,
        microphone: Microphone | None = None,
        store: Store | None = None,
        documents: DocumentIndex | None = None,
        camera: CameraService | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._microphone = microphone
        self._store = store
        self._documents = documents
        self._camera = camera
        self.listening = False
        self.camera_on = False
        self._outbox: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._unsubscribes: list = []
        self._lock = threading.Lock()
        self._shutting_down = False
        self.last_state: dict[str, str] = {"state": "idle", "detail": ""}
        self.recent_activity: deque[dict[str, Any]] = deque(maxlen=50)
        self.recent_replies: deque[str] = deque(maxlen=20)
        self.last_report: dict[str, Any] | None = None
        self.pending_confirmation: dict[str, str] | None = None
        self.url = f"http://{settings.ui.host}:{settings.ui.port}/index.html"

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        self._unsubscribes = [
            self._bus.subscribe(StateChanged, self._on_state),
            self._bus.subscribe(Transcript, self._on_transcript),
            self._bus.subscribe(Reply, self._on_reply),
            self._bus.subscribe(Activity, self._on_activity),
            self._bus.subscribe(PanelReport, self._on_report),
            self._bus.subscribe(SpeechLevel, self._on_level),
            self._bus.subscribe(MicLevel, self._on_mic_level),
            self._bus.subscribe(ListeningChanged, self._on_listening),
            self._bus.subscribe(ErrorEvent, self._on_error),
            self._bus.subscribe(ShutdownRequested, self._on_shutdown),
            self._bus.subscribe(ConfirmationRequested, self._on_confirmation),
            self._bus.subscribe(ConfirmationClosed, self._on_confirmation_closed),
            self._bus.subscribe(CameraChanged, self._on_camera),
            self._bus.subscribe(CameraFrame, self._on_camera_frame),
            self._bus.subscribe(GestureSeen, self._on_gesture),
        ]
        if self._microphone is not None:
            self.listening = self._microphone.listening
        if self._camera is not None:
            self.camera_on = self._camera.on

    def stop(self, timeout: float) -> None:
        for unsubscribe in self._unsubscribes:
            unsubscribe()
        self._unsubscribes.clear()

    # ----- Blocking server -----------------------------------------------------------

    def serve_forever(self) -> None:
        """Run Eel on the calling thread until the window closes or Stop is pressed."""
        import eel

        eel.init(str(WEB_DIR), allowed_extensions=[".js", ".html", ".css", ".glb", ".jpg"])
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

        def set_camera(on: bool) -> bool:
            return server.set_camera(bool(on))

        def confirm(request_id: str, accepted: bool) -> None:
            bus.publish(ConfirmationAnswer(request_id=str(request_id), accepted=bool(accepted)))

        def get_data() -> dict[str, Any]:
            return server.get_data()

        def clear_data(name: str) -> dict[str, Any]:
            return server.clear_data(name)

        def upload_document(name: str, content_b64: str) -> dict[str, Any]:
            return server.upload_document(name, content_b64)

        for function in (
            submit_text,
            request_stop,
            get_snapshot,
            set_listening,
            set_camera,
            confirm,
            get_data,
            clear_data,
            upload_document,
        ):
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

    def set_camera(self, on: bool) -> bool:
        """Open or release the camera from the panel button."""
        if self._camera is None:
            return False
        try:
            if on:
                self._camera.enable(reason="panel")
            else:
                self._camera.disable(reason="panel", force=True)
        except ServiceError:
            return False
        return True

    def snapshot(self) -> dict[str, Any]:
        settings = self._settings
        return {
            "name": settings.assistant.name,
            "version": __version__,
            "state": dict(self.last_state),
            "listening": (
                self._microphone.listening if self._microphone is not None else self.listening
            ),
            "mic_available": self._microphone is not None,
            "camera_on": self.camera_on,
            "cam_available": self._camera is not None,
            "activity": list(self.recent_activity),
            "replies": list(self.recent_replies),
            "report": self.last_report,
            "pending_confirmation": self.pending_confirmation,
            "system": {
                "ui_mode": settings.ui.mode,
                "data_dir": str(settings.paths.data_dir),
                "languages": ", ".join(settings.assistant.languages),
                "speech_to_text": f"{settings.stt.provider} {settings.stt.model}".strip(),
                "text_to_speech": settings.tts.provider,
                "language_model": settings.llm.label,
                "config": str(settings.source_file or "defaults"),
                "wake_word": settings.voice.wake_word,
                "auto_listen": settings.voice.auto_listen,
            },
            "data": self._store.summary() if self._store is not None else {},
            "board": self._board(),
        }

    def _board(self) -> dict[str, Any]:
        if self._store is None:
            return {
                "workspace": None,
                "notices": [],
                "decisions": [],
                "offer": "",
                "focus": False,
                "quiet": "",
            }
        board = self._store.panel_board()
        if not board["quiet"]:
            start = self._settings.voice.quiet_start
            end = self._settings.voice.quiet_end
            if start and end:
                board["quiet"] = f"{start}-{end}"
        return board

    def get_data(self) -> dict[str, Any]:
        if self._store is None:
            data: dict[str, Any] = {
                "summary": {},
                "history": [],
                "notes": [],
                "tasks": [],
                "reminders": [],
            }
        else:
            data = self._store.inspect()
        if self._documents is not None:
            data["documents"] = self._documents.list_documents()
            summary = dict(data.get("summary") or {})
            summary["documents"] = len(data["documents"])
            data["summary"] = summary
        return data

    def clear_data(self, name: str) -> dict[str, Any]:
        if self._store is None:
            return {"ok": False, "error": "memory is not loaded"}
        try:
            deleted = self._store.clear(str(name))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "deleted": deleted, "summary": self._store.summary()}

    def upload_document(self, name: str, content_b64: str) -> dict[str, Any]:
        """Save one panel upload, then extract / chunk / embed it."""
        if self._documents is None:
            return {"ok": False, "error": "document index is not loaded"}
        try:
            data = base64.b64decode(content_b64 or "", validate=False)
        except Exception:  # noqa: BLE001 - bad payload from the page
            return {"ok": False, "error": "I could not read that file."}
        dest = self._settings.rag.resolved_dir(self._settings.paths)
        try:
            filename, passages = self._documents.ingest_bytes(
                str(name or ""),
                data,
                dest,
                max_bytes=self._settings.rag.max_upload_bytes,
            )
        except ValueError as exc:
            self._bus.publish(Activity(kind="rag", message=str(exc), status="failed"))
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - the panel must hear an index failure
            log.exception("document upload failed for %s", name)
            message = "I saved the file but could not chunk and embed it."
            self._bus.publish(Activity(kind="rag", message=message, status="failed"))
            return {"ok": False, "error": f"{message} {exc}"}
        message = indexed_message(filename, passages)
        if passages:
            message = f"{message} You can ask me about it."
        status = "ok" if passages else "failed"
        self._bus.publish(Activity(kind="rag", message=message, status=status))
        self._bus.publish(Reply(text=message))
        self._bus.publish(SpeakRequest(text=message))
        payload: dict[str, Any] = {
            "ok": True,
            "message": message,
            "name": filename,
            "passages": passages,
        }
        if self._store is not None:
            payload["summary"] = self._store.summary()
        return payload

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

    def _on_report(self, event: PanelReport) -> None:
        item = {
            "title": event.title,
            "body": event.body,
            "extra": event.extra,
            "kind": event.kind,
            "score": event.score,
            "nodes": [dict(node) for node in event.nodes],
        }
        with self._lock:
            self.last_report = item
        self._push("on_report", item)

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

    def _on_camera(self, event: CameraChanged) -> None:
        self.camera_on = event.on
        self._push("on_camera", {"on": event.on, "reason": event.reason})

    def _on_gesture(self, event: GestureSeen) -> None:
        self._push(
            "on_gesture",
            {
                "name": event.name,
                "x": event.x,
                "y": event.y,
                "size": event.size,
                "angle": event.angle,
            },
        )

    def _on_camera_frame(self, event: CameraFrame) -> None:
        self._push(
            "on_camera_frame",
            {"jpeg_b64": event.jpeg_b64, "hint": event.hint, "name": event.name},
        )

    def _on_error(self, event: ErrorEvent) -> None:
        self._push("on_error", {"message": event.message, "source": event.source})

    def _on_confirmation(self, event: ConfirmationRequested) -> None:
        payload = {"request_id": event.request_id, "tool": event.tool, "summary": event.summary}
        with self._lock:
            self.pending_confirmation = payload
        self._push("ask_confirmation", payload)

    def _on_confirmation_closed(self, event: ConfirmationClosed) -> None:
        with self._lock:
            if self.pending_confirmation and (
                self.pending_confirmation["request_id"] == event.request_id
            ):
                self.pending_confirmation = None
        self._push("close_confirmation", {"request_id": event.request_id})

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
