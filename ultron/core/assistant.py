"""The assistant turn loop.

Phase 1 scope: own the state machine and process text input on a worker thread so the
UI never blocks. There is no command router yet (Phase 3) and no voice (Phase 2); the
reply says so plainly instead of pretending.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

from ultron.config import Settings
from ultron.core.state import AssistantState, StateMachine
from ultron.errors import ServiceError
from ultron.events import Activity, EventBus, Reply, TextInput

log = logging.getLogger(__name__)

_STOP = object()


class Assistant:
    name = "assistant"

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self._settings = settings
        self._bus = bus
        self.state = StateMachine(bus)
        self._inbox: queue.Queue[TextInput | object] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._unsubscribe: Callable[[], None] | None = None

    def start(self) -> None:
        self._unsubscribe = self._bus.subscribe(TextInput, self._inbox.put)
        self._thread = threading.Thread(target=self._run, name="assistant", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._inbox.put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise ServiceError("assistant worker did not stop in time")
        if self.state.can(AssistantState.STOPPING):
            self.state.transition(AssistantState.STOPPING)

    def _run(self) -> None:
        while True:
            item = self._inbox.get()
            if item is _STOP:
                return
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
            self._bus.publish(
                Reply(text=f'I heard: "{text}". Command handling arrives in Phase 3.')
            )
            self.state.transition(AssistantState.IDLE)
        except Exception as exc:  # noqa: BLE001 - surface it, never die silently
            log.exception("turn failed for %r", text)
            self.state.fail(str(exc))
