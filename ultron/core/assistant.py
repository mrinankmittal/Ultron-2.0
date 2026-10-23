"""The assistant turn loop.

Owns the state machine. Text arrives as `TextInput` (typed, or a final voice transcript),
is processed on a worker thread so the UI never blocks, and the reply is spoken through
the `Speaker` when voice output is enabled. There is no command router yet (Phase 3);
the reply says so plainly instead of pretending.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from ultron.config import Settings
from ultron.core.state import AssistantState, StateMachine
from ultron.errors import InvalidTransition, ServiceError
from ultron.events import Activity, EventBus, ListeningChanged, Reply, SpeakRequest, TextInput

if TYPE_CHECKING:
    from ultron.voice.tts import Speaker

log = logging.getLogger(__name__)

_STOP = object()


class Assistant:
    name = "assistant"

    def __init__(self, settings: Settings, bus: EventBus, speaker: Speaker | None = None) -> None:
        self._settings = settings
        self._bus = bus
        self._speaker = speaker
        self.state = StateMachine(bus)
        self._inbox: queue.Queue[TextInput | SpeakRequest | object] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._unsubscribes: list[Callable[[], None]] = []
        self._listening = False

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        self._unsubscribes = [
            self._bus.subscribe(TextInput, self._inbox.put),
            self._bus.subscribe(SpeakRequest, self._inbox.put),
            self._bus.subscribe(ListeningChanged, self._on_listening),
        ]
        self._thread = threading.Thread(target=self._run, name="assistant", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        for unsubscribe in self._unsubscribes:
            unsubscribe()
        self._unsubscribes.clear()
        if self._speaker is not None:
            self._speaker.cancel()
        self._inbox.put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise ServiceError("assistant worker did not stop in time")
        if self.state.can(AssistantState.STOPPING):
            self.state.transition(AssistantState.STOPPING)

    # ----- Worker --------------------------------------------------------------------

    def _run(self) -> None:
        while True:
            item = self._inbox.get()
            if item is _STOP:
                return
            if isinstance(item, SpeakRequest):
                self.say(item.text)
            else:
                assert isinstance(item, TextInput)
                self.handle(item)

    def handle(self, event: TextInput) -> None:
        """One turn. Runs on the worker thread."""
        text = event.text.strip()
        if not text:
            return
        try:
            self.state.recover()
            self.state.transition(AssistantState.THINKING, text)
            self._bus.publish(
                Activity(
                    kind="router",
                    message="No command router yet - arrives in Phase 3",
                    status="skipped",
                )
            )
            reply = f'I heard: "{text}". Command handling arrives in Phase 3.'
            self._deliver(reply)
        except Exception as exc:  # noqa: BLE001 - surface it, never die silently
            log.exception("turn failed for %r", text)
            self.state.fail(str(exc))

    def say(self, text: str) -> None:
        """Speak something unprompted (greeting, reminder). Runs on the worker thread."""
        text = text.strip()
        if not text:
            return
        try:
            self.state.recover()
            if self.state.state in (AssistantState.IDLE, AssistantState.LISTENING):
                self.state.transition(AssistantState.THINKING, text)
            self._deliver(text)
        except Exception as exc:  # noqa: BLE001
            log.exception("say failed for %r", text)
            self.state.fail(str(exc))

    def _deliver(self, text: str) -> None:
        self._bus.publish(Reply(text=text))
        if self._speaker is not None and self._speaker.enabled:
            self.state.transition(AssistantState.SPEAKING, text)
            self._speaker.speak(text)
        self._rest()

    def _rest(self) -> None:
        target = AssistantState.LISTENING if self._listening else AssistantState.IDLE
        try:
            self.state.transition(target)
        except InvalidTransition:
            # e.g. the supervisor moved us to STOPPING while we were speaking
            pass

    # ----- Bus handlers --------------------------------------------------------------

    def _on_listening(self, event: ListeningChanged) -> None:
        self._listening = event.on
        if self.state.state in (AssistantState.IDLE, AssistantState.LISTENING):
            try:
                self.state.transition(
                    AssistantState.LISTENING if event.on else AssistantState.IDLE, event.reason
                )
            except InvalidTransition:
                pass
