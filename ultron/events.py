"""In-process event bus.

Services talk to each other only through typed events published here. Dispatch is
synchronous on the publisher's thread, so handlers must be quick: enqueue work for your
own thread, never block. A handler that raises is logged and reported as an ErrorEvent;
it never breaks the publisher.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class Event:
    at: float = field(default_factory=time.time)


@dataclass(frozen=True, slots=True, kw_only=True)
class StateChanged(Event):
    state: str
    detail: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class TextInput(Event):
    """Text the user typed in the panel (or, from Phase 2, a final transcript)."""

    text: str
    source: str = "ui"


@dataclass(frozen=True, slots=True, kw_only=True)
class Transcript(Event):
    """What speech recognition heard (Phase 2). Shown live in the panel."""

    text: str
    language: str = ""
    confidence: float | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Reply(Event):
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SpeakRequest(Event):
    """Ask the assistant to say something that is not a reply to a command
    (greeting, reminder). Shown as a reply and spoken if voice output is on."""

    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Activity(Event):
    """One line in the panel's activity feed."""

    kind: str
    message: str
    status: str = "ok"  # ok | running | skipped | failed


@dataclass(frozen=True, slots=True, kw_only=True)
class PanelReport(Event):
    """Full document for the panel card. Spoken reply stays the short briefing."""

    title: str
    body: str
    extra: str = ""
    kind: str = "deep_research"
    score: str = ""
    nodes: tuple[dict[str, str], ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class SpeechLevel(Event):
    """Loudness 0..1 of the voice currently playing; drives the orb."""

    level: float


@dataclass(frozen=True, slots=True, kw_only=True)
class ListeningChanged(Event):
    """Microphone capture turned on or off."""

    on: bool
    reason: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class MicLevel(Event):
    """Loudness 0..1 at the microphone; drives the orb while listening."""

    level: float


@dataclass(frozen=True, slots=True, kw_only=True)
class AudioSegment(Event):
    """One utterance of float32 mono PCM, ready for speech recognition."""

    samples: Any  # numpy.ndarray[float32]; typed loosely so events.py has no numpy import
    sample_rate: int
    duration_s: float


@dataclass(frozen=True, slots=True, kw_only=True)
class ErrorEvent(Event):
    message: str
    source: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class ShutdownRequested(Event):
    reason: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmationRequested(Event):
    """A consequential tool wants to run. The panel shows this and asks."""

    request_id: str
    tool: str
    summary: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmationAnswer(Event):
    """The user's answer. Only ``accepted=True`` lets the tool run."""

    request_id: str
    accepted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CameraChanged(Event):
    """The camera was opened or released."""

    on: bool
    reason: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class GestureSeen(Event):
    """A hand pose or swipe the camera just classified. Drives the orb."""

    name: str
    x: float = 0.5
    y: float = 0.5
    size: float = 0.0
    angle: float = 0.0


@dataclass(frozen=True, slots=True, kw_only=True)
class ListenRequested(Event):
    """Ask the microphone to start or stop (panel, command, or a gesture)."""

    on: bool
    reason: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class CameraFrame(Event):
    """A small preview JPEG plus a hint, pushed while the camera is on."""

    jpeg_b64: str
    hint: str = ""
    name: str = "none"


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmationClosed(Event):
    """The wait is over (answered, timed out, or stopping); the panel hides the dialog."""

    request_id: str


E = TypeVar("E", bound=Event)
Handler = Callable[[Any], None]


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handlers: dict[type[Event], list[Handler]] = {}

    def subscribe(self, event_type: type[E], handler: Callable[[E], None]) -> Callable[[], None]:
        """Register ``handler`` for ``event_type`` and its subclasses. Returns an unsubscribe."""
        with self._lock:
            self._handlers.setdefault(event_type, []).append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._handlers.get(event_type, [])
                if handler in handlers:
                    handlers.remove(handler)

        return unsubscribe

    def publish(self, event: Event) -> int:
        """Deliver ``event`` to matching handlers. Returns how many handlers ran."""
        with self._lock:
            targets = [
                handler
                for event_type, handlers in self._handlers.items()
                if isinstance(event, event_type)
                for handler in handlers
            ]
        for handler in targets:
            try:
                handler(event)
            except Exception as exc:  # noqa: BLE001 - a handler must never break the publisher
                name = getattr(handler, "__qualname__", repr(handler))
                log.exception("Event handler %s failed on %s", name, type(event).__name__)
                if not isinstance(event, ErrorEvent):
                    self.publish(ErrorEvent(message=f"{name}: {exc}", source="event_bus"))
        return len(targets)

    def clear(self) -> None:
        with self._lock:
            self._handlers.clear()
